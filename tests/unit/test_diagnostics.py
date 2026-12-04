# tests/unit/test_diagnostics.py
import httpx
import pytest

from sap_mcp.adt import diagnostics as diag
from sap_mcp.tools import format as fmt
from sap_mcp.config.registry import System
from sap_mcp.transport.session import AdtSession

SYS = System.from_dict("DEV", {"url": "https://sap:44300", "username": "U"})

DUMP_ID = ("/sap/bc/adt/vit/runtime/dumps/20260806112954vhcals4hci_S4H_00"
           "%20%20%20NHATPD%20%20100%20%202")

FEED = ("""<?xml version="1.0" encoding="utf-8"?>
<atom:feed xmlns:atom="http://www.w3.org/2005/Atom">
 <atom:entry>
  <atom:author FullName="NHATPD"/>
  <atom:category term="LOAD_PROGRAM_NOT_FOUND" label="ABAP runtime error"/>
  <atom:category term="ZCL_MCP_RUNNER================CP"
                 label="Terminated ABAP program"/>
  <atom:id>""" + DUMP_ID + """</atom:id>
  <atom:published>2026-08-06T11:29:54Z</atom:published>
  <atom:title>Program "ZZ_KHONG_TON_TAI" not found.</atom:title>
 </atom:entry>
 <atom:entry>
  <atom:author FullName="ANHNN"/>
  <atom:category term="CX_SY_ZERODIVIDE" label="ABAP runtime error"/>
  <atom:category term="ZPG_KHAC" label="Terminated ABAP program"/>
  <atom:id>/sap/bc/adt/vit/runtime/dumps/20260801090000abc</atom:id>
  <atom:published>2026-08-01T09:00:00Z</atom:published>
  <atom:title>Division by zero.</atom:title>
 </atom:entry>
</atom:feed>""").encode("utf-8")

DETAIL = b"""<?xml version="1.0" encoding="utf-8"?>
<dump xmlns="http://www.sap.com/adt/runtime/dump"
      title="Runtime Error: LOAD_PROGRAM_NOT_FOUND"
      error="LOAD_PROGRAM_NOT_FOUND" author="NHATPD"
      terminatedProgram="ZCL_MCP_RUNNER================CP"
      serverInstance="vhcals4hci_S4H_00" datetime="2026-08-06T11:29:54Z">
 <links>
  <link relation="contents" uri="/sap/bc/adt/runtime/dump/X/contents"/>
  <link relation="http://www.sap.com/adt/relations/runtime/dump/summary"
        uri="adt://S4H/sap/bc/adt/runtime/dump/X/summary"/>
  <link relation="http://www.sap.com/adt/relations/runtime/dump/termination"
        uri="/sap/bc/adt/runtime/dump/X/termination"/>
 </links>
 <chapters>
  <chapter name="kap1" title="What happened?"/>
  <chapter name="kap3" title="Error analysis"/>
 </chapters>
</dump>"""

SUMMARY_HTML = (b"<h4>Header Information</h4><table><tr><td><b>Short Text</b>"
                b"</td><td>Program not found.</td></tr><tr><td>Program</td>"
                b"<td>ZCL_MCP_RUNNER</td></tr></table><p>R&amp;D</p>")

DB_ACCESSES = b"""<?xml version="1.0" encoding="utf-8"?>
<trc:dbAccesses totalDbTime="4711"
     xmlns:trc="http://www.sap.com/adt/runtime/traces/abaptraces">
 <trc:dbAccess index="1" tableName="DDFTX" statement="select" type="OpenSQL"
               totalCount="18" bufferedCount="2">
  <trc:accessTime total="120" applicationServer="0" database="120"
                  ratioOfTraceTotal="0.2"/>
 </trc:dbAccess>
 <trc:dbAccess index="2" tableName="T001" statement="select" type="OpenSQL"
               totalCount="3" bufferedCount="0">
  <trc:accessTime total="962" applicationServer="0" database="900"
                  ratioOfTraceTotal="1.3"/>
 </trc:dbAccess>
</trc:dbAccesses>"""

SQL_STATE = b"""<?xml version="1.0" encoding="utf-8"?>
<ts:traceStateInstanceTable
   xmlns:ts="http://www.sap.com/adt/tools/performance/tracestate">
 <ts:traceStateInstance>
  <ts:instance>vhcals4hci_S4H_00</ts:instance><ts:host>vhcals4hci</ts:host>
  <ts:modificationUser>NHATPD</ts:modificationUser>
  <ts:modificationDateTime>2026-05-27T03:06:59Z</ts:modificationDateTime>
  <ts:traceTypes><ts:sqlOn>true</ts:sqlOn><ts:bufOn>false</ts:bufOn>
   <ts:enqOn>false</ts:enqOn><ts:rfcOn>false</ts:rfcOn>
   <ts:httpOn>false</ts:httpOn><ts:apcOn>false</ts:apcOn>
   <ts:amcOn>false</ts:amcOn><ts:authOn>false</ts:authOn></ts:traceTypes>
  <ts:traceFilter><ts:traceUser>NHATPD</ts:traceUser><ts:program/>
  </ts:traceFilter>
 </ts:traceStateInstance>
</ts:traceStateInstanceTable>"""

SQL_DIR = (b'<?xml version="1.0" encoding="utf-8"?>'
           b'<td:traceDirectory xmlns:td="http://www.sap.com/adt/tools/'
           b'performance/tracedirectory">'
           b'<td:uri>https://sap:44300/ui#SQL_TRACE</td:uri></td:traceDirectory>')


def session(routes: dict, strict_feed: bool = True) -> AdtSession:
    """Mock KHÓ TÍNH: trả 406 nếu Accept không đúng thứ SAP đòi.

    Mock dễ dãi là cách unit test bỏ lọt đúng lớp lỗi đã cắn dự án này nhiều
    lần — 350 test xanh trong khi hệ thật trả 406.
    """
    def handler(request):
        # raw_path, KHÔNG phải url.path: httpx tự giải percent-encoding, nên
        # so bằng url.path là so với một đường dẫn khác hẳn đường dẫn đã gửi
        # đi — id dump chứa %20 sẽ không bao giờ khớp.
        path = request.url.raw_path.decode().split("?")[0]
        if (strict_feed and request.method == "GET"
                and path in (diag.DUMPS, diag.TRACES, diag.TRACE_REQUESTS)):
            if request.headers.get("accept") != diag.FEED:
                return httpx.Response(406, content=b"<message>not acceptable</message>")
        for prefix, payload in routes.items():
            if path.endswith(prefix):
                if callable(payload):
                    return payload(request)
                return httpx.Response(200, content=payload)
        return httpx.Response(404, content=b"<message>khong co</message>")
    return AdtSession(SYS, transport=httpx.MockTransport(handler))


# --- dump ---

def test_feed_needs_saps_exact_accept_header():
    """SAP chỉ nhận 'application/atom+xml;type=feed'. vibing-steampunk gửi
    'application/atom+xml' và nhận 406 — đã đo trên NW 758."""
    assert diag.FEED == "application/atom+xml;type=feed"
    s = session({"/runtime/dumps": FEED})
    assert diag.list_dumps(s)["rows"], "Accept đúng mà vẫn hỏng"


def test_entry_splits_the_two_categories_correctly():
    """SAP gắn HAI <category> cùng chỗ: loại lỗi và chương trình chết. Phân
    biệt bằng thuộc tính label, lấy nhầm thứ tự là đảo hai cột."""
    r = diag.list_dumps(session({"/runtime/dumps": FEED}))["rows"][0]
    assert r["error"] == "LOAD_PROGRAM_NOT_FOUND"
    assert r["program"] == "ZCL_MCP_RUNNER================CP"
    assert r["user"] == "NHATPD"
    assert r["time"] == "2026-08-06T11:29:54Z"


def test_filtering_happens_client_side():
    """SAP BỎ QUA $filter — đã đo: lọc user không tồn tại vẫn trả đủ 31 bản.
    vsp dựng câu FQL rồi tin kết quả, tức trả dump của người khác dưới đúng bộ
    lọc bạn hỏi. Phải tự lọc, và không được gửi $filter cho SAP nữa."""
    seen = {}

    def route(request):
        seen["query"] = request.url.query.decode()
        return httpx.Response(200, content=FEED)

    s = session({"/runtime/dumps": route})
    out = diag.list_dumps(s, user="NHATPD")
    assert "filter" not in seen["query"].lower(), (
        f"đừng gửi $filter, SAP bỏ qua nó: {seen['query']}")
    assert [r["user"] for r in out["rows"]] == ["NHATPD"]
    assert out["matched"] == 1 and out["scanned"] == 2


def test_feed_gets_an_explicit_upper_time_bound():
    """Không có `to`, SAP lấy 'now' bằng GET TIME STAMP (UTC thật) nhưng
    SNAP_ADT lưu giờ local. Đo trên DEV (UTC+7): 28 dump trong ngày đều nằm
    'ở tương lai' nên feed rỗng; thêm to=99991231235959 thì ra đủ 28."""
    seen = {}

    def route(request):
        seen["params"] = dict(request.url.params)
        return httpx.Response(200, content=FEED)

    diag.list_dumps(session({"/runtime/dumps": route}))
    assert seen["params"].get("to") == "99991231235959"


def test_filter_by_error_and_program_and_since():
    s = session({"/runtime/dumps": FEED})
    assert len(diag.list_dumps(s, error="zerodivide")["rows"]) == 1
    assert len(diag.list_dumps(s, program="ZPG_KHAC")["rows"]) == 1
    assert len(diag.list_dumps(s, since="2026-08-05")["rows"]) == 1
    assert len(diag.list_dumps(s, since="2026-01-01")["rows"]) == 2


def test_dump_id_is_not_double_encoded():
    """Id thật chứa khoảng trắng, trong feed đã là %20. Mã hoá lại lần nữa
    thành %2520 và SAP trả 404."""
    assert "%2520" not in diag._quote_id(DUMP_ID)
    assert diag._quote_id(DUMP_ID).startswith("20260806112954")
    # id chưa mã hoá thì PHẢI mã hoá
    assert diag._quote_id("2026 NHATPD") == "2026%20NHATPD"


def test_adt_scheme_uri_becomes_a_plain_path():
    """SAP trả lẫn 'adt://SID/sap/bc/...'; đưa thẳng vào httpx là nổ
    'unsupported protocol'."""
    assert diag._localpath("adt://S4H/sap/bc/adt/x") == "/sap/bc/adt/x"
    assert diag._localpath("/sap/bc/adt/x") == "/sap/bc/adt/x"
    assert diag._localpath("https://sap/x") == ""


def test_get_dump_summary_follows_the_link_and_strips_html():
    s = session({"/runtime/dump/" + diag._quote_id(DUMP_ID): DETAIL,
                 "/summary": SUMMARY_HTML})
    d = diag.get_dump(s, DUMP_ID)
    assert d["error"] == "LOAD_PROGRAM_NOT_FOUND"
    assert d["program"] == "ZCL_MCP_RUNNER================CP"
    assert "<" not in d["text"]
    assert "R&D" in d["text"], "phải giải escape thực thể HTML"
    assert "Short Text" in d["text"]


def test_html_rows_do_not_collapse_into_one_line():
    """Bỏ thẻ mà không giữ ranh giới dòng thì cả bảng dính thành một dòng dài,
    agent không đọc ra được cặp nhãn/giá trị nào."""
    text = diag.html_to_text(SUMMARY_HTML.decode())
    assert len(text.splitlines()) >= 3


def test_meta_section_skips_the_body_fetch():
    s = session({"/runtime/dump/" + diag._quote_id(DUMP_ID): DETAIL})
    d = diag.get_dump(s, DUMP_ID, section="meta")
    assert d["chapters"] == ["What happened?", "Error analysis"]
    assert d["text"] == ""


def test_bad_section_is_refused():
    s = session({"/runtime/dump/" + diag._quote_id(DUMP_ID): DETAIL})
    with pytest.raises(ValueError, match="section"):
        diag.get_dump(s, DUMP_ID, section="linh tinh")


def test_long_text_is_capped():
    """Dump đầy đủ là 180KB. Đưa nguyên si là đốt sạch context của agent."""
    big = b"x" * (diag.TEXT_CAP + 5000)
    s = session({"/runtime/dump/" + diag._quote_id(DUMP_ID): DETAIL,
                 "/contents": big})
    d = diag.get_dump(s, DUMP_ID, section="full")
    assert d["truncated"] is True
    assert len(d["text"]) <= diag.TEXT_CAP + 10


# --- trace ---

def test_db_accesses_sorted_slowest_first():
    s = session({"/dbAccesses": DB_ACCESSES})
    out = diag.db_accesses(s, "5748BB8A920711F1AE6A9440C9467348")
    assert out["total_time"] == 4711
    assert [r["table"] for r in out["rows"]] == ["T001", "DDFTX"]
    assert out["rows"][0]["count"] == 3 and out["rows"][0]["db_us"] == 900
    assert out["rows"][1]["buffered"] == 2


def test_trace_id_accepts_both_bare_id_and_full_uri():
    s = session({"/dbAccesses": DB_ACCESSES})
    bare = diag.db_accesses(s, "5748BB8A920711F1AE6A9440C9467348")
    full = diag.db_accesses(s, "/sap/bc/adt/runtime/traces/abaptraces/5748BB8A")
    assert bare["rows"] and full["rows"]


def test_bad_trace_id_is_refused_before_any_request():
    s = session({})
    with pytest.raises(ValueError, match="id trace"):
        diag.db_accesses(s, "khong hop le!")


def test_start_trace_checks_that_a_request_was_really_created():
    """Endpoint này trả 200 kể cả khi không tạo gì. Tin status là báo thành
    công cho một yêu cầu không tồn tại, rồi agent chờ mãi một bản đo không đến."""
    empty = (b'<?xml version="1.0"?><atom:feed '
             b'xmlns:atom="http://www.w3.org/2005/Atom"/>')
    s = session({"/abaptraces/requests": empty})
    assert diag.start_trace(s, "ZPG_X")["created"] == []


def test_start_trace_refuses_an_unscoped_request():
    """Yêu cầu trace không giới hạn tóm ngay chính lời gọi tạo ra nó: bản đo
    thu được là của bộ máy ADT, không phải của code — mà vẫn ra một bảng số
    liệu trông như thật. Đã đo trên NW 758."""
    with pytest.raises(ValueError, match="object_name"):
        diag.start_trace(session({}), "")


def test_start_trace_sends_the_scope_to_sap():
    seen = {}

    def route(request):
        if request.method == "POST":
            seen["query"] = request.url.query.decode()
            return httpx.Response(200)
        return httpx.Response(200, content=b'<?xml version="1.0"?><atom:feed '
                              b'xmlns:atom="http://www.w3.org/2005/Atom"/>')

    diag.start_trace(session({"/abaptraces/requests": route}),
                     "zpg_demo_ai", object_type="report", process_type="http")
    assert "objectName=ZPG_DEMO_AI" in seen["query"]
    assert "objectType=report" in seen["query"]
    assert "processType=http" in seen["query"]


def test_bad_object_type_is_refused():
    with pytest.raises(ValueError, match="object_type"):
        diag.start_trace(session({}), "ZPG_X", object_type="linh tinh")


def test_start_trace_reports_the_new_request():
    state = {"n": 0}
    made = (b'<?xml version="1.0"?><atom:feed '
            b'xmlns:atom="http://www.w3.org/2005/Atom"><atom:entry>'
            b'<atom:id>/sap/bc/adt/runtime/traces/abaptraces/requests/R1</atom:id>'
            b'<atom:published>2026-08-07T09:26:05Z</atom:published>'
            b'</atom:entry></atom:feed>')
    empty = (b'<?xml version="1.0"?><atom:feed '
             b'xmlns:atom="http://www.w3.org/2005/Atom"/>')

    def route(request):
        if request.method == "POST":
            state["n"] = 1
            return httpx.Response(200)
        return httpx.Response(200, content=made if state["n"] else empty)

    s = session({"/abaptraces/requests": route})
    out = diag.start_trace(s, "ZPG_X")
    assert [r["id"].rsplit("/", 1)[-1] for r in out["created"]] == ["R1"]


# --- ST05 ---

def test_sql_trace_state_reads_flags_and_filter():
    s = session({"/st05/trace/state": SQL_STATE, "/st05/trace/directory": SQL_DIR})
    out = diag.sql_trace_state(s)
    assert out["types"]["sqlOn"] is True
    assert out["types"]["rfcOn"] is False
    assert out["filter"] == {"traceUser": "NHATPD"}
    assert out["instance"] == "vhcals4hci_S4H_00"
    assert out["changed_by"] == "NHATPD"


def test_sql_trace_state_surfaces_the_fiori_link():
    """NW 758 không phục vụ bản ghi trace qua REST, nó trả một URL Fiori. Nuốt
    link đó là để agent tưởng hệ không có gì để xem."""
    s = session({"/st05/trace/state": SQL_STATE, "/st05/trace/directory": SQL_DIR})
    assert diag.sql_trace_state(s)["ui"].endswith("#SQL_TRACE")


def test_sql_trace_state_survives_a_missing_directory():
    s = session({"/st05/trace/state": SQL_STATE})
    assert diag.sql_trace_state(s)["types"]["sqlOn"] is True


SQL_STATE_TWO_SERVERS = b"""<?xml version="1.0" encoding="utf-8"?>
<ts:traceStateInstanceTable xmlns:ts="http://www.sap.com/adt/tools/performance/tracestate">
 <ts:traceStateInstance><ts:instance>sapdev_DEV_00</ts:instance><ts:host>sapdev</ts:host>
  <ts:isLocal>true</ts:isLocal><ts:modificationUser>DEVUSER</ts:modificationUser>
  <ts:traceTypes><ts:sqlOn>false</ts:sqlOn><ts:rfcOn>false</ts:rfcOn></ts:traceTypes>
 </ts:traceStateInstance>
 <ts:traceStateInstance><ts:instance>sapdev2_DEV_01</ts:instance><ts:host>sapdev2</ts:host>
  <ts:isLocal>false</ts:isLocal>
  <ts:modificationUser>&#0;&#0;&#0;&#0;&#0;&#0;&#0;&#0;&#0;&#0;&#0;&#0;</ts:modificationUser>
  <ts:modificationDateTime>1969-12-31T17:00:00Z</ts:modificationDateTime>
  <ts:traceTypes><ts:sqlOn>true</ts:sqlOn><ts:rfcOn>false</ts:rfcOn></ts:traceTypes>
 </ts:traceStateInstance>
</ts:traceStateInstanceTable>"""


def test_sql_trace_state_survives_nul_characters_and_reads_every_server():
    """SAP writes an initial user name as &#0; (illegal in XML 1.0, measured on
    758): parsing must not give up, and a trace on another server counts."""
    s = session({"/st05/trace/state": SQL_STATE_TWO_SERVERS})
    out = diag.sql_trace_state(s)
    assert out["instance"] == "sapdev_DEV_00" and out["types"]["sqlOn"] is False
    assert out["others_on"] == ["sapdev2_DEV_01: sqlOn"]
    text = fmt.sql_trace_state(out)
    assert "also on, other application server sapdev2_DEV_01" in text
    assert "slows down" in text


@pytest.mark.parametrize("given", ["2026-10-28", "20261028", "28.10.2026", "28/10/2026"])
def test_dates_are_read_in_every_accepted_format(given):
    assert diag.parse_date(given) == "20261028"


@pytest.mark.parametrize("given", ["2026-13-45", "31/02/2026", "10/28/2026", "hom qua"])
def test_invalid_date_is_refused_not_ignored(given):
    with pytest.raises(ValueError, match="YYYY-MM-DD"):
        diag.parse_date(given, "since")


def test_source_section_shows_lines_around_the_crash_only():
    detail = DETAIL.replace(b"/sap/bc/adt/runtime/dump/X/termination",
                            b"adt://S4H/sap/bc/adt/oo/classes/zcl_x/source/main#start=30")
    src = "\n".join(f"line {n}" for n in range(1, 101)).encode()
    s = session({"/runtime/dump/" + diag._quote_id(DUMP_ID): detail,
                 "/zcl_x/source/main": src})
    text = diag.get_dump(s, DUMP_ID, section="source")["text"]
    assert "ZCL_X, crash at line 30 (lines 10-50 of 100" in text
    assert ">>>>>| line 30" in text
    assert "line 9\n" not in text and "line 51" not in text


def test_source_section_without_line_uses_the_dump_extract():
    contents = (b"|Source Code Extract   |\n------\n|Line |Code|\n"
                b"|>>>>>|    ELSE.     |\n------\n\n|Contents of system fields|\n")
    s = session({"/runtime/dump/" + diag._quote_id(DUMP_ID): DETAIL,
                 "/contents": contents})
    text = diag.get_dump(s, DUMP_ID, section="source")["text"]
    assert ">>>>>|    ELSE." in text and "system fields" not in text


def test_malformed_trace_request_id_is_reported_plainly():
    s = session({"/requests/ZZZ": lambda r: httpx.Response(
        400, content=b"<message>Data is invalid and could not be converted</message>")})
    with pytest.raises(ValueError, match="invalid trace request id"):
        diag.delete_trace_request(s, "ZZZ")
