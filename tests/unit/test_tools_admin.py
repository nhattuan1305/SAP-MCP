import httpx

from sap_mcp.config.capabilities import Capabilities
from sap_mcp.config.registry import System, SystemRegistry
from sap_mcp.tools import admin
from sap_mcp.tools._registry import ToolContext, make_gate
from sap_mcp.transport.pool import SessionPool

PUBLIC_INFO = b"""<?xml version="1.0"?>
<rfc:SAP_SYSTEM_INFO xmlns:rfc="urn:sap-com:document:sap:rfc:functions">
  <RFCSI_EXPORT>
    <RFCSYSID>DEV</RFCSYSID><RFCHOST>sapdev</RFCHOST>
    <RFCDBSYS>HDB</RFCDBSYS><RFCDBHOST>hanadb</RFCDBHOST>
    <RFCSAPRL>757</RFCSAPRL><RFCKERNRL>789</RFCKERNRL>
    <RFCOPSYS>Linux</RFCOPSYS>
  </RFCSI_EXPORT>
</rfc:SAP_SYSTEM_INFO>"""

DISCOVERY = b"""<?xml version="1.0"?>
<app:service xmlns:app="http://www.w3.org/2007/app">
  <app:workspace>
    <app:collection href="/sap/bc/adt/programs/programs"/>
    <app:collection href="/sap/bc/adt/oo/classes"/>
  </app:workspace>
</app:service>"""


class Capture:
    def __init__(self):
        self.fns = {}

    def tool(self, name=None):
        def deco(fn):
            # make_gate bọc tool đồng bộ thành coroutine chạy ở worker
            # thread; test gọi thẳng bản gốc cho gọn — chính lớp bọc đã
            # có test riêng ở test_tool_concurrency.py.
            self.fns[name or fn.__name__] = getattr(fn, "__wrapped__", fn)
            return fn
        return deco


def ctx_with(handler, tmp_path, **over) -> ToolContext:
    reg = SystemRegistry(str(tmp_path / "s.json"))
    d = {"url": "https://sap:44300", "client": "100", "username": "DEVUSER"}
    d.update(over)
    reg.upsert(System.from_dict("DEV", d))
    pool = SessionPool(transport_factory=lambda s: httpx.MockTransport(handler))
    return ToolContext(registry=reg, pool=pool, caps=Capabilities())


def test_parse_public_info():
    info = admin.parse_public_info(PUBLIC_INFO)
    assert info == {"sid": "DEV", "host": "sapdev", "database": "HDB",
                    "db_host": "hanadb", "release": "757", "kernel": "789",
                    "os": "Linux"}


def test_parse_public_info_garbage():
    assert admin.parse_public_info(b"<html>") == {}


def test_registers_three_tools_with_pascal_case_names(tmp_path):
    mcp = Capture()
    admin.register(mcp, ctx_with(lambda r: httpx.Response(200), tmp_path),
                   make_gate(mcp, "focused", set()))
    assert set(mcp.fns) == {"ListSystems", "GetConnectionInfo", "GetSystemInfo"}


def test_get_system_info_text(tmp_path):
    def handler(request):
        assert request.url.path == "/sap/public/info"
        return httpx.Response(200, content=PUBLIC_INFO)

    mcp = Capture()
    admin.register(mcp, ctx_with(handler, tmp_path),
                   make_gate(mcp, "focused", set()))
    out = mcp.fns["GetSystemInfo"]("DEV")
    assert "DEV" in out and "757" in out and "HDB" in out


def test_get_system_info_reports_failure(tmp_path):
    mcp = Capture()
    admin.register(mcp, ctx_with(lambda r: httpx.Response(500), tmp_path),
                   make_gate(mcp, "focused", set()))
    assert mcp.fns["GetSystemInfo"]("DEV").startswith("Error:")


def test_list_systems_tool(tmp_path):
    mcp = Capture()
    admin.register(mcp, ctx_with(lambda r: httpx.Response(200), tmp_path),
                   make_gate(mcp, "focused", set()))
    assert "DEV" in mcp.fns["ListSystems"]()


def test_probe_reports_connected_user_and_missing_features(tmp_path):
    def handler(request):
        if request.url.path == "/sap/public/info":
            return httpx.Response(200, content=PUBLIC_INFO)
        return httpx.Response(200, content=DISCOVERY)

    ctx = ctx_with(handler, tmp_path)
    row = admin.probe(ctx, ctx.registry.get("DEV"))
    assert row["connected"] is True
    assert row["user"] == "DEVUSER"
    assert row["release"] == "757"
    assert "cts" in row["missing"]


def test_probe_reports_auth_failure(tmp_path):
    ctx = ctx_with(lambda r: httpx.Response(401), tmp_path)
    row = admin.probe(ctx, ctx.registry.get("DEV"))
    assert row["connected"] is False and "401" in row["detail"]


def test_probe_reports_server_error(tmp_path):
    ctx = ctx_with(lambda r: httpx.Response(500), tmp_path)
    row = admin.probe(ctx, ctx.registry.get("DEV"))
    assert row["connected"] is False and "500" in row["detail"]


def test_probe_distinguishes_empty_discovery_from_auth_failure(tmp_path):
    empty_discovery = b"""<?xml version="1.0"?>
<app:service xmlns:app="http://www.w3.org/2007/app">
  <app:workspace/>
</app:service>"""

    ctx_empty = ctx_with(lambda r: httpx.Response(200, content=empty_discovery),
                         tmp_path / "dev")
    ctx_auth = ctx_with(lambda r: httpx.Response(401), tmp_path / "qas")

    row_empty = admin.probe(ctx_empty, ctx_empty.registry.get("DEV"))
    row_auth = admin.probe(ctx_auth, ctx_auth.registry.get("DEV"))

    assert "ADT discovery is empty" in row_empty["detail"]
    assert "401" not in row_empty["detail"]

    assert "401" in row_auth["detail"]
    assert "ADT discovery is empty" not in row_auth["detail"]


def test_get_connection_info_covers_all_systems(tmp_path):
    mcp = Capture()
    ctx = ctx_with(lambda r: httpx.Response(200, content=DISCOVERY), tmp_path)
    ctx.registry.upsert(System.from_dict("QAS", {"url": "https://qas:44300"}))
    admin.register(mcp, ctx, make_gate(mcp, "focused", set()))
    out = mcp.fns["GetConnectionInfo"]()
    assert "DEV" in out and "QAS" in out


def test_probe_survives_session_construction_failure(tmp_path):
    """ca_bundle trỏ tới file không tồn tại làm httpx.Client(verify=...) ném
    FileNotFoundError NGAY LÚC khởi tạo — probe() phải nuốt được, không chỉ
    AdtError, nếu không một hệ cấu hình sai sẽ xoá sổ báo cáo của mọi hệ khác."""
    reg = SystemRegistry(str(tmp_path / "s.json"))
    reg.upsert(System.from_dict("BAD", {
        "url": "https://sap:44300", "username": "DEVUSER",
        "ca_bundle": str(tmp_path / "does" / "not" / "exist.pem")}))
    ctx = ToolContext(registry=reg, pool=SessionPool(), caps=Capabilities())

    row = admin.probe(ctx, ctx.registry.get("BAD"))

    assert row["connected"] is False
    assert row["detail"]


def test_connection_info_reports_other_systems_when_one_is_broken(tmp_path):
    """Một hệ với ca_bundle hỏng không được phép xoá sổ báo cáo của hệ lành.

    Không dùng transport_factory chung cho pool (nó áp cho MỌI hệ và che mất
    lỗi httpx.Client ném lúc khởi tạo — xem verify_option). Thay vào đó
    factory tự chọn: hệ lành nhận MockTransport, hệ hỏng nhận None để
    AdtSession dựng httpx.Client thật và tự ném FileNotFoundError.
    """
    def handler(request):
        if request.url.path == "/sap/public/info":
            return httpx.Response(200, content=PUBLIC_INFO)
        return httpx.Response(200, content=DISCOVERY)

    def factory(system):
        if system.name == "GOOD":
            return httpx.MockTransport(handler)
        return None

    reg = SystemRegistry(str(tmp_path / "s.json"))
    reg.upsert(System.from_dict("GOOD", {
        "url": "https://sap:44300", "username": "DEVUSER"}))
    reg.upsert(System.from_dict("BAD", {
        "url": "https://sap:44300", "username": "DEVUSER",
        "ca_bundle": str(tmp_path / "does" / "not" / "exist.pem")}))
    ctx = ToolContext(registry=reg,
                      pool=SessionPool(transport_factory=factory),
                      caps=Capabilities())

    mcp = Capture()
    admin.register(mcp, ctx, make_gate(mcp, "focused", set()))
    out = mcp.fns["GetConnectionInfo"]()

    assert "GOOD" in out and "BAD" in out
    assert "- GOOD: ✅" in out
