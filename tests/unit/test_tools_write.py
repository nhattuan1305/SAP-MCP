# tests/unit/test_tools_write.py
import httpx

from sap_mcp.config.capabilities import Capabilities
from sap_mcp.config.registry import System, SystemRegistry
from sap_mcp.tools import write
from sap_mcp.tools._registry import ToolContext, make_gate
from sap_mcp.transport.pool import SessionPool

FOCUSED = {"WriteSource", "EditSource", "Activate", "ActivatePackage",
           "CreatePackage", "GetInactiveObjects", "LockObject", "UnlockObject",
           "DeleteObject", "PublishServiceBinding", "WriteBadiImplementation",
           "QuickFix"}
EXPERT = {"CreateObject", "UpdateSource"}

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

    posts = []
    preview = build(lambda r: posts.append(r.url.path) or handler(r),
                    tmp_path, allow_write=True)
    out = preview.fns["ActivatePackage"]("DEV", "ZFI", preview=True)
    assert out == "Would activate 1 object(s): ZCL_A"
    assert not any(p.endswith("/activation") for p in posts)


def test_create_package_requires_allow_write(tmp_path):
    mcp = build(lambda r: httpx.Response(200), tmp_path)
    assert "allow_write" in mcp.fns["CreatePackage"]("DEV", "$ZTEST", "Thử", "$TMP")


def test_create_package_reports_success(tmp_path):
    def handler(request):
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        return httpx.Response(201)

    mcp = build(handler, tmp_path, allow_write=True,
                write_packages=["$Z*", "$TMP"])
    out = mcp.fns["CreatePackage"]("DEV", "$ZTEST", "Thử", "$TMP")
    assert out.startswith("OK") and "$ZTEST" in out


def test_create_package_without_parent_creates_a_root_package(tmp_path):
    """Z packages on DEV (ZPK_TEST...) have no parent; SAP does not need one."""
    bodies = []

    def handler(request):
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        bodies.append(request.content.decode())
        return httpx.Response(201)

    mcp = build(handler, tmp_path, allow_write=True)
    out = mcp.fns["CreatePackage"]("DEV", "ZROOT", "Gốc", "", "DEVK900001")
    assert out.startswith("OK") and "ZROOT" in out
    assert '<pak:superPackage adtcore:name=""/>' in bodies[-1]


def test_create_package_rejects_package_outside_write_packages(tmp_path):
    """$TMP is allowed but $ZTEST is not: creating it would leave a package
    nothing can be written to afterwards."""
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(201)

    mcp = build(handler, tmp_path, allow_write=True)
    out = mcp.fns["CreatePackage"]("DEV", "$ZTEST", "Thử", "$TMP")
    assert out.startswith("Error:") and "write_packages" in out
    assert not calls


def meta(package):
    return (b'<?xml version="1.0"?><program '
            b'xmlns:adtcore="http://www.sap.com/adt/core">'
            b'<adtcore:packageRef adtcore:name="' + package + b'"/></program>')


LOCK_TAKEN = b"""<?xml version="1.0" encoding="utf-8"?>
<exc:exception xmlns:exc="http://www.sap.com/abapxml/types/communicationframework">
  <type id="ExceptionResourceAlreadyLocked"/>
  <message lang="EN">User NHATPD is currently editing ZT</message>
</exc:exception>"""


def lock_handler(calls, probe_locked=False):
    def handler(request):
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        query = str(request.url.query)
        if "UNLOCK" in query:
            calls.append("UNLOCK")
            return httpx.Response(200)
        if "LOCK" in query:
            calls.append("LOCK")
            if probe_locked and "UNLOCK" in calls:
                return httpx.Response(403, content=LOCK_TAKEN)
            return httpx.Response(200, content=LOCK_OK)
        return httpx.Response(200, content=meta(b"$TMP"))
    return handler


def probe_with(monkeypatch, handler):
    from sap_mcp.adt import crud
    from sap_mcp.transport.session import AdtSession
    monkeypatch.setattr(crud, "AdtSession", lambda system: AdtSession(
        system, transport=httpx.MockTransport(handler)))


def test_lock_and_unlock_roundtrip(tmp_path, monkeypatch):
    calls = []
    handler = lock_handler(calls)
    probe_with(monkeypatch, handler)
    mcp = build(handler, tmp_path, allow_write=True)
    assert "LH1" in mcp.fns["LockObject"]("DEV", "PROG", "zt")
    out = mcp.fns["UnlockObject"]("DEV", "PROG", "zt", "LH1")
    assert out.startswith("OK") and "verified" in out
    assert calls == ["LOCK", "UNLOCK", "LOCK", "UNLOCK"]


def test_unlock_reports_error_when_object_is_still_locked(tmp_path, monkeypatch):
    calls = []
    handler = lock_handler(calls, probe_locked=True)
    probe_with(monkeypatch, handler)
    mcp = build(handler, tmp_path, allow_write=True)
    out = mcp.fns["UnlockObject"]("DEV", "PROG", "zt", "WRONG")
    assert out.startswith("Error:") and "still locked" in out


def test_lock_refuses_sap_standard_object(tmp_path):
    calls = []

    def handler(request):
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        if "LOCK" in str(request.url.query):
            calls.append("LOCK")
        return httpx.Response(200, content=meta(b"STUN"))

    mcp = build(handler, tmp_path, allow_write=True)
    out = mcp.fns["LockObject"]("DEV", "PROG", "rsparam")
    assert out.startswith("Error:") and "standard" in out
    assert calls == []


def test_lock_refuses_package_outside_write_packages(tmp_path):
    calls = []

    def handler(request):
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        if "LOCK" in str(request.url.query):
            calls.append("LOCK")
        return httpx.Response(200, content=meta(b"ZOTHER"))

    mcp = build(handler, tmp_path, allow_write=True, write_packages=["$TMP"])
    out = mcp.fns["LockObject"]("DEV", "PROG", "zt")
    assert out.startswith("Error:") and "write_packages" in out
    assert calls == []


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


def delete_handler(package="$TMP", deletable="true", log=None):
    state = {"gone": False}

    def handler(request):
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        if log is not None:
            log.append((request.method, request.url.path))
        path = request.url.path
        if path.endswith("/deletion/check"):
            return httpx.Response(200, content=(
                f'<del:checkResponse xmlns:del="http://www.sap.com/adt/deletion">'
                f'<del:object del:isDeletable="{deletable}"><del:message '
                f'del:type="E"><del:text>Package contains 1 object</del:text>'
                f'</del:message></del:object></del:checkResponse>').encode())
        if path.endswith("/deletion/delete"):
            state["gone"] = True
            return httpx.Response(200, content=(
                b'<del:deletionResult xmlns:del="http://www.sap.com/adt/deletion">'
                b'<del:object del:isDeleted="true"/></del:deletionResult>'))
        if state["gone"]:
            return httpx.Response(404)
        return httpx.Response(200, content=(
            f'<program:abapProgram xmlns:program="p" xmlns:adtcore="http://www.sap.com/adt/core">'
            f'<adtcore:packageRef adtcore:name="{package}"/></program:abapProgram>').encode())
    return handler


def test_delete_object_needs_allow_write_then_allow_delete(tmp_path):
    log = []
    off = build(delete_handler(log=log), tmp_path, mode="focused")
    assert "allow_write" in off.fns["DeleteObject"]("DEV", "PROG", "zmcp_x")
    no_delete = build(delete_handler(log=log), tmp_path, mode="focused",
                      allow_write=True)
    assert "allow_delete" in no_delete.fns["DeleteObject"]("DEV", "PROG", "zmcp_x")
    assert not any("/deletion/" in p for _, p in log)


def test_delete_object_refuses_standard_objects_before_asking_sap(tmp_path):
    log = []
    mcp = build(delete_handler(package="STUN", log=log), tmp_path,
                allow_write=True, allow_delete=True)
    assert "SAP standard namespace" in mcp.fns["DeleteObject"]("DEV", "PROG", "rsparam")
    assert not any("/deletion/" in p for _, p in log)


def test_delete_object_reports_a_missing_object_as_not_found(tmp_path):
    """It used to say 'could not determine the target package'."""
    def handler(request):
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        return httpx.Response(404)

    mcp = build(handler, tmp_path, allow_write=True, allow_delete=True)
    out = mcp.fns["DeleteObject"]("DEV", "PROG", "zmcp_nope")
    assert out == "Error: PROG ZMCP_NOPE not found. Nothing was deleted"


def test_delete_object_gates_a_package_on_its_own_name(tmp_path):
    mcp = build(delete_handler(), tmp_path, allow_write=True, allow_delete=True,
                write_packages=["$TMP"])
    out = mcp.fns["DeleteObject"]("DEV", "DEVC", "$zmcp_pkg")
    assert "not in write_packages" in out and "$ZMCP_PKG" in out


def test_delete_object_returns_sap_refusal(tmp_path):
    mcp = build(delete_handler(deletable="false"), tmp_path, allow_write=True,
                allow_delete=True, write_packages=["$Z*", "$TMP"])
    out = mcp.fns["DeleteObject"]("DEV", "DEVC", "$zmcp_pkg")
    assert out.startswith("Error: SAP refuses to delete DEVC $ZMCP_PKG")
    assert "Package contains 1 object" in out


def test_delete_object_deletes_and_verifies(tmp_path):
    log = []
    mcp = build(delete_handler(log=log), tmp_path, allow_write=True,
                allow_delete=True)
    assert mcp.fns["DeleteObject"]("DEV", "PROG", "zmcp_x") == "OK: deleted PROG ZMCP_X"
    assert ("POST", "/sap/bc/adt/deletion/delete") in log
