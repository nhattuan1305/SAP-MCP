# tests/unit/test_execute.py
"""classrun trả HTTP 200 KỂ CẢ KHI THẤT BẠI — lỗi nằm trong body.

Đây là ngoại lệ duy nhất của mô hình lỗi trong dự án. Mock phải trả 200 kèm
text lỗi, nếu không test sẽ chứng nhận cho một hiện thực tin vào status code.
"""
import httpx
import pytest

from sap_mcp.adt import execute
from sap_mcp.config.registry import System
from sap_mcp.transport.session import AdtSession

SYS = System.from_dict("DEV", {"url": "https://sap:44300", "username": "U"})


def sess(handler) -> AdtSession:
    return AdtSession(SYS, transport=httpx.MockTransport(handler))


def csrf(request):
    return request.headers.get("x-csrf-token") == "fetch"


def reply(text: bytes):
    def handler(request):
        if csrf(request):
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        return httpx.Response(200, content=text)
    return handler


def test_run_class_returns_console_output():
    assert execute.run_class(sess(reply(b"15\n")), "zz_mcp_dbg") == "15"


def test_run_class_raises_on_error_hidden_in_a_200():
    err = b"Error: Class does not implement if_oo_adt_classrun~main method!"
    with pytest.raises(Exception) as e:
        execute.run_class(sess(reply(err)), "cl_abap_typedescr")
    assert "if_oo_adt_classrun" in str(e.value)


def test_run_class_raises_when_object_missing():
    with pytest.raises(Exception) as e:
        execute.run_class(sess(reply(b"Object ZZ_NOPE of type CLAS does not exist.")),
                          "zz_nope")
    assert "does not exist" in str(e.value)


def test_run_class_validates_the_name():
    with pytest.raises(ValueError):
        execute.run_class(sess(reply(b"")), "khong hop le!")


def test_run_class_posts_to_classrun_lowercased():
    seen = {}

    def handler(request):
        if csrf(request):
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        seen["path"] = request.url.path
        seen["method"] = request.method
        return httpx.Response(200, content=b"ok")

    execute.run_class(sess(handler), "ZZ_MCP_DBG")
    assert seen["path"] == "/sap/bc/adt/oo/classrun/zz_mcp_dbg"
    assert seen["method"] == "POST"


UNIT_XML = ('<?xml version="1.0" encoding="utf-8"?>'
            '<aunit:runResult xmlns:aunit="http://www.sap.com/adt/aunit">'
            '<program adtcore:name="ZCL_A" xmlns:adtcore="http://www.sap.com/adt/core">'
            '<testClasses><testClass adtcore:name="LTCL_A" '
            'xmlns:adtcore="http://www.sap.com/adt/core">'
            '<testMethods>'
            '<testMethod adtcore:name="TEST_OK" '
            'xmlns:adtcore="http://www.sap.com/adt/core"/>'
            '<testMethod adtcore:name="TEST_HONG" '
            'xmlns:adtcore="http://www.sap.com/adt/core">'
            '<alerts><alert kind="failedAssertion" severity="critical">'
            '<title>Sai ket qua</title></alert></alerts>'
            '</testMethod>'
            '</testMethods></testClass></testClasses></program>'
            '</aunit:runResult>').encode("utf-8")


def test_run_unit_tests_separates_pass_from_fail():
    rows = execute.run_unit_tests(sess(reply(UNIT_XML)), "CLAS", "zcl_a")
    assert [r["name"] for r in rows] == ["TEST_OK", "TEST_HONG"]
    assert rows[0]["ok"] is True and rows[0]["message"] == ""
    assert rows[1]["ok"] is False and "Sai ket qua" in rows[1]["message"]


def test_unit_run_details_and_tolerable_alerts():
    xml = UNIT_XML.replace(
        b"<title>Sai ket qua</title>",
        b'<title>Sai ket qua</title><details><detail text="Expected [5] '
        b'Actual [4]"/></details><stack><stackEntry adtcore:description='
        b'"Include: CCAU Line: 13" xmlns:adtcore="http://www.sap.com/adt/core"/>'
        b"</stack>").replace(
        b'<testMethod adtcore:name="TEST_OK" '
        b'xmlns:adtcore="http://www.sap.com/adt/core"/>',
        b'<testMethod adtcore:name="TEST_OK" '
        b'xmlns:adtcore="http://www.sap.com/adt/core"><alerts><alert '
        b'kind="warning" severity="tolerable"><title>No RISK LEVEL</title>'
        b"</alert></alerts></testMethod>")
    sent = {}

    def handler(request):
        if csrf(request):
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        sent["body"] = request.content.decode()
        return httpx.Response(200, content=xml)

    rows = execute.run_unit_tests(sess(handler), "CLAS", "zcl_a")
    assert rows[0]["ok"] is True and "No RISK LEVEL" in rows[0]["message"]
    assert "Expected [5] Actual [4]" in rows[1]["message"]
    assert "Line: 13" in rows[1]["message"]
    # Without explicit risk levels SAP selects no test at all (758).
    assert '<testRiskLevels harmless="true"' in sent["body"]


def test_legitimate_output_containing_error_words_is_not_a_failure():
    """Output hợp lệ của class KHÔNG được coi là lỗi chỉ vì chứa chữ nhạy cảm.

    'Exception', 'Error:' xuất hiện đầy trong output ABAP bình thường (log,
    thông báo nghiệp vụ). Quét chuỗi con trên toàn body sẽ biến một lần chạy
    thành công thành lỗi, và agent mất luôn đường debug.
    """
    out = execute.run_class(
        sess(reply(b"Bat dau\nException caught, retrying\nError: don hang trong\nXong")),
        "zz_a")
    assert "Xong" in out


def test_sap_failure_is_detected_on_the_first_line_only():
    """Hai câu SAP thật sự trả về khi classrun hỏng — đều là dòng đầu tiên."""
    for body in (b"Error: Class does not implement if_oo_adt_classrun~main method!",
                 b"Object ZZ_NOPE of type CLAS does not exist."):
        with pytest.raises(Exception):
            execute.run_class(sess(reply(body)), "zz_a")
