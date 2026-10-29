# tests/unit/test_source.py
import httpx
import pytest

from sap_mcp.adt import source
from sap_mcp.config.registry import System
from sap_mcp.transport.errors import AdtError
from sap_mcp.transport.session import AdtSession

SYS = System.from_dict("DEV", {"url": "https://sap:44300", "username": "U"})

CLASS_META = b"""<?xml version="1.0" encoding="utf-8"?>
<class:abapClass xmlns:class="http://www.sap.com/adt/oo/classes"
                 xmlns:adtcore="http://www.sap.com/adt/core"
                 adtcore:name="ZCL_A">
  <adtcore:packageRef adtcore:name="ZFI_CORE"/>
  <class:include class:includeType="definitions"/>
  <class:include class:includeType="testclasses"/>
</class:abapClass>"""

OUTLINE = b"""<?xml version="1.0" encoding="utf-8"?>
<abapsource:objectStructureElement
    xmlns:abapsource="http://www.sap.com/adt/abapsource"
    xmlns:adtcore="http://www.sap.com/adt/core" adtcore:name="ZCL_A">
  <objectStructureElement adtcore:name="CONSTRUCTOR" adtcore:type="CLAS/OM"
                          visibility="public"/>
  <objectStructureElement adtcore:name="GET_DATA" adtcore:type="CLAS/OM"
                          visibility="public"/>
  <objectStructureElement adtcore:name="MV_ID" adtcore:type="CLAS/OA"
                          visibility="private"/>
</abapsource:objectStructureElement>"""


def sess(handler) -> AdtSession:
    return AdtSession(SYS, transport=httpx.MockTransport(handler))


def test_get_source_reads_program():
    def handler(request):
        assert request.url.path == "/sap/bc/adt/programs/programs/ZTEST/source/main"
        assert request.headers["accept"] == "text/plain"
        return httpx.Response(200, text="REPORT ztest.")

    assert source.get_source(sess(handler), "PROG", "ztest") == "REPORT ztest."


def test_get_source_function_module_uses_parent():
    def handler(request):
        assert request.url.path == \
            "/sap/bc/adt/functions/groups/ZFG/fmodules/Z_FM/source/main"
        return httpx.Response(200, text="FUNCTION z_fm.")

    assert source.get_source(sess(handler), "FUNC", "z_fm",
                             parent="zfg") == "FUNCTION z_fm."


def test_get_source_class_include():
    def handler(request):
        assert request.url.path == "/sap/bc/adt/oo/classes/ZCL_A/includes/testclasses"
        return httpx.Response(200, text="CLASS ltcl_test DEFINITION.")

    got = source.get_source(sess(handler), "CLAS", "zcl_a",
                            include="testclasses")
    assert got.startswith("CLASS ltcl_test")


def test_get_source_missing_object_raises():
    def handler(request):
        return httpx.Response(404)

    with pytest.raises(AdtError) as exc:
        source.get_source(sess(handler), "CLAS", "zcl_nope")
    assert "ZCL_NOPE" in str(exc.value)


def test_get_by_uri_strips_host_and_query():
    seen = {}

    def handler(request):
        seen["path"] = request.url.path
        return httpx.Response(200, text="src")

    source.get_by_uri(sess(handler),
                      "/sap/bc/adt/oo/classes/ZCL_A/source/main?version=active")
    assert seen["path"] == "/sap/bc/adt/oo/classes/ZCL_A/source/main"


def test_get_by_uri_appends_source_main_when_absent():
    seen = {}

    def handler(request):
        seen["path"] = request.url.path
        return httpx.Response(200, text="src")

    source.get_by_uri(sess(handler), "/sap/bc/adt/oo/classes/ZCL_A")
    assert seen["path"] == "/sap/bc/adt/oo/classes/ZCL_A/source/main"


def test_get_by_uri_program_include_gets_source_main():
    """URI include từ SearchObject/GetPackage không có /source/main. Trước
    fix, chữ '/includes/' làm nó bị coi như include của class, SAP trả 406
    và grep âm thầm báo 'không khớp'."""
    seen = []

    def handler(request):
        seen.append(request.url.path)
        return httpx.Response(200, text="src")

    source.get_by_uri(sess(handler), "/sap/bc/adt/programs/includes/zxm06u22")
    source.get_by_uri(sess(handler),
                      "/sap/bc/adt/oo/classes/zcl_a/includes/definitions")
    assert seen == ["/sap/bc/adt/programs/includes/zxm06u22/source/main",
                    "/sap/bc/adt/oo/classes/zcl_a/includes/definitions"]


def test_object_package_reads_package_ref():
    def handler(request):
        return httpx.Response(200, content=CLASS_META)

    assert source.object_package(sess(handler), "CLAS", "zcl_a") == "ZFI_CORE"


def test_object_package_returns_none_when_missing():
    def handler(request):
        return httpx.Response(404)

    assert source.object_package(sess(handler), "CLAS", "zcl_a") is None


def _one_cell(value: str) -> bytes:
    return (b'<?xml version="1.0"?><dataPreview:tableData '
            b'xmlns:dataPreview="http://www.sap.com/adt/dataPreview">'
            b'<dataPreview:totalRows>1</dataPreview:totalRows>'
            b'<dataPreview:columns><dataPreview:metadata dataPreview:name="DEVCLASS"/>'
            b'<dataPreview:dataSet><dataPreview:data>' + value.encode() +
            b'</dataPreview:data></dataPreview:dataSet></dataPreview:columns>'
            b'</dataPreview:tableData>')


@pytest.mark.parametrize("object_type,name,parent,wanted", [
    ("FUNC", "Z_FM", "ZFG", "OBJECT = 'FUGR' AND OBJ_NAME = 'ZFG'"),
    ("INCL", "LZCOLL$01", None, "OBJECT = 'FUGR' AND OBJ_NAME = 'ZCOLL'"),
])
def test_object_package_of_func_and_incl_comes_from_tadir(object_type, name,
                                                           parent, wanted):
    """Their ADT metadata has no packageRef (DEV, 758), so the gate used to
    refuse every function module and include with 'no target package'."""
    sqls = []

    def handler(request):
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        sql = request.content.decode().upper()
        sqls.append(sql)
        if "OBJECT = 'PROG'" in sql:
            return httpx.Response(200, content=_one_cell(""))
        return httpx.Response(200, content=_one_cell("ZPKG"))

    assert source.object_package(sess(handler), object_type, name,
                                 parent) == "ZPKG"
    assert any(wanted in sql for sql in sqls)


def test_object_structure_lists_members():
    def handler(request):
        return httpx.Response(200, content=OUTLINE)

    members = source.object_structure(sess(handler), "zcl_a")
    assert {"name": "GET_DATA", "type": "CLAS/OM",
            "visibility": "public"} in members
    assert len(members) == 3


def test_object_structure_excludes_the_class_container():
    """Phần tử gốc mang tên class và trùng tag với thành viên — không được
    đếm nó thành một thành viên."""
    def handler(request):
        return httpx.Response(200, content=OUTLINE)

    members = source.object_structure(sess(handler), "zcl_a")
    assert all(m["name"] != "ZCL_A" for m in members)
    assert [m["name"] for m in members] == ["CONSTRUCTOR", "GET_DATA", "MV_ID"]


def test_put_source_sends_lock_handle_and_transport():
    seen = {}

    def handler(request):
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        seen["url"] = str(request.url)
        seen["body"] = request.content
        seen["stateful"] = request.headers.get("x-sap-adt-sessiontype")
        return httpx.Response(200)

    source.put_source(sess(handler), "PROG", "ztest", "REPORT z.",
                      lock_handle="LH1", transport="DEVK900123")
    assert "lockHandle=LH1" in seen["url"]
    assert "corrNr=DEVK900123" in seen["url"]
    assert seen["body"] == b"REPORT z."
    assert seen["stateful"] == "stateful"


def test_put_source_omits_corr_nr_when_no_transport():
    seen = {}

    def handler(request):
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        seen["url"] = str(request.url)
        return httpx.Response(200)

    source.put_source(sess(handler), "PROG", "ztest", "REPORT z.",
                      lock_handle="LH1")
    assert "corrNr" not in seen["url"]


# --- cửa sổ dòng: đọc một đoạn thay vì cả object ---

WINDOW_SRC = "\n".join(f"line {i}" for i in range(1, 21))


def test_window_without_arguments_returns_the_whole_source():
    assert source.window(WINDOW_SRC) == WINDOW_SRC


def test_window_covering_everything_adds_no_header():
    """Không cắt gì thì không được dán thêm dòng nào: đó vẫn là bản đầy đủ,
    và bản đầy đủ mới đem đi UpdateSource được."""
    assert source.window(WINDOW_SRC, 1, 20) == WINDOW_SRC


def test_window_by_line_range():
    out = source.window(WINDOW_SRC, from_line=5, to_line=7).split("\n")
    assert out[1:] == ["line 5", "line 6", "line 7"]
    assert "5–7 / 20" in out[0]


def test_window_says_loudly_that_it_is_a_fragment():
    """Chu trình bình thường ở đây là đọc source rồi ghi lại. Ghi đè cả object
    bằng một cửa sổ 3 dòng là XOÁ 17 dòng còn lại — cảnh báo phải nằm ngay
    trong chuỗi trả về, và phải là chú thích ABAP hợp lệ."""
    head = source.window(WINDOW_SRC, 5, 7).split("\n")[0]
    assert head.startswith("*")
    assert "THIS IS AN EXCERPT" in head


def test_window_clamps_to_the_end_of_the_source():
    out = source.window(WINDOW_SRC, from_line=18, to_line=999)
    assert out.strip().endswith("line 20")
    assert "18–20 / 20" in out


def test_window_around_a_symbol():
    text = "\n".join(["a", "b", "SELECT * FROM t001", "d", "e"])
    out = source.window(text, around="select", context=1).split("\n")
    assert out[1:] == ["b", "SELECT * FROM t001", "d"]


def test_window_around_skips_comment_lines():
    text = "\n".join(["* SELECT nhac trong chu thich", "x = 1.",
                      "SELECT * FROM t001", "y = 2."])
    out = source.window(text, around="select", context=0)
    assert out.split("\n")[1] == "SELECT * FROM t001"


def test_window_rejects_a_line_past_the_end():
    with pytest.raises(ValueError, match="only 20 lines"):
        source.window(WINDOW_SRC, from_line=99)


def test_window_rejects_an_inverted_range():
    with pytest.raises(ValueError, match="empty line range"):
        source.window(WINDOW_SRC, from_line=10, to_line=4)


def test_window_reports_a_symbol_that_is_not_there():
    with pytest.raises(ValueError, match="not found"):
        source.window(WINDOW_SRC, around="khong_co_dau")
