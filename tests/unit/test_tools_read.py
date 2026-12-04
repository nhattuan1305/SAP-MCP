# tests/unit/test_tools_read.py
import httpx

from sap_mcp.config.capabilities import Capabilities
from sap_mcp.config.registry import System, SystemRegistry
from sap_mcp.tools import read, search
from sap_mcp.tools._registry import ToolContext, make_gate
from sap_mcp.transport.pool import SessionPool

FOCUSED_READ = {"GetSource", "GetObjectStructure", "GetClassInfo",
                "GetPackage", "GetFunctionGroup", "SyntaxCheck",
                "GetObjectInfo", "GetTypeHierarchy", "RunATC",
                "GetApiReleaseState", "GetBadi"}
EXPERT_READ = {"GetProgram", "GetClass", "GetInterface", "GetInclude",
               "GetFunction", "GetClassInclude"}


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


def ctx_with(handler, tmp_path) -> ToolContext:
    reg = SystemRegistry(str(tmp_path / "s.json"))
    reg.upsert(System.from_dict("DEV", {"url": "https://sap:44300",
                                        "username": "U"}))
    pool = SessionPool(transport_factory=lambda s: httpx.MockTransport(handler))
    return ToolContext(registry=reg, pool=pool, caps=Capabilities())


def build(module, handler, tmp_path, mode="expert"):
    mcp = Capture()
    module.register(mcp, ctx_with(handler, tmp_path), make_gate(mcp, mode, set()))
    return mcp


def test_read_registers_all_tools_in_expert_mode(tmp_path):
    mcp = build(read, lambda r: httpx.Response(200), tmp_path)
    assert set(mcp.fns) == FOCUSED_READ | EXPERT_READ


def test_read_focused_mode_hides_narrow_wrappers(tmp_path):
    mcp = build(read, lambda r: httpx.Response(200), tmp_path, mode="focused")
    assert set(mcp.fns) == FOCUSED_READ


def test_search_registers_five_tools_in_expert_mode(tmp_path):
    mcp = build(search, lambda r: httpx.Response(200), tmp_path)
    assert set(mcp.fns) == {"SearchObject", "GrepObjects", "GrepPackages",
                            "GrepObject", "GrepPackage"}


def test_search_focused_mode_keeps_plural_forms(tmp_path):
    mcp = build(search, lambda r: httpx.Response(200), tmp_path, mode="focused")
    assert set(mcp.fns) == {"SearchObject", "GrepObjects", "GrepPackages"}


def test_get_source_tool_returns_source(tmp_path):
    mcp = build(read, lambda r: httpx.Response(200, text="REPORT zt."), tmp_path)
    assert mcp.fns["GetSource"]("DEV", "PROG", "ztest") == "REPORT zt."


def test_narrow_wrappers_delegate_to_get_source(tmp_path):
    seen = {}

    def handler(request):
        seen["path"] = request.url.path
        return httpx.Response(200, text="CLASS zcl_a DEFINITION.")

    mcp = build(read, handler, tmp_path)
    assert mcp.fns["GetClass"]("DEV", "zcl_a").startswith("CLASS")
    assert seen["path"] == "/sap/bc/adt/oo/classes/ZCL_A/source/main"


def _tfdir(pname):
    cell = f"<dp:data>{pname}</dp:data>" if pname else ""
    return (f'<dp:tableData xmlns:dp="http://www.sap.com/adt/dataPreview">'
            f'<dp:totalRows>{1 if pname else 0}</dp:totalRows><dp:columns>'
            f'<dp:metadata dp:name="PNAME"/><dp:dataSet>{cell}</dp:dataSet>'
            f'</dp:columns></dp:tableData>')


def test_get_function_looks_up_group_from_tfdir(tmp_path):
    seen = {}

    def handler(r):
        if r.url.path.endswith("/datapreview/freestyle"):
            seen["sql"] = r.content.decode()
            return httpx.Response(200, text=_tfdir("SAPLZ_FI_009"))
        seen["path"] = r.url.path
        return httpx.Response(200, text="FUNCTION z_fm.")

    mcp = build(read, handler, tmp_path)
    assert mcp.fns["GetFunction"]("DEV", "z_fm", "") == "FUNCTION z_fm."
    assert "funcname = 'Z_FM'" in seen["sql"]
    assert seen["path"] == ("/sap/bc/adt/functions/groups/Z_FI_009"
                            "/fmodules/Z_FM/source/main")


def test_get_function_reports_unknown_function(tmp_path):
    def handler(r):
        return httpx.Response(200, text=_tfdir(""))

    out = build(read, handler, tmp_path).fns["GetFunction"]("DEV", "z_nope", "")
    assert out.startswith("Error:") and "TFDIR" in out


def test_get_source_tool_reports_unknown_system(tmp_path):
    mcp = build(read, lambda r: httpx.Response(200), tmp_path)
    out = mcp.fns["GetSource"]("QAS", "PROG", "ztest")
    assert out.startswith("Error:") and "QAS" in out


def test_syntax_check_tool_formats_messages(tmp_path):
    payload = """<?xml version="1.0"?>
<chkrun:checkRunReports xmlns:chkrun="http://www.sap.com/adt/checkrun">
  <chkrun:checkMessage chkrun:type="E" chkrun:shortText="Sai cú pháp"
     chkrun:uri="/x#start=7"/></chkrun:checkRunReports>""".encode("utf-8")

    def handler(request):
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        if request.method == "GET":
            return httpx.Response(200, text="REPORT zt.")
        return httpx.Response(200, content=payload)

    mcp = build(read, handler, tmp_path)
    out = mcp.fns["SyntaxCheck"]("DEV", "PROG", "ztest")
    assert "1 error(s)" in out and "line 7" in out


def test_grep_packages_accepts_multiple_packages(tmp_path):
    packages_seen = []

    def handler(request):
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        if request.method == "POST":
            packages_seen.append(request.url.params.get("parent_name"))
            return httpx.Response(200, content=b"<empty/>")
        return httpx.Response(200, text="")

    mcp = build(search, handler, tmp_path)
    mcp.fns["GrepPackages"]("DEV", ["zfi", "zmm"], "target")
    assert packages_seen == ["ZFI", "ZMM"]


# --- đọc từng phần thay vì cả object ---

WIDE = "\n".join([f"  x = {i}." for i in range(1, 101)]
                 + ["  SELECT * FROM t001 INTO TABLE @DATA(lt)."])


def test_get_source_returns_everything_by_default(tmp_path):
    """Mặc định phải nguyên vẹn: chu trình GetSource → UpdateSource ghi đè cả
    object, một bản bị cắt lặng lẽ sẽ xoá mất phần còn lại."""
    mcp = build(read, lambda r: httpx.Response(200, text=WIDE), tmp_path)
    assert mcp.fns["GetSource"]("DEV", "PROG", "zt") == WIDE


def test_get_source_takes_a_line_range(tmp_path):
    mcp = build(read, lambda r: httpx.Response(200, text=WIDE), tmp_path)
    out = mcp.fns["GetSource"]("DEV", "PROG", "zt", from_line=3, to_line=5)
    assert out.split("\n")[1:] == ["  x = 3.", "  x = 4.", "  x = 5."]


def test_get_source_windows_around_a_symbol(tmp_path):
    mcp = build(read, lambda r: httpx.Response(200, text=WIDE), tmp_path)
    out = mcp.fns["GetSource"]("DEV", "PROG", "zt", around="SELECT", context=2)
    assert "x = 99." in out and "x = 1." not in out
    assert "101 / 101" in out.split("\n")[0]


def test_get_source_window_warns_it_is_a_fragment(tmp_path):
    mcp = build(read, lambda r: httpx.Response(200, text=WIDE), tmp_path)
    out = mcp.fns["GetSource"]("DEV", "PROG", "zt", from_line=3, to_line=5)
    assert out.startswith("*") and "THIS IS AN EXCERPT" in out


def test_get_source_window_error_does_not_raise(tmp_path):
    mcp = build(read, lambda r: httpx.Response(200, text=WIDE), tmp_path)
    out = mcp.fns["GetSource"]("DEV", "PROG", "zt", around="khong_co_dau")
    assert out.startswith("Error:") and "not found" in out


def test_get_package_says_when_it_stopped_early(tmp_path):
    body = ('<?xml version="1.0" encoding="utf-8"?><asx:abap '
            'xmlns:asx="http://www.sap.com/abapxml"><asx:values><DATA>'
            '<TREE_CONTENT>'
            + "".join(f"<SEU_ADT_REPOSITORY_OBJ_NODE>"
                      f"<OBJECT_TYPE>CLAS/OC</OBJECT_TYPE>"
                      f"<OBJECT_NAME>ZCL_{i}</OBJECT_NAME>"
                      f"<OBJECT_URI>/sap/bc/adt/oo/classes/zcl_{i}</OBJECT_URI>"
                      f"</SEU_ADT_REPOSITORY_OBJ_NODE>" for i in range(10))
            + '</TREE_CONTENT></DATA></asx:values></asx:abap>').encode()

    def handler(request):
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        return httpx.Response(200, content=body)

    mcp = build(read, handler, tmp_path)
    out = mcp.fns["GetPackage"]("DEV", "ZBIG", max_objects=3)
    assert out.count("ZCL_") == 3
    # Cắt mà không nói là để agent tin rằng nó đã thấy hết package.
    assert "stopped at 3 objects" in out


def test_get_package_stays_silent_when_nothing_was_cut(tmp_path):
    body = ('<?xml version="1.0" encoding="utf-8"?><asx:abap '
            'xmlns:asx="http://www.sap.com/abapxml"><asx:values><DATA>'
            '<TREE_CONTENT><SEU_ADT_REPOSITORY_OBJ_NODE>'
            '<OBJECT_TYPE>CLAS/OC</OBJECT_TYPE><OBJECT_NAME>ZCL_A</OBJECT_NAME>'
            '<OBJECT_URI>/sap/bc/adt/oo/classes/zcl_a</OBJECT_URI>'
            '</SEU_ADT_REPOSITORY_OBJ_NODE></TREE_CONTENT>'
            '</DATA></asx:values></asx:abap>').encode()

    def handler(request):
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        return httpx.Response(200, content=body)

    mcp = build(read, handler, tmp_path)
    assert "stopped at" not in mcp.fns["GetPackage"]("DEV", "ZSMALL")


def test_get_source_reads_by_uri_from_search(tmp_path):
    seen = {}

    def handler(r):
        seen["path"] = r.url.path
        return httpx.Response(200, text="* include")

    mcp = build(read, handler, tmp_path)
    out = mcp.fns["GetSource"]("DEV", uri="/sap/bc/adt/programs/includes/lz_fi_009f01")
    assert out == "* include"
    assert seen["path"] == "/sap/bc/adt/programs/includes/lz_fi_009f01/source/main"


def test_get_source_needs_uri_or_type_and_name(tmp_path):
    mcp = build(read, lambda r: httpx.Response(200, text="x"), tmp_path)
    out = mcp.fns["GetSource"]("DEV", name="ZX")
    assert out.startswith("Error:") and "uri" in out


def test_class_info_falls_back_to_interface(tmp_path):
    meta = (b'<intf:abapInterface xmlns:intf="http://www.sap.com/adt/oo/interfaces"'
            b' xmlns:adtcore="http://www.sap.com/adt/core" adtcore:name="IF_X"/>')

    def handler(r):
        if "/oo/classes/" in r.url.path:
            return httpx.Response(404, text="Resource CLASS if_x does not exist")
        if r.url.path.endswith("/objectstructure"):
            return httpx.Response(200, content=b"")
        return httpx.Response(200, content=meta)

    mcp = build(read, handler, tmp_path)
    assert mcp.fns["GetClassInfo"]("DEV", "if_x").startswith("IF_X (interface)")
    assert mcp.fns["GetObjectStructure"]("DEV", "if_x") == "(no components)"
