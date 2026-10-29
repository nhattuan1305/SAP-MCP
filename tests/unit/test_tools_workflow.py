import httpx

from sap_mcp.config.capabilities import Capabilities
from sap_mcp.config.registry import System, SystemRegistry
from sap_mcp.tools import cts, workflow
from sap_mcp.tools._registry import ToolContext, make_gate
from sap_mcp.transport.pool import SessionPool

DISCOVERY = b"""<?xml version="1.0"?>
<app:service xmlns:app="http://www.w3.org/2007/app"><app:workspace>
  <app:collection href="/sap/bc/adt/cts/transportrequests"/>
</app:workspace></app:service>"""

TR_XML = """<?xml version="1.0"?>
<tm:root xmlns:tm="http://www.sap.com/cts/adt/tm">
  <tm:request tm:number="DEVK900123" tm:desc="Sửa FI" tm:type="K"
              tm:status="D" tm:target="QAS"/>
</tm:root>""".encode("utf-8")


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


def build(module, handler, tmp_path, mode="expert", disabled=None, **over):
    mcp = Capture()
    module.register(mcp, ctx_with(handler, tmp_path, **over),
                    make_gate(mcp, mode, disabled or set()))
    return mcp


def test_workflow_registers_five_focused_tools(tmp_path):
    mcp = build(workflow, lambda r: httpx.Response(200), tmp_path,
                mode="focused")
    assert set(mcp.fns) == {"CompareSource", "CloneObject", "PrettyPrint",
                            "ImportFromFile", "ExportToFile"}


def test_cts_registers_five_tools_in_expert_mode(tmp_path):
    mcp = build(cts, lambda r: httpx.Response(200, content=DISCOVERY), tmp_path)
    assert set(mcp.fns) == {"ListTransports", "GetTransport", "CreateTransport",
                            "ReleaseTransport", "DeleteTransport"}


def test_cts_focused_mode_keeps_list_and_create(tmp_path):
    mcp = build(cts, lambda r: httpx.Response(200, content=DISCOVERY), tmp_path,
                mode="focused")
    assert set(mcp.fns) == {"ListTransports", "CreateTransport"}


def test_cts_group_disabled_registers_nothing(tmp_path):
    mcp = build(cts, lambda r: httpx.Response(200), tmp_path,
                disabled={"C"})
    assert mcp.fns == {}


def test_list_transports_formats_rows(tmp_path):
    def handler(request):
        if request.url.path.endswith("/discovery"):
            return httpx.Response(200, content=DISCOVERY)
        return httpx.Response(200, content=TR_XML)

    mcp = build(cts, handler, tmp_path, mode="focused")
    out = mcp.fns["ListTransports"]("DEV")
    assert "DEVK900123" in out and "Sửa FI" in out


def test_list_transports_reports_missing_cts_collection(tmp_path):
    empty = b'<?xml version="1.0"?><app:service xmlns:app="http://www.w3.org/2007/app"/>'
    mcp = build(cts, lambda r: httpx.Response(200, content=empty), tmp_path,
                mode="focused")
    out = mcp.fns["ListTransports"]("DEV")
    assert out.startswith("Error:") and "cts" in out


def test_create_transport_requires_allow_write(tmp_path):
    mcp = build(cts, lambda r: httpx.Response(200, content=DISCOVERY), tmp_path)
    assert "allow_write" in mcp.fns["CreateTransport"]("DEV", "Thử")


def test_delete_transport_requires_allow_delete(tmp_path):
    """allow_write alone must not let the agent delete: allow_delete is the
    switch users turn off to mean "no deleting"."""
    seen = []

    def handler(request):
        seen.append(request.method)
        return httpx.Response(200, content=DISCOVERY)

    mcp = build(cts, handler, tmp_path, allow_write=True)
    out = mcp.fns["DeleteTransport"]("DEV", "DEVK900123")
    assert "allow_delete" in out
    assert "DELETE" not in seen


def test_create_transport_refused_when_only_local_packages_are_writable(tmp_path):
    calls = []

    def handler(request):
        calls.append(request.method)
        return httpx.Response(200, content=DISCOVERY)

    mcp = build(cts, handler, tmp_path, allow_write=True,
                write_packages=["$TMP", "$Z*"])
    out = mcp.fns["CreateTransport"]("DEV", "Thử")
    assert out.startswith("Error:") and "local packages" in out
    assert "POST" not in calls


def test_pretty_print_returns_formatted_source(tmp_path):
    def handler(request):
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        return httpx.Response(200, text="REPORT ztest.")

    mcp = build(workflow, handler, tmp_path)
    assert mcp.fns["PrettyPrint"]("DEV", "report ztest.") == "REPORT ztest."


def test_compare_source_returns_diff(tmp_path):
    def handler(request):
        if "ZCL_A" in request.url.path:
            return httpx.Response(200, text="line1\n")
        return httpx.Response(200, text="line2\n")

    mcp = build(workflow, handler, tmp_path)
    out = mcp.fns["CompareSource"]("DEV", "CLAS", "zcl_a", "CLAS", "zcl_b")
    assert "-line1" in out and "+line2" in out


def test_export_to_file_writes_file(tmp_path):
    mcp = build(workflow, lambda r: httpx.Response(200, text="REPORT zt."),
                tmp_path)
    out = mcp.fns["ExportToFile"]("DEV", "PROG", "zt", str(tmp_path))
    assert out.startswith("OK")
    assert (tmp_path / "zt.prog.abap").read_text(encoding="utf-8") == "REPORT zt."


def test_import_from_file_reports_missing_file(tmp_path):
    mcp = build(workflow, lambda r: httpx.Response(200), tmp_path)
    out = mcp.fns["ImportFromFile"]("DEV", str(tmp_path / "khong_co.prog.abap"))
    assert out.startswith("Error:") and "not found" in out and "khong_co.prog.abap" in out


def test_clone_object_blocked_without_allow_write(tmp_path):
    mcp = build(workflow, lambda r: httpx.Response(200, text="x"), tmp_path)
    out = mcp.fns["CloneObject"]("DEV", "CLAS", "zcl_a", "zcl_b", "$TMP")
    assert "allow_write" in out


def pretty_handler(check, seen=None):
    def handler(request):
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        if request.url.path.endswith("/checkruns"):
            if seen is not None:
                seen.append(request.content.decode())
            return httpx.Response(200, content=check)
        return httpx.Response(200, text="DATA LV TYPE I.\r\nFOO BAR.")
    return handler


CHECK_ERR = (b'<chkrun:checkRunReports xmlns:chkrun="http://www.sap.com/adt/checkrun">'
             b'<chkrun:checkMessage chkrun:type="E" chkrun:shortText="FOO is unknown"'
             b' chkrun:uri="/x#start=3,0"/></chkrun:checkRunReports>')


def test_pretty_print_warns_about_syntax_errors(tmp_path):
    import base64
    import re
    seen = []
    mcp = build(workflow, pretty_handler(CHECK_ERR, seen), tmp_path)
    out = mcp.fns["PrettyPrint"]("DEV", "data lv type i.\nfoo bar.")
    assert out.startswith("Warning: the source has syntax errors")
    # A fragment is checked with a REPORT line in front; lines are shifted back.
    assert "FOO is unknown (line 2)" in out
    assert out.endswith("DATA LV TYPE I.\r\nFOO BAR.")
    content = re.search(r"<chkrun:content>([^<]+)<", seen[0]).group(1)
    assert base64.b64decode(content).decode().startswith("REPORT ")


def test_pretty_print_checks_global_class_under_its_name(tmp_path):
    seen = []
    mcp = build(workflow, pretty_handler(b"<empty/>", seen), tmp_path)
    out = mcp.fns["PrettyPrint"]("DEV", "CLASS zcl_a DEFINITION PUBLIC.\nENDCLASS.")
    assert not out.startswith("Warning")
    assert "/OO/CLASSES/ZCL_A" in seen[0].upper()


def test_create_transport_refuses_an_empty_description(tmp_path):
    calls = []

    def handler(request):
        calls.append(request.method)
        return httpx.Response(200, content=DISCOVERY)

    mcp = build(cts, handler, tmp_path, allow_write=True)
    out = mcp.fns["CreateTransport"]("DEV", "  ")
    assert out.startswith("Error:") and "description" in out
    assert "POST" not in calls
