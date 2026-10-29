# tests/unit/test_insight.py
import urllib.parse

import httpx
import pytest

from sap_mcp.adt import navigate, query
from sap_mcp.config.registry import System
from sap_mcp.transport.session import AdtSession

SYS = System.from_dict("DEV", {"url": "https://sap:44300", "username": "U"})

TABLE = b"""<?xml version="1.0" encoding="utf-8"?>
<dataPreview:tableData xmlns:dataPreview="http://www.sap.com/adt/dataPreview">
 <dataPreview:totalRows>83</dataPreview:totalRows>
 <dataPreview:executedQueryString>SELECT BUKRS, BUTXT FROM T001</dataPreview:executedQueryString>
 <dataPreview:queryExecutionTime>0.2050000</dataPreview:queryExecutionTime>
 <dataPreview:columns>
  <dataPreview:metadata dataPreview:name="BUKRS" dataPreview:type="C"/>
  <dataPreview:dataSet>
   <dataPreview:data>1000</dataPreview:data>
   <dataPreview:data>2000</dataPreview:data>
  </dataPreview:dataSet>
 </dataPreview:columns>
 <dataPreview:columns>
  <dataPreview:metadata dataPreview:name="BUTXT" dataPreview:type="C"/>
  <dataPreview:dataSet>
   <dataPreview:data>Cong ty A</dataPreview:data>
   <dataPreview:data>Cong ty B</dataPreview:data>
  </dataPreview:dataSet>
 </dataPreview:columns>
</dataPreview:tableData>"""

ELEMENT = b"""<?xml version="1.0" encoding="utf-8"?>
<abapsource:elementInfo xmlns:abapsource="http://www.sap.com/adt/abapsource"
   xmlns:adtcore="http://www.sap.com/adt/core"
   adtcore:type="CLAS/OC" adtcore:name="CL_SALV_BS_RUNTIME_INFO">
 <abapsource:properties/>
 <abapsource:documentation rel="shorttext" type="text/plain">Runtime info</abapsource:documentation>
 <abapsource:elementInfo adtcore:type="CLAS/OM" adtcore:name="SET"/>
 <abapsource:elementInfo adtcore:type="CLAS/OM" adtcore:name="GET_DATA_REF"/>
</abapsource:elementInfo>"""

VARIABLE = b"""<?xml version="1.0" encoding="utf-8"?><abapsource:elementInfo adtcore:type="PROG/PD" adtcore:name="LT_COL" xmlns:abapsource="http://www.sap.com/adt/abapsource" xmlns:adtcore="http://www.sap.com/adt/core"><abapsource:properties><abapsource:entry abapsource:key="visibility">local</abapsource:entry><abapsource:entry abapsource:key="abapType">TYPE STANDARD TABLE OF SCARR</abapsource:entry></abapsource:properties><abapsource:elementInfo adtcore:name="PRIMARY_KEY"><abapsource:properties><abapsource:entry abapsource:key="primaryKey">true</abapsource:entry><abapsource:entry abapsource:key="keyKind">1 </abapsource:entry></abapsource:properties></abapsource:elementInfo></abapsource:elementInfo>"""

USAGE = b"""<?xml version="1.0" encoding="utf-8"?>
<usageReferences:usageReferenceResult numberOfResults="2"
   resultDescription="[S4H] Where-Used List: ZCL_X (Class)"
   xmlns:usageReferences="http://www.sap.com/adt/ris/usageReferences"
   xmlns:adtcore="http://www.sap.com/adt/core">
 <usageReferences:referencedObject uri="/sap/bc/adt/packages/slis"
    canHaveChildren="false">
  <usageReferences:adtObject adtcore:name="SLIS" adtcore:type="DEVC/K"
     adtcore:responsible="SAP"/>
 </usageReferences:referencedObject>
 <usageReferences:referencedObject uri="/sap/bc/adt/functions/groups/kkbl/fmodules/k_x"
    parentUri="/sap/bc/adt/packages/slis"
    usageInformation="gradeDirect,includeProductive">
  <usageReferences:adtObject adtcore:name="K_X"/>
 </usageReferences:referencedObject>
 <usageReferences:referencedObject uri="/sap/bc/adt/oo/classes/zcl_x/source/main#c"
    parentUri="/sap/bc/adt/oo/classes/zcl_x"
    usageInformation="gradeComponent,includeProductive">
  <usageReferences:adtObject adtcore:name="Public Section"/>
 </usageReferences:referencedObject>
</usageReferences:usageReferenceResult>"""

SOURCE = ("CLASS zcl_x DEFINITION.\n"
          "* cl_salv_bs_runtime_info trong chu thich\n"
          "  METHOD run.\n"
          "    cl_salv_bs_runtime_info=>set( ).\n"
          '    x = 1. " cl_salv_bs_runtime_info cuoi dong\n'
          "    cl_salv_bs_runtime_info=>clear_all( ).\n"
          "  ENDMETHOD.\n")


def session(routes: dict) -> AdtSession:
    def handler(request):
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        path = request.url.raw_path.decode().split("?")[0]
        for prefix, payload in routes.items():
            if path.endswith(prefix):
                if callable(payload):
                    return payload(request)
                return httpx.Response(200, content=payload)
        return httpx.Response(404, content=b"<message>khong co</message>")
    return AdtSession(SYS, transport=httpx.MockTransport(handler))


# --- đọc dữ liệu ---

def test_column_oriented_payload_becomes_rows():
    """Data Preview trả theo CỘT: mỗi <columns> ôm trọn giá trị của cột đó.
    Đọc thẳng ra là được một bảng xoay 90 độ."""
    out = query.parse_table(TABLE)
    assert out["columns"] == ["BUKRS", "BUTXT"]
    assert out["rows"] == [["1000", "Cong ty A"], ["2000", "Cong ty B"]]
    assert out["total"] == 83
    assert out["truncated"] is True
    assert out["ms"] == pytest.approx(0.205)


def test_ragged_columns_do_not_crash():
    """Cột lệch số ô là dữ liệu hỏng, nhưng zip() sẽ âm thầm CẮT mất dòng.
    Thà điền rỗng còn hơn giấu mất dữ liệu."""
    ragged = TABLE.replace(b"<dataPreview:data>Cong ty B</dataPreview:data>", b"")
    out = query.parse_table(ragged)
    assert len(out["rows"]) == 2
    assert out["rows"][1] == ["2000", ""]


def test_only_select_is_accepted():
    s = session({"/datapreview/freestyle": TABLE})
    for bad in ("DELETE FROM t001", "UPDATE t001 SET x = 1",
                "INSERT INTO t001 VALUES @w"):
        with pytest.raises(ValueError, match="SELECT"):
            query.run_query(s, bad)
    assert query.run_query(s, "SELECT bukrs FROM t001")["columns"]
    assert query.run_query(s, "WITH +x AS ( SELECT 1 ) SELECT * FROM +x")["columns"]


def test_row_cap_is_enforced_and_sent_to_sap():
    seen = {}

    def route(request):
        seen["query"] = request.url.query.decode()
        return httpx.Response(200, content=TABLE)

    s = session({"/datapreview/freestyle": route})
    query.run_query(s, "SELECT bukrs FROM t001", max_rows=99999)
    assert f"rowNumber={query.MAX_ROWS}" in seen["query"]


def test_table_contents_builds_the_select():
    seen = {}

    def route(request):
        seen["sql"] = request.content.decode()
        return httpx.Response(200, content=TABLE)

    s = session({"/datapreview/freestyle": route})
    query.table_contents(s, "t001", where="land1 = 'DE'", columns="bukrs,butxt")
    assert seen["sql"] == "SELECT bukrs,butxt FROM T001 WHERE land1 = 'DE'"


def test_bad_table_name_is_refused():
    with pytest.raises(ValueError, match="invalid table name"):
        query.table_contents(session({}), "t001; drop")


def test_semicolon_in_where_is_refused():
    with pytest.raises(ValueError, match="';'"):
        query.table_contents(session({}), "t001", where="1=1; SELECT")


def test_long_sql_is_wrapped_outside_literals():
    """SAP cắt body thành từng dòng 255 ký tự, làm đứt token ở chỗ cắt.
    Literal có khoảng trắng phải giữ nguyên trên một dòng."""
    sql = ("SELECT bukrs FROM t001 WHERE butxt <> 'A B  C'"
           + " AND bukrs <> 'X Y'" * 30 + ' " trailing comment with spaces')
    wrapped = query.wrap(sql)
    lines = wrapped.split("\n")
    assert len(lines) > 1
    assert all(len(line) <= query.LINE_MAX for line in lines)
    assert "'A B  C'" in wrapped
    assert wrapped.count("'X Y'") == 30
    assert lines[-1].endswith('" trailing comment with spaces')
    assert wrapped.split() == sql.split()


def test_short_sql_is_sent_untouched():
    sql = "SELECT bukrs\n  FROM t001   WHERE bukrs = '1000'"
    assert query.wrap(sql) == sql


# --- điều hướng ---

def test_locate_skips_comments():
    """Ký hiệu nhắc trong chú thích không phải chỗ hỏi định nghĩa, mà nó lại
    hay đứng ngay trước chỗ dùng thật — lấy nhầm là giải sai vị trí."""
    row, col = navigate.locate(SOURCE, "cl_salv_bs_runtime_info")
    assert row == 4
    assert SOURCE.split("\n")[row - 1][col:col + 23].lower() \
        == "cl_salv_bs_runtime_info"


def test_locate_skips_trailing_comment():
    row, _ = navigate.locate(SOURCE, "cl_salv_bs_runtime_info", occurrence=2)
    assert row == 6, "lần thứ 2 phải là dòng lệnh, không phải comment cuối dòng"


def test_locate_reports_a_missing_symbol():
    with pytest.raises(ValueError, match="not found"):
        navigate.locate(SOURCE, "khong_co_dau")


def test_find_definition_sends_the_source_as_body():
    """elementinfo phân tích cú pháp bản source TRONG BODY, không đọc lại từ
    hệ. Thiếu body thì không giải được ký hiệu nào."""
    seen = {}

    def element(request):
        seen["body"] = request.content.decode()
        seen["query"] = request.url.query.decode()
        return httpx.Response(200, content=ELEMENT)

    s = session({"/source/main": SOURCE.encode(), "/elementinfo": element})
    out = navigate.find_definition(s, "CLAS", "zcl_x", symbol="cl_salv_bs_runtime_info")
    assert "CLASS zcl_x" in seen["body"]
    # httpx mã hoá cả '#' và '='; so trên chuỗi thô là so nhầm thứ khác.
    assert "start=4,4" in urllib.parse.unquote(seen["query"])
    assert out["found"] and out["name"] == "CL_SALV_BS_RUNTIME_INFO"
    assert out["type"] == "CLAS/OC"
    assert out["doc"] == "Runtime info"
    assert {m["name"] for m in out["members"]} == {"SET", "GET_DATA_REF"}


def test_find_definition_needs_symbol_or_line():
    s = session({"/source/main": SOURCE.encode()})
    with pytest.raises(ValueError, match="symbol"):
        navigate.find_definition(s, "CLAS", "zcl_x")


def test_usage_references_uses_saps_own_content_type():
    """application/xml bị 415. Mock khó tính để test không xanh giả."""
    def route(request):
        if request.headers.get("content-type") != navigate.USAGE_CT:
            return httpx.Response(415, content=b"<message>unsupported</message>")
        return httpx.Response(200, content=USAGE)

    s = session({"/usageReferences": route})
    assert navigate.find_references(s, "CLAS", "zcl_x")["total"] == 2


def test_only_direct_usages_are_counted():
    """Ba loại nút trộn chung một danh sách. Nút cha là chỗ CHỨA, gradeComponent
    là thành phần của chính object đang tra — tính vào thì một class không ai
    gọi bỗng có mấy chỗ dùng."""
    out = navigate.find_references(session({"/usageReferences": USAGE}),
                                   "CLAS", "zcl_x")
    assert out["nodes"] == 3
    assert out["own_components"] == 1
    assert len(out["usages"]) == 1
    assert out["usages"][0]["name"] == "K_X"
    assert out["title"].endswith("ZCL_X (Class)")


def test_usage_is_paired_with_the_object_that_contains_it():
    """Nút con chỉ có tên, không có type. Không ghép với nút cha thì agent chỉ
    thấy 'K_X' mà không biết nó nằm ở đâu."""
    out = navigate.find_references(session({"/usageReferences": USAGE}),
                                   "CLAS", "zcl_x")
    u = out["usages"][0]
    assert u["container"] == "SLIS" and u["container_type"] == "DEVC/K"


def test_find_definition_reports_a_variables_declared_type():
    """Real NW 758 payload for an internal table: the type sits in
    properties/abapType, the only child is the table key."""
    src = "REPORT z.\nDATA lt_col TYPE STANDARD TABLE OF scarr.\n"
    s = session({"/source/main": src.encode(), "/elementinfo": VARIABLE})
    out = navigate.find_definition(s, "PROG", "z", symbol="lt_col")
    assert out["abap_type"] == "TYPE STANDARD TABLE OF SCARR"
    assert out["members"] == [{"name": "PRIMARY_KEY", "type": "table key"}]
