# tests/unit/test_debugger_session_ops.py
"""Bốn thao tác trong phiên debug. Điểm sống còn: TẤT CẢ phải stateful.

Đo trên NW 758: thiếu X-sap-adt-sessiontype=stateful thì getStack và
getVariables trả 404, stepOver trả 400. Mock ở đây bắt chước đúng như vậy,
nếu không cả lớp lỗi này lọt qua unit test.
"""
import httpx
import pytest

from sap_mcp.adt import debugger
from sap_mcp.config.registry import System
from sap_mcp.transport.session import AdtSession

SYS = System.from_dict("DEV", {"url": "https://sap:44300", "username": "NHATPD"})

STACK_XML = ('<?xml version="1.0" encoding="utf-8"?>'
             '<asx:abap xmlns:asx="http://www.sap.com/abapxml"><asx:values><DATA>'
             '<STACK><STACK_ENTRY><PROGRAM>ZZ_MCP_DBG</PROGRAM>'
             '<INCLUDE>ZZ_MCP_DBG==CM001</INCLUDE><LINE>7</LINE>'
             '<EVENTTYPE>METHOD</EVENTTYPE><EVENT>MAIN</EVENT>'
             '<URI>/sap/bc/adt/oo/classes/zz_mcp_dbg/source/main#start=13</URI>'
             '</STACK_ENTRY></STACK></DATA></asx:values></asx:abap>').encode("utf-8")

VARS_XML = ('<?xml version="1.0" encoding="utf-8"?>'
            '<asx:abap xmlns:asx="http://www.sap.com/abapxml"><asx:values><DATA>'
            '<STPDA_ADT_VARIABLE><NAME>LV_TOTAL</NAME><VALUE>1 </VALUE>'
            '<META_TYPE>simple</META_TYPE><DECLARED_TYPE>I</DECLARED_TYPE>'
            '</STPDA_ADT_VARIABLE>'
            '<STPDA_ADT_VARIABLE><NAME>LV_I</NAME><VALUE>2 </VALUE>'
            '<META_TYPE>simple</META_TYPE><DECLARED_TYPE>I</DECLARED_TYPE>'
            '</STPDA_ADT_VARIABLE>'
            '</DATA></asx:values></asx:abap>').encode("utf-8")


def picky(payload: bytes):
    """Bắt chước SAP: không stateful thì hỏng, đúng mã lỗi đã đo được."""
    def handler(request):
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        if request.headers.get("x-sap-adt-sessiontype") != "stateful":
            code = 400 if "stepOver" in str(request.url) else 404
            return httpx.Response(code, content=b"mat ngu canh phien debug")
        return httpx.Response(200, content=payload)
    return handler


def sess(payload: bytes) -> AdtSession:
    return AdtSession(SYS, transport=httpx.MockTransport(picky(payload)))


def test_attach_is_stateful():
    assert debugger.attach(sess(b"<ok/>"), "9440C946") is None


def test_get_stack_is_stateful_and_parses_frames():
    frames = debugger.get_stack(sess(STACK_XML))
    assert frames == [{"program": "ZZ_MCP_DBG", "include": "ZZ_MCP_DBG==CM001",
                       "line": 13, "event": "MAIN", "event_type": "METHOD",
                       "uri": "/sap/bc/adt/oo/classes/zz_mcp_dbg/source/main#start=13"}]


def test_get_variables_is_stateful_and_parses_values():
    rows = debugger.get_variables(sess(VARS_XML), ["LV_TOTAL", "LV_I"])
    assert [r["name"] for r in rows] == ["LV_TOTAL", "LV_I"]
    assert [r["value"] for r in rows] == ["1", "2"]
    assert rows[0]["type"] == "I"


def test_get_variables_requires_at_least_one_name():
    with pytest.raises(ValueError, match="variable name"):
        debugger.get_variables(sess(VARS_XML), [])


def test_get_variables_sends_matching_content_type_and_accept():
    seen = {}

    def handler(request):
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        seen["ct"] = request.headers.get("content-type")
        seen["accept"] = request.headers.get("accept")
        return httpx.Response(200, content=VARS_XML)

    debugger.get_variables(AdtSession(SYS, transport=httpx.MockTransport(handler)),
                           ["LV_TOTAL"])
    assert seen["ct"] == seen["accept"] == debugger.VARIABLES_CT


def test_step_is_stateful():
    assert debugger.step(sess(b"<ok/>"), "stepOver") is None


def test_step_rejects_unknown_type():
    with pytest.raises(ValueError, match="stepOver"):
        debugger.step(sess(b"<ok/>"), "nhay_lung_tung")


def test_step_to_line_requires_uri():
    with pytest.raises(ValueError, match="uri"):
        debugger.step(sess(b"<ok/>"), "stepRunToLine")


def test_release_ends_the_stateful_session():
    """Đường thả là KẾT THÚC PHIÊN STATEFUL, không phải stepContinue.

    Đo trên NW 758: stepContinue chỉ chạy tới lần dừng KẾ TIẾP — với breakpoint
    trong vòng lặp phải gọi 5 lần, và chính lời gọi làm chương trình kết thúc
    lại trả 500. terminateDebuggee không bao giờ trả 2xx, khi đang attach còn
    để debuggee sống tiếp. Một request stateless trên đúng session này là đủ.
    """
    seen = []

    def handler(request):
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        seen.append((str(request.url),
                     request.headers.get("x-sap-adt-sessiontype")))
        return httpx.Response(200, content=b"<ok/>")

    assert debugger.release(
        AdtSession(SYS, transport=httpx.MockTransport(handler))) is True
    assert seen, "release phải gửi ít nhất một request"
    url, sessiontype = seen[-1]
    assert sessiontype == "stateless", "phải là stateless mới giết được phiên debug"
    assert "stepContinue" not in url and "terminateDebuggee" not in url


def test_release_never_raises():
    """Chạy trong finally và lúc tắt server — ném lỗi ở đây là giữ luôn một
    work process của SAP."""
    def handler(request):
        raise httpx.ConnectError("mat mang")

    assert debugger.release(
        AdtSession(SYS, transport=httpx.MockTransport(handler))) is False


def test_is_attached_reads_the_truth_from_get_stack():
    """Status code của đường thả không đáng tin — phải hỏi getStack."""
    def alive(request):
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        return httpx.Response(200, content=STACK_XML)

    def dead(request):
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        return httpx.Response(404, content=b"khong co phien debug")

    assert debugger.is_attached(
        AdtSession(SYS, transport=httpx.MockTransport(alive))) is True
    assert debugger.is_attached(
        AdtSession(SYS, transport=httpx.MockTransport(dead))) is False


VARS_REAL = ('<?xml version="1.0" encoding="utf-8"?>'
             '<asx:abap xmlns:asx="http://www.sap.com/abapxml"><asx:values><DATA>'
             '<STPDA_ADT_VARIABLE><NAME>LV_TOTAL</NAME><VALUE>1 </VALUE>'
             '<META_TYPE>simple</META_TYPE>'
             '<DECLARED_TYPE_NAME>I</DECLARED_TYPE_NAME>'
             '<ACTUAL_TYPE_NAME>I</ACTUAL_TYPE_NAME>'
             '</STPDA_ADT_VARIABLE></DATA></asx:values></asx:abap>').encode("utf-8")


def test_get_variables_reads_the_type_name_sap_actually_sends():
    """NW 758 gửi DECLARED_TYPE_NAME, không phải DECLARED_TYPE — đọc nhầm thì
    cột kiểu luôn rỗng mà không ai biết."""
    rows = debugger.get_variables(sess(VARS_REAL), ["LV_TOTAL"])
    assert rows[0]["type"] == "I"
