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

ADT_INFO = b"""<?xml version="1.0" encoding="utf-8"?><atom:feed xmlns:atom="http://www.w3.org/2005/Atom">
<atom:entry><atom:id>ApplicationServerName</atom:id><atom:title>sapdev_DEV_00</atom:title></atom:entry>
<atom:entry><atom:id>NodeName</atom:id><atom:title>sapdev</atom:title></atom:entry>
<atom:entry><atom:id>DBSystem</atom:id><atom:title>HDB</atom:title></atom:entry>
<atom:entry><atom:id>DBRelease</atom:id><atom:title>2.00.076</atom:title></atom:entry>
<atom:entry><atom:id>KernelRelease</atom:id><atom:title>916</atom:title></atom:entry>
<atom:entry><atom:id>KernelPatchLevel</atom:id><atom:title>100</atom:title></atom:entry>
<atom:entry><atom:id>OSName</atom:id><atom:title>Linux</atom:title></atom:entry>
</atom:feed>"""

ADT_COMPONENTS = b"""<?xml version="1.0" encoding="utf-8"?><atom:feed xmlns:atom="http://www.w3.org/2005/Atom">
<atom:entry><atom:id>S4CORE</atom:id><atom:title>108;SAPK-10801INS4CORE;0001;S/4HANA Core Applications 1</atom:title></atom:entry>
<atom:entry><atom:id>SAP_BASIS</atom:id><atom:title>758;SAPK-75801INSAPBASIS;0001;SAP Basis Component</atom:title></atom:entry>
<atom:entry><atom:id>ZADDON</atom:id><atom:title>100;SAPK-100;0000;Some add-on</atom:title></atom:entry>
</atom:feed>"""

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


def test_get_system_info_falls_back_to_public_info(tmp_path):
    # Older releases have no ADT system feeds.
    def handler(request):
        if request.url.path == "/sap/public/info":
            return httpx.Response(200, content=PUBLIC_INFO)
        return httpx.Response(404)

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


def _adt_feeds(request, public=404):
    if request.url.path == "/sap/bc/adt/system/information":
        return httpx.Response(200, content=ADT_INFO)
    if request.url.path == "/sap/bc/adt/system/components":
        return httpx.Response(200, content=ADT_COMPONENTS)
    if request.url.path == "/sap/public/info":
        return httpx.Response(public, content=PUBLIC_INFO if public == 200 else b"")
    return httpx.Response(200, content=DISCOVERY)


def test_get_system_info_works_when_public_info_is_off(tmp_path):
    # /sap/public/info is often deactivated in SICF: 404 "No application class".
    mcp = Capture()
    admin.register(mcp, ctx_with(_adt_feeds, tmp_path),
                   make_gate(mcp, "focused", set()))
    out = mcp.fns["GetSystemInfo"]("DEV")
    assert "SID: DEV" in out and "ABAP release: 758" in out
    assert "Kernel: 916 patch 100" in out and "HDB 2.00.076" in out
    assert "S4CORE     108 SP 1" in out and "(+1 more components)" in out


def test_parse_components_and_adt_info():
    comps = admin.parse_components(ADT_COMPONENTS)
    assert comps["SAP_BASIS"] == {"release": "758", "sp": "1",
                                  "description": "SAP Basis Component"}
    assert comps["ZADDON"]["sp"] == "0"
    assert admin.parse_adt_info(ADT_INFO)["sid"] == "DEV"


def test_probe_release_comes_from_components(tmp_path):
    ctx = ctx_with(_adt_feeds, tmp_path)
    assert admin.probe(ctx, ctx.registry.get("DEV"))["release"] == "758"
