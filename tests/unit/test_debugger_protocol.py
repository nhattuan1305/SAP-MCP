# tests/unit/test_debugger_protocol.py
import xml.etree.ElementTree as ET

import httpx
import pytest

from sap_mcp.adt import debugger
from sap_mcp.config.registry import System
from sap_mcp.transport.session import AdtSession


def test_terminal_id_is_stable_for_the_same_user():
    """Tất định: khởi động lại server không được bỏ rơi breakpoint mang
    terminalId cũ."""
    assert debugger.terminal_id("nhatpd") == debugger.terminal_id("NHATPD")
    assert debugger.terminal_id("A") != debugger.terminal_id("B")
    assert debugger.terminal_id("nhatpd").startswith("sapmcp-")


def test_breakpoint_body_is_wellformed_and_carries_identity():
    body = debugger.build_breakpoints_body(
        [{"kind": "line", "uri": "/sap/bc/adt/oo/classes/zcl_a/source/main", "line": 13}],
        user="NHATPD", terminal="sapmcp-abc", ide="sap-mcp")
    root = ET.fromstring(body)
    assert root.attrib["requestUser"] == "NHATPD"
    assert root.attrib["scope"] == "external"
    assert root.attrib["debuggingMode"] == "user"
    assert root.attrib["terminalId"] == "sapmcp-abc"
    assert root.attrib["ideId"] == "sap-mcp"


def test_line_breakpoint_encodes_line_in_the_uri_fragment():
    """SAP nhận số dòng qua '#start=' trong URI, không phải thuộc tính riêng."""
    body = debugger.build_breakpoints_body(
        [{"kind": "line", "uri": "/sap/bc/adt/oo/classes/zcl_a/source/main", "line": 13}],
        user="U", terminal="T", ide="I")
    root = ET.fromstring(body)
    bp = list(root)[0]
    uri = bp.attrib["{http://www.sap.com/adt/core}uri"]
    assert uri.endswith("#start=13")


def test_exception_and_statement_breakpoints():
    body = debugger.build_breakpoints_body(
        [{"kind": "exception", "exception": "CX_SY_ZERODIVIDE"},
         {"kind": "statement", "statement": "WRITE"}],
        user="U", terminal="T", ide="I")
    root = ET.fromstring(body)
    kinds = [b.attrib["kind"] for b in root]
    assert kinds == ["exception", "statement"]
    assert root[0].attrib["exceptionClass"] == "CX_SY_ZERODIVIDE"
    assert root[1].attrib["statement"] == "WRITE"


def test_unknown_breakpoint_kind_is_rejected():
    import pytest
    with pytest.raises(ValueError, match="kind"):
        debugger.build_breakpoints_body([{"kind": "vo_nghia"}],
                                        user="U", terminal="T", ide="I")


def test_line_breakpoint_requires_a_uri():
    import pytest
    with pytest.raises(ValueError, match="uri"):
        debugger.build_breakpoints_body([{"kind": "line", "line": 3}],
                                        user="U", terminal="T", ide="I")


SYS = System.from_dict("DEV", {"url": "https://sap:44300", "username": "NHATPD"})

BP_OK = ('<?xml version="1.0" encoding="utf-8"?>'
         '<dbg:breakpoints xmlns:dbg="http://www.sap.com/adt/debugger" '
         'xmlns:adtcore="http://www.sap.com/adt/core">'
         '<breakpoint kind="line" id="KIND=0.LINE_NR=7" '
         'adtcore:uri="/sap/bc/adt/oo/classes/zcl_a/source/main#start=13"/>'
         '</dbg:breakpoints>').encode("utf-8")

BP_ERR = ('<?xml version="1.0" encoding="utf-8"?>'
          '<dbg:breakpoints xmlns:dbg="http://www.sap.com/adt/debugger">'
          '<breakpoint kind="line" '
          'errorMessage="Cannot create a breakpoint at this position"/>'
          '</dbg:breakpoints>').encode("utf-8")


def sess(handler) -> AdtSession:
    return AdtSession(SYS, transport=httpx.MockTransport(handler))


def csrf(request):
    return request.headers.get("x-csrf-token") == "fetch"


def test_set_breakpoints_returns_ids():
    def handler(request):
        if csrf(request):
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        return httpx.Response(200, content=BP_OK)

    out = debugger.set_breakpoints(
        sess(handler),
        [{"kind": "line", "uri": "/sap/bc/adt/oo/classes/zcl_a/source/main", "line": 13}])
    assert out == [{"id": "KIND=0.LINE_NR=7",
                    "uri": "/sap/bc/adt/oo/classes/zcl_a/source/main#start=13",
                    "kind": "line", "client": "", "error": ""}]


def test_set_breakpoints_surfaces_error_hidden_in_a_200():
    """SAP trả 200 kèm errorMessage khi vị trí không đặt được breakpoint.
    Tin vào status code ở đây là báo thành công cho một việc đã hỏng."""
    def handler(request):
        if csrf(request):
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        return httpx.Response(200, content=BP_ERR)

    with pytest.raises(Exception) as e:
        debugger.set_breakpoints(
            sess(handler),
            [{"kind": "line", "uri": "/sap/bc/adt/oo/classes/zcl_a/source/main", "line": 3}])
    assert "Cannot create a breakpoint" in str(e.value)


def test_delete_breakpoint_url_encodes_the_id():
    """ID breakpoint chứa '=' và '.', chưa mã hoá thì URL vỡ."""
    seen = {}

    def handler(request):
        if csrf(request):
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        # httpx.URL.path GIẢI MÃ ngược %3D -> "=" (canonicalize), nên nó
        # không phân biệt được đã mã hoá hay chưa. raw_path là byte thật
        # gửi lên dây, đúng thứ cần kiểm ở đây.
        seen["path"] = request.url.raw_path.decode()
        return httpx.Response(200)

    debugger.delete_breakpoint(sess(handler), "KIND=0.MAIN_PROGRAM=ZCL_A==CP")
    assert "KIND%3D0" in seen["path"]
    assert seen["path"].startswith("/sap/bc/adt/debugger/breakpoints/")


DEBUGGEE = ('<?xml version="1.0" encoding="utf-8"?>'
            '<asx:abap xmlns:asx="http://www.sap.com/abapxml" version="1.0">'
            '<asx:values><DATA><STPDA_DEBUGGEE>'
            '<CLIENT>100</CLIENT>'
            '<DEBUGGEE_ID>9440C946</DEBUGGEE_ID>'
            '<DEBUGGEE_USER>NHATPD</DEBUGGEE_USER>'
            '<PRG_CURR>ZZ_MCP_DBG==CP</PRG_CURR>'
            '<INCL_CURR>ZZ_MCP_DBG==CM001</INCL_CURR>'
            '<LINE_CURR>7</LINE_CURR>'
            '<IS_ATTACH_IMPOSSIBLE>false</IS_ATTACH_IMPOSSIBLE>'
            '<URI>/sap/bc/adt/oo/classes/zz_mcp_dbg/source/main#start=13</URI>'
            '<TYPE>CLAS/OC</TYPE><NAME>ZZ_MCP_DBG</NAME>'
            '</STPDA_DEBUGGEE></DATA></asx:values></asx:abap>').encode("utf-8")


def test_listen_returns_none_on_timeout():
    """Body rỗng = hết giờ, không bắt được ai. Không phải lỗi."""
    def handler(request):
        if csrf(request):
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        return httpx.Response(200, content=b"")

    assert debugger.listen(sess(handler), seconds=5) is None


def test_listen_parses_the_caught_debuggee():
    def handler(request):
        if csrf(request):
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        return httpx.Response(200, content=DEBUGGEE)

    d = debugger.listen(sess(handler), seconds=5)
    assert d["id"] == "9440C946"
    assert d["name"] == "ZZ_MCP_DBG"
    assert d["type"] == "CLAS/OC"
    assert d["uri"] == "/sap/bc/adt/oo/classes/zz_mcp_dbg/source/main#start=13"
    assert d["line"] == 13
    assert d["attachable"] is True


def test_listen_reads_the_line_from_uri_not_line_curr():
    """SAP báo LINE_CURR theo toạ độ include (7), còn dòng nguồn thật là 13.
    Lấy nhầm trường là chỉ sai chỗ cho người đọc."""
    def handler(request):
        if csrf(request):
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        return httpx.Response(200, content=DEBUGGEE)

    d = debugger.listen(sess(handler), seconds=5)
    assert d["line"] == 13 and d["line"] != 7


def test_listen_sends_stateful_and_the_sap_as_xml_accept():
    seen = {}

    def handler(request):
        if csrf(request):
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        seen["accept"] = request.headers.get("accept")
        seen["sessiontype"] = request.headers.get("x-sap-adt-sessiontype")
        seen["url"] = str(request.url)
        return httpx.Response(200, content=b"")

    debugger.listen(sess(handler), seconds=42)
    assert seen["accept"] == "application/vnd.sap.as+xml"
    assert seen["sessiontype"] == "stateful"
    assert "timeout=42" in seen["url"]
    assert "requestUser=NHATPD" in seen["url"]
