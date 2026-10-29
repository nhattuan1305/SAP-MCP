# tests/unit/test_tools_write.py
import httpx

from sap_mcp.config.capabilities import Capabilities
from sap_mcp.config.registry import System, SystemRegistry
from sap_mcp.tools import write
from sap_mcp.tools._registry import ToolContext, make_gate
from sap_mcp.transport.pool import SessionPool

FOCUSED = {"WriteSource", "EditSource", "Activate", "ActivatePackage",
           "CreatePackage", "GetInactiveObjects", "LockObject", "UnlockObject"}
EXPERT = {"CreateObject", "UpdateSource", "DeleteObject"}

LOCK_OK = b"""<?xml version="1.0"?><asx:abap xmlns:asx="http://www.sap.com/abapxml">
<asx:values><DATA><LOCK_HANDLE>LH1</LOCK_HANDLE></DATA></asx:values></asx:abap>"""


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
    d = {"url": "https://sap:44300", "username": "DEVUSER"}
    d.update(over)
    reg.upsert(System.from_dict("DEV", d))
    pool = SessionPool(transport_factory=lambda s: httpx.MockTransport(handler))
    return ToolContext(registry=reg, pool=pool, caps=Capabilities())


def build(handler, tmp_path, mode="expert", **over):
    mcp = Capture()
    write.register(mcp, ctx_with(handler, tmp_path, **over),
                   make_gate(mcp, mode, set()))
    return mcp


def test_registers_all_tools_in_expert_mode(tmp_path):
    assert set(build(lambda r: httpx.Response(200), tmp_path).fns) == \
        FOCUSED | EXPERT


def test_focused_mode_hides_low_level_tools(tmp_path):
    assert set(build(lambda r: httpx.Response(200), tmp_path,
                     mode="focused").fns) == FOCUSED


def test_edit_source_blocked_without_allow_write(tmp_path):
    mcp = build(lambda r: httpx.Response(200), tmp_path)
    assert "allow_write" in mcp.fns["EditSource"]("DEV", "PROG", "zt", "a", "b")


def test_activate_blocked_without_allow_write(tmp_path):
    mcp = build(lambda r: httpx.Response(200), tmp_path)
    assert "allow_write" in mcp.fns["Activate"]("DEV", "CLAS", "zcl_a")


def test_activate_reports_success(tmp_path):
    def handler(request):
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        return httpx.Response(200)

    mcp = build(handler, tmp_path, allow_write=True)
    assert mcp.fns["Activate"]("DEV", "CLAS", "zcl_a").startswith("OK")


def test_activate_package_reports_counts(tmp_path):
    inactive = (b'<?xml version="1.0"?><ioc:inactiveObjects '
                b'xmlns:ioc="http://www.sap.com/adt/ioc" '
                b'xmlns:adtcore="http://www.sap.com/adt/core">'
                b'<ioc:ref adtcore:name="ZCL_A" adtcore:type="CLAS/OC" '
                b'adtcore:uri="/sap/bc/adt/oo/classes/ZCL_A"/>'
                b'</ioc:inactiveObjects>')
    nodes = (b'<?xml version="1.0"?><asx:abap xmlns:asx="http://www.sap.com/abapxml">'
             b'<asx:values><DATA><TREE_CONTENT>'
             b'<SEU_ADT_REPOSITORY_OBJ_NODE><OBJECT_TYPE>CLAS/OC</OBJECT_TYPE>'
             b'<OBJECT_NAME>ZCL_A</OBJECT_NAME>'
             b'<OBJECT_URI>/sap/bc/adt/oo/classes/ZCL_A</OBJECT_URI>'
             b'<DESCRIPTION></DESCRIPTION></SEU_ADT_REPOSITORY_OBJ_NODE>'
             b'</TREE_CONTENT></DATA></asx:values></asx:abap>')

    def handler(request):
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        if request.method == "GET":
            return httpx.Response(200, content=inactive)
        if request.url.path.endswith("/nodestructure"):
            return httpx.Response(200, content=nodes)
        return httpx.Response(200)

    mcp = build(handler, tmp_path, allow_write=True)
    out = mcp.fns["ActivatePackage"]("DEV", "ZFI")
    assert out.startswith("OK") and "ZCL_A" in out


def test_create_package_requires_allow_write(tmp_path):
    mcp = build(lambda r: httpx.Response(200), tmp_path)
    assert "allow_write" in mcp.fns["CreatePackage"]("DEV", "$ZTEST", "Thử", "$TMP")


def test_create_package_reports_success(tmp_path):
    def handler(request):
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        return httpx.Response(201)

    mcp = build(handler, tmp_path, allow_write=True)
    out = mcp.fns["CreatePackage"]("DEV", "$ZTEST", "Thử", "$TMP")
    assert out.startswith("OK") and "$ZTEST" in out


def test_lock_and_unlock_roundtrip(tmp_path):
    def handler(request):
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        if "UNLOCK" in str(request.url.query):
            return httpx.Response(200)
        return httpx.Response(200, content=LOCK_OK)

    mcp = build(handler, tmp_path, allow_write=True)
    assert "LH1" in mcp.fns["LockObject"]("DEV", "PROG", "zt")
    assert mcp.fns["UnlockObject"]("DEV", "PROG", "zt", "LH1").startswith("OK")


def test_get_inactive_objects_lists_them(tmp_path):
    payload = (b'<?xml version="1.0"?><ioc:inactiveObjects '
               b'xmlns:ioc="http://www.sap.com/adt/ioc" '
               b'xmlns:adtcore="http://www.sap.com/adt/core">'
               b'<ioc:ref adtcore:name="ZCL_A" adtcore:type="CLAS/OC" '
               b'adtcore:uri="/sap/bc/adt/oo/classes/ZCL_A"/>'
               b'</ioc:inactiveObjects>')
    mcp = build(lambda r: httpx.Response(200, content=payload), tmp_path)
    assert "ZCL_A" in mcp.fns["GetInactiveObjects"]("DEV")


def test_update_source_requires_lock_handle(tmp_path):
    seen = {}

    def handler(request):
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        if request.method == "PUT":
            seen["url"] = str(request.url)
            return httpx.Response(200)
        return httpx.Response(200, content=b"""<?xml version="1.0"?>
<program xmlns:adtcore="http://www.sap.com/adt/core">
  <adtcore:packageRef adtcore:name="$TMP"/></program>""")

    mcp = build(handler, tmp_path, allow_write=True)
    out = mcp.fns["UpdateSource"]("DEV", "PROG", "zt", "REPORT zt.", "LH1")
    assert out.startswith("OK") and "lockHandle=LH1" in seen["url"]
