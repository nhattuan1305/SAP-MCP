# tests/unit/test_search.py
import httpx
import pytest

from sap_mcp.adt import search, uri
from sap_mcp.config.registry import System
from sap_mcp.transport.session import AdtSession

SYS = System.from_dict("DEV", {"url": "https://sap:44300", "username": "U"})

SEARCH_XML = b"""<?xml version="1.0" encoding="utf-8"?>
<adtcore:objectReferences xmlns:adtcore="http://www.sap.com/adt/core">
  <adtcore:objectReference adtcore:name="ZCL_ORDER" adtcore:type="CLAS/OC"
     adtcore:uri="/sap/bc/adt/oo/classes/zcl_order"
     adtcore:packageName="ZSD" adtcore:description="Order"/>
  <adtcore:objectReference adtcore:name="ZCL_ORDER_ITEM" adtcore:type="CLAS/OC"
     adtcore:uri="/sap/bc/adt/oo/classes/zcl_order_item" adtcore:packageName="ZSD"/>
</adtcore:objectReferences>"""


def node(name, otype, uri_, desc=""):
    return (f"<SEU_ADT_REPOSITORY_OBJ_NODE>"
            f"<OBJECT_TYPE>{otype}</OBJECT_TYPE>"
            f"<OBJECT_NAME>{name}</OBJECT_NAME>"
            f"<OBJECT_URI>{uri_}</OBJECT_URI>"
            f"<DESCRIPTION>{desc}</DESCRIPTION>"
            f"</SEU_ADT_REPOSITORY_OBJ_NODE>")


def nodes(*items):
    inner = "".join(items)
    return (f'<?xml version="1.0" encoding="utf-8"?><asx:abap '
            f'xmlns:asx="http://www.sap.com/abapxml"><asx:values><DATA>'
            f'<TREE_CONTENT>{inner}</TREE_CONTENT>'
            f'</DATA></asx:values></asx:abap>').encode()


def sess(handler) -> AdtSession:
    return AdtSession(SYS, transport=httpx.MockTransport(handler))


def csrf(request):
    return request.headers.get("x-csrf-token") == "fetch"


def test_search_objects_parses_references():
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        return httpx.Response(200, content=SEARCH_XML)

    found = search.search_objects(sess(handler), "ZCL_ORDER*", max_results=10)
    assert found[0] == {"name": "ZCL_ORDER", "type": "CLAS/OC",
                        "uri": "/sap/bc/adt/oo/classes/zcl_order",
                        "package": "ZSD", "description": "Order"}
    assert "operation=quickSearch" in seen["url"]
    assert "maxResults=10" in seen["url"]


TRAN_XML = b"""<?xml version="1.0" encoding="utf-8"?>
<adtcore:objectReferences xmlns:adtcore="http://www.sap.com/adt/core">
  <adtcore:objectReference adtcore:name="ZMM01" adtcore:type="TRAN/T"
     adtcore:uri="/sap/bc/adt/vit/wb/object_type/TRAN/object_name/ZMM01"/>
  <adtcore:objectReference adtcore:name="ZMMR01" adtcore:type="PROG/P"
     adtcore:uri="/sap/bc/adt/programs/programs/zmmr01"/>
  <adtcore:objectReference adtcore:name="ZMM01" adtcore:type="FUGR/F"
     adtcore:uri="/sap/bc/adt/functions/groups/zmm01"/>
</adtcore:objectReferences>"""

TSTC_XML = b"""<?xml version="1.0" encoding="utf-8"?>
<dataPreview:tableData xmlns:dataPreview="http://www.sap.com/adt/dataPreview">
 <dataPreview:totalRows>1</dataPreview:totalRows>
 <dataPreview:columns><dataPreview:metadata dataPreview:name="TCODE"/>
  <dataPreview:dataSet><dataPreview:data>ZMM01</dataPreview:data></dataPreview:dataSet>
 </dataPreview:columns>
 <dataPreview:columns><dataPreview:metadata dataPreview:name="PGMNA"/>
  <dataPreview:dataSet><dataPreview:data>ZMMR01</dataPreview:data></dataPreview:dataSet>
 </dataPreview:columns>
</dataPreview:tableData>"""


def test_search_attaches_transaction_program():
    sql = []

    def handler(request):
        if csrf(request):
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        if "freestyle" in request.url.path:
            sql.append(request.content.decode())
            return httpx.Response(200, content=TSTC_XML)
        return httpx.Response(200, content=TRAN_XML)

    found = search.search_objects(sess(handler), "ZMM*")
    assert found[0]["program"] == "ZMMR01"
    assert "program" not in found[1]
    assert "program" not in found[2], "FUGR cùng tên không phải transaction"
    assert sql == ["SELECT tcode, pgmna FROM tstc WHERE tcode IN ( 'ZMM01' )"]


def test_search_survives_without_tstc_access():
    def handler(request):
        if csrf(request):
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        if "freestyle" in request.url.path:
            return httpx.Response(403)
        return httpx.Response(200, content=TRAN_XML)

    found = search.search_objects(sess(handler), "ZMM*")
    assert [f["name"] for f in found] == ["ZMM01", "ZMMR01", "ZMM01"]
    assert "program" not in found[0]


def test_list_package_posts_nodestructure():
    seen = {}

    def handler(request):
        if csrf(request):
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        seen["url"] = str(request.url)
        return httpx.Response(200, content=nodes(
            node("ZCL_A", "CLAS/OC", "/sap/bc/adt/oo/classes/zcl_a", "Lớp A")))

    objs = search.list_package(sess(handler), "zfi_core")
    assert objs == [{"type": "CLAS/OC", "name": "ZCL_A",
                     "uri": "/sap/bc/adt/oo/classes/zcl_a",
                     "description": "", "package": "ZFI_CORE"}]  # SAP shifts them
    assert "parent_type=DEVC%2FK" in seen["url"] or "parent_type=DEVC/K" in seen["url"]
    assert "parent_name=ZFI_CORE" in seen["url"]


def test_list_package_sends_accept_sap_as_xml():
    """Hệ thật trả 406 nếu Accept không phải application/vnd.sap.as+xml —
    mock phải bắt chước, nếu không lỗi header lọt qua toàn bộ unit test."""
    def handler(request):
        if csrf(request):
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        if request.headers.get("accept") != uri.AS_XML:
            return httpx.Response(406, content=b"not acceptable")
        return httpx.Response(200, content=nodes(
            node("ZCL_A", "CLAS/OC", "/sap/bc/adt/oo/classes/zcl_a")))

    objs = search.list_package(sess(handler), "zfi_core")
    assert [o["name"] for o in objs] == ["ZCL_A"]


def test_list_package_recursive_descends_into_subpackages():
    def handler(request):
        if csrf(request):
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        if "parent_name=ZPARENT" in str(request.url):
            return httpx.Response(200, content=nodes(
                node("ZCHILD", "DEVC/K", "/sap/bc/adt/packages/zchild"),
                node("ZCL_A", "CLAS/OC", "/sap/bc/adt/oo/classes/zcl_a")))
        return httpx.Response(200, content=nodes(
            node("ZCL_B", "CLAS/OC", "/sap/bc/adt/oo/classes/zcl_b")))

    objs = search.list_package(sess(handler), "zparent", recursive=True)
    assert {o["name"] for o in objs} == {"ZCHILD", "ZCL_A", "ZCL_B"}


def test_list_package_recursion_stops_on_cycle():
    def handler(request):
        if csrf(request):
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        return httpx.Response(200, content=nodes(
            node("ZSELF", "DEVC/K", "/sap/bc/adt/packages/zself")))

    objs = search.list_package(sess(handler), "zself", recursive=True)
    assert len(objs) == 1


def test_grep_source_finds_matches_with_line_numbers():
    src = "REPORT zt.\nWRITE 'hello'.\nWRITE 'HELLO again'."
    hits = search.grep_source("ZT", src, r"hello", ignore_case=False)
    assert hits == [{"name": "ZT", "line": 2, "text": "WRITE 'hello'."}]


def test_grep_source_ignore_case():
    src = "WRITE 'hello'.\nWRITE 'HELLO'."
    hits = search.grep_source("ZT", src, r"hello", ignore_case=True)
    assert [h["line"] for h in hits] == [1, 2]


def test_grep_source_rejects_bad_regex():
    with pytest.raises(ValueError, match="regex"):
        search.grep_source("ZT", "x", "([unclosed")


def test_grep_objects_reads_each_uri():
    def handler(request):
        name = request.url.path.rsplit("/", 3)[1].upper()
        return httpx.Response(200, text=f"* {name}\nWRITE 'target'.")

    hits = search.grep_objects(
        sess(handler),
        ["/sap/bc/adt/oo/classes/zcl_a/source/main",
         "/sap/bc/adt/oo/classes/zcl_b/source/main"],
        "target")
    assert len(hits["hits"]) == 2
    assert hits["scanned"] == 2 and hits["failed"] == []
    assert all(h["line"] == 2 for h in hits["hits"])


def test_grep_objects_reports_unreadable_objects():
    def handler(request):
        if "zcl_b" in str(request.url):
            return httpx.Response(404)
        return httpx.Response(200, text="WRITE 'target'.")

    hits = search.grep_objects(
        sess(handler),
        ["/sap/bc/adt/oo/classes/zcl_a/source/main",
         "/sap/bc/adt/oo/classes/zcl_b/source/main"],
        "target")
    assert len(hits["hits"]) == 1
    assert hits["scanned"] == 1
    assert [f["uri"] for f in hits["failed"]] == [
        "/sap/bc/adt/oo/classes/zcl_b/source/main"]
    assert "404" in hits["failed"][0]["error"]


def test_grep_objects_rejects_bad_regex_even_without_sources():
    with pytest.raises(ValueError, match="regex"):
        search.grep_objects(sess(lambda r: httpx.Response(404)), [], "([")


def test_grep_package_honours_max_objects():
    def handler(request):
        if csrf(request):
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        if request.method == "POST":
            return httpx.Response(200, content=nodes(
                node("ZCL_A", "CLAS/OC", "/sap/bc/adt/oo/classes/zcl_a"),
                node("ZCL_B", "CLAS/OC", "/sap/bc/adt/oo/classes/zcl_b")))
        return httpx.Response(200, text="WRITE 'target'.")

    hits = search.grep_package(sess(handler), "zfi", "target", max_objects=1)
    assert len(hits["hits"]) == 1
    assert hits["capped"] == ["ZFI"]


def test_grep_package_skips_types_without_source():
    """FUGR không có source riêng (nó là container của function module) —
    NO_SOURCE_PREFIXES cũ thiếu FUGR nên trước fix, grep_package sẽ vẫn gửi
    một GET /source/main thừa cho nó và bị AdtError nuốt âm thầm."""
    get_requests = []

    def handler(request):
        if csrf(request):
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        if request.method == "POST":
            return httpx.Response(200, content=nodes(
                node("ZCL_A", "CLAS/OC", "/sap/bc/adt/oo/classes/zcl_a"),
                node("ZFUGR_A", "FUGR/F", "/sap/bc/adt/functions/groups/zfugr_a"),
                node("ZPKG_A", "DEVC/K", "/sap/bc/adt/packages/zpkg_a")))
        get_requests.append(str(request.url))
        return httpx.Response(200, text="WRITE 'target'.")

    hits = search.grep_package(sess(handler), "zfi", "target")
    assert len(get_requests) == 1
    assert "zcl_a" in get_requests[0]
    assert len(hits["hits"]) == 1


def test_has_source_matches_uri_table():
    """Bảng thật duy nhất là uri.KINDS — _has_source không được phép lệch nó."""
    for code, kind in uri.KINDS.items():
        node_uri = f"/sap/bc/adt/{kind.collection}/zx"
        assert search._has_source(f"{code}/XX", node_uri) == bool(kind.source_path)


def test_only_hook_enhancements_have_source():
    """Hook và BAdI implementation cùng node type ENHO/XH; chỉ URI khác nhau,
    và BAdI trả 500 cho /source/main."""
    assert search._has_source(
        "ENHO/XH", "/sap/bc/adt/enhancements/enhoxhh/zhook") is True
    assert search._has_source(
        "ENHO/XH", "/sap/bc/adt/enhancements/enhoxhb/zbadi") is False


def test_grep_package_cap_counts_only_source_objects():
    """SAP trả node theo nhóm loại: 900 TRAN đứng trước mọi program. Trần cũ
    đếm cả TRAN nên grep một package lớn quét 0 object mà vẫn báo rỗng."""
    trans = [node(f"ZT{i:03}", "TRAN/T", f"/sap/bc/adt/vit/x/ZT{i:03}")
             for i in range(600)]

    def handler(request):
        if csrf(request):
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        if request.method == "POST":
            return httpx.Response(200, content=nodes(
                *trans, node("ZPROG", "PROG/P", "/sap/bc/adt/programs/programs/zprog")))
        return httpx.Response(200, text="WRITE 'target'.")

    hits = search.grep_package(sess(handler), "zfi", "target")
    assert hits["scanned"] == 1 and len(hits["hits"]) == 1
    assert hits["capped"] == []


def test_has_source_treats_unknown_type_as_no_source():
    """Type code không có trong KINDS phải bị coi là KHÔNG có source — an
    toàn hơn là bắn một request chắc chắn hỏng."""
    assert search._has_source("ZZZZ/X") is False


# --- trần khi duyệt package ---

def test_list_package_stops_at_max_objects():
    def handler(request):
        if csrf(request):
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        return httpx.Response(200, content=nodes(
            *[node(f"ZCL_{i}", "CLAS/OC", f"/sap/bc/adt/oo/classes/zcl_{i}")
              for i in range(10)]))

    objs = search.list_package(sess(handler), "zbig", max_objects=4)
    assert len(objs) == 4


def test_max_objects_also_caps_the_number_of_requests():
    """Trần không chỉ để kết quả ngắn: mỗi subpackage là một request tuần tự,
    nên recursive trên một cây lớn là một cơn bão request về phía SAP."""
    calls = []

    def handler(request):
        if csrf(request):
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        calls.append(str(request.url))
        depth = len(calls)
        return httpx.Response(200, content=nodes(
            node(f"ZPKG{depth}", "DEVC/K", f"/sap/bc/adt/packages/zpkg{depth}"),
            node(f"ZCL_{depth}", "CLAS/OC", f"/sap/bc/adt/oo/classes/zcl_{depth}")))

    objs = search.list_package(sess(handler), "zroot", recursive=True,
                               max_objects=6)
    assert len(objs) == 6
    assert len(calls) <= 4, f"vẫn gọi SAP {len(calls)} lần sau khi đã đủ"


def test_recursion_finishes_a_level_before_descending():
    """Đệ quy ngay giữa vòng lặp làm trần cắt mất phần còn lại của chính
    package đang đọc — kết quả khi đó phụ thuộc thứ tự SAP trả về."""
    def handler(request):
        if csrf(request):
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        if "parent_name=ZROOT" in str(request.url):
            return httpx.Response(200, content=nodes(
                node("ZCHILD", "DEVC/K", "/sap/bc/adt/packages/zchild"),
                node("ZCL_A", "CLAS/OC", "/sap/bc/adt/oo/classes/zcl_a")))
        return httpx.Response(200, content=nodes(
            node("ZCL_SAU", "CLAS/OC", "/sap/bc/adt/oo/classes/zcl_sau")))

    objs = search.list_package(sess(handler), "zroot", recursive=True,
                               max_objects=2)
    assert [o["name"] for o in objs] == ["ZCHILD", "ZCL_A"]


def missing(request):
    """Empty nodestructure; the object's own URI answers 404."""
    if csrf(request):
        return httpx.Response(200, headers={"x-csrf-token": "T"})
    if request.method == "POST":
        return httpx.Response(200, content=b"")
    return httpx.Response(404, text="does not exist")


def test_missing_package_and_function_group_say_not_found():
    with pytest.raises(ValueError, match="package ZZ_NOPE not found"):
        search.list_package(sess(missing), "zz_nope")
    with pytest.raises(ValueError, match="function group ZZ_NOPE not found"):
        search.function_group(sess(missing), "zz_nope")


def test_empty_but_existing_package_is_just_empty():
    def handler(request):
        if csrf(request):
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        return httpx.Response(200, content=b"")
    assert search.list_package(sess(handler), "ZEMPTY") == []


def test_grep_package_reports_a_missing_package():
    r = search.grep_package(sess(missing), "zz_nope", "x")
    assert r["scanned"] == 0 and r["hits"] == []
    assert r["failed"][0]["error"] == "package ZZ_NOPE not found"
