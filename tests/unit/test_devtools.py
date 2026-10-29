# tests/unit/test_devtools.py
import base64

import httpx

from sap_mcp.adt import devtools
from sap_mcp.config.registry import System
from sap_mcp.transport.session import AdtSession

SYS = System.from_dict("DEV", {"url": "https://sap:44300", "username": "U"})

CHECK_XML = b"""<?xml version="1.0" encoding="utf-8"?>
<chkrun:checkRunReports xmlns:chkrun="http://www.sap.com/adt/checkrun">
  <chkrun:checkReport>
    <chkrun:checkMessageList>
      <chkrun:checkMessage chkrun:uri="/sap/bc/adt/programs/programs/ZT/source/main#start=12,4"
                           chkrun:type="E" chkrun:shortText="Field FOO is unknown"/>
      <chkrun:checkMessage chkrun:uri="/sap/bc/adt/programs/programs/ZT/source/main#start=30"
                           chkrun:type="W" chkrun:shortText="Obsolete statement"/>
    </chkrun:checkMessageList>
  </chkrun:checkReport>
</chkrun:checkRunReports>"""

ACT_FAIL = b"""<?xml version="1.0" encoding="utf-8"?>
<chkl:messages xmlns:chkl="http://www.sap.com/abapxml/checklist">
  <msg objDescr="ZCL_A" type="E" line="7"
       shortText="Method GET_DATA is not implemented"/>
  <msg objDescr="ZCL_A" type="W" shortText="Unused variable LV_X"/>
</chkl:messages>"""

INACTIVE = b"""<?xml version="1.0" encoding="utf-8"?>
<ioc:inactiveObjects xmlns:ioc="http://www.sap.com/adt/ioc"
                     xmlns:adtcore="http://www.sap.com/adt/core">
  <ioc:entry>
    <ioc:object>
      <ioc:ref adtcore:name="ZCL_A" adtcore:type="CLAS/OC"
               adtcore:uri="/sap/bc/adt/oo/classes/ZCL_A"/>
    </ioc:object>
  </ioc:entry>
</ioc:inactiveObjects>"""


def sess(handler) -> AdtSession:
    return AdtSession(SYS, transport=httpx.MockTransport(handler))


def csrf(request):
    return request.headers.get("x-csrf-token") == "fetch"


def test_parse_check_messages_extracts_line_and_severity():
    msgs = devtools.parse_check_messages(CHECK_XML)
    assert msgs[0] == {"type": "E", "line": "12",
                       "text": "Field FOO is unknown"}
    assert msgs[1]["type"] == "W" and msgs[1]["line"] == "30"


def test_parse_check_messages_tolerates_garbage():
    assert devtools.parse_check_messages(b"<html>") == []


def test_syntax_check_embeds_source_as_base64_artifact():
    seen = {}

    def handler(request):
        if csrf(request):
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        seen["url"] = str(request.url)
        seen["body"] = request.content.decode()
        return httpx.Response(200, content=CHECK_XML)

    msgs = devtools.syntax_check(sess(handler), "PROG", "zt",
                                 source="REPORT zt.")
    assert len(msgs) == 2
    assert "reporters=abapCheckRun" in seen["url"]
    encoded = base64.b64encode(b"REPORT zt.").decode()
    assert encoded in seen["body"]
    assert 'chkrun:version="active"' in seen["body"]


def test_syntax_check_fetches_source_when_not_supplied():
    calls = []

    def handler(request):
        if csrf(request):
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        calls.append(request.method)
        if request.method == "GET":
            return httpx.Response(200, text="REPORT zt.")
        assert base64.b64encode(b"REPORT zt.").decode() in request.content.decode()
        return httpx.Response(200, content=CHECK_XML)

    devtools.syntax_check(sess(handler), "PROG", "zt")
    assert "GET" in calls


def test_errors_and_warnings_helpers():
    msgs = devtools.parse_check_messages(CHECK_XML)
    assert len(devtools.errors(msgs)) == 1
    assert len(devtools.warnings(msgs)) == 1


def test_activate_posts_object_references():
    seen = {}

    def handler(request):
        if csrf(request):
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        seen["url"] = str(request.url)
        seen["body"] = request.content.decode()
        return httpx.Response(200)

    assert devtools.activate(sess(handler), [("CLAS", "zcl_a", None)]) == []
    assert "method=activate" in seen["url"]
    assert "preauditRequested=true" in seen["url"]
    assert 'adtcore:uri="/sap/bc/adt/oo/classes/ZCL_A"' in seen["body"]
    assert 'adtcore:name="ZCL_A"' in seen["body"]


def test_activate_batches_all_refs_in_one_call():
    seen = {}

    def handler(request):
        if csrf(request):
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        seen["body"] = request.content.decode()
        return httpx.Response(200)

    devtools.activate(sess(handler),
                      [("CLAS", "zcl_a", None), ("DDLS", "z_view", None)])
    # "objectReference" là chuỗi con của "objectReferences" (thẻ bao), nên phải
    # đếm đúng phần tử con: dấu cách sau tên thẻ loại thẻ bao ra ngoài.
    assert seen["body"].count("<adtcore:objectReference ") == 2
    assert 'adtcore:name="ZCL_A"' in seen["body"]
    assert 'adtcore:name="Z_VIEW"' in seen["body"]


def test_activate_returns_only_error_messages():
    def handler(request):
        if csrf(request):
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        return httpx.Response(200, content=ACT_FAIL)

    errs = devtools.activate(sess(handler), [("CLAS", "zcl_a", None)])
    assert len(errs) == 1
    assert errs[0]["text"] == "Method GET_DATA is not implemented"
    assert errs[0]["line"] == "7"


def test_activate_with_no_refs_is_a_noop():
    def handler(request):
        raise AssertionError("không được gọi HTTP")

    assert devtools.activate(sess(handler), []) == []


def test_inactive_objects_parsed():
    def handler(request):
        return httpx.Response(200, content=INACTIVE)

    objs = devtools.inactive_objects(sess(handler))
    assert objs == [{"name": "ZCL_A", "type": "CLAS/OC",
                     "uri": "/sap/bc/adt/oo/classes/ZCL_A"}]


def test_parse_activation_reads_ddic_txt_children():
    """DDIC activation (measured on DEV 758) has no shortText attribute."""
    data = (b'<chkl:messages xmlns:chkl="http://www.sap.com/abapxml/checklist">'
            b'<msg objDescr="DTEL ZX" type="E" line="1"><shortText>'
            b'<txt>No active domain ZNONE available</txt></shortText></msg>'
            b'<msg type="W"><shortText><txt>ignored</txt></shortText></msg>'
            b'</chkl:messages>')
    msgs = devtools.parse_activation(data)
    assert [m["text"] for m in msgs] == ["No active domain ZNONE available"]
