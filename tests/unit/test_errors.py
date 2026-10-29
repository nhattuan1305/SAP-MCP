# tests/unit/test_errors.py
import pytest

from sap_mcp.transport.errors import AdtError, parse_exception, describe, raise_for

EXC = b"""<?xml version="1.0" encoding="utf-8"?>
<exc:exception xmlns:exc="http://www.sap.com/abapxml/types/communicationframework">
  <namespace id="com.sap.adt"/>
  <type id="ExceptionResourceAlreadyLocked"/>
  <message lang="EN">Object is locked by user DEVUSER</message>
</exc:exception>"""

NESTED = b"""<?xml version="1.0" encoding="utf-8"?>
<exc:exception xmlns:exc="http://www.sap.com/abapxml/types/communicationframework">
  <properties><nestedException><type id="NestedTypeShouldNotWin"/></nestedException></properties>
  <type id="RealOuterType"/>
  <message lang="EN">Outer message</message>
</exc:exception>"""

BOM_EXC = b"\xef\xbb\xbf" + EXC

HTML_BODY = (b"<html><head><title>502 Bad Gateway</title></head>"
             b"<body>Bad Gateway</body></html>")


def test_parse_exception_extracts_type_and_message():
    assert parse_exception(EXC) == (
        "ExceptionResourceAlreadyLocked", "Object is locked by user DEVUSER")


def test_parse_exception_tolerates_garbage():
    assert parse_exception(b"<html>nope") == ("", "")
    assert parse_exception(b"") == ("", "")


def test_describe_401():
    msg = describe(401, b"", "DEV", "đọc ZCL_A")
    assert msg.startswith("Error:") and "xác thực" in msg and "DEV" in msg


def test_describe_403_authorization():
    msg = describe(403, b"", "DEV", "ghi ZCL_A")
    assert "quyền" in msg


def test_describe_404_names_the_action():
    msg = describe(404, b"", "DEV", "đọc CLAS ZCL_A")
    assert "không tìm thấy" in msg and "ZCL_A" in msg


def test_describe_uses_adt_message_when_present():
    msg = describe(423, EXC, "DEV", "khoá ZCL_A")
    assert "DEVUSER" in msg


def test_describe_locked_object_is_explained():
    msg = describe(403, EXC, "DEV", "khoá ZCL_A")
    assert "đang bị khoá" in msg


def test_adt_error_str_includes_status():
    e = AdtError(500, "X", "boom", "DEV", "ghi ZCL_A")
    assert "500" in str(e) and "boom" in str(e)


@pytest.mark.parametrize("status", [200, 201, 204, 299])
def test_raise_for_is_silent_on_success(status):
    raise_for(status, b"", "DEV", "ghi ZCL_A")  # must not raise


def test_raise_for_raises_with_status_and_action():
    with pytest.raises(AdtError) as exc_info:
        raise_for(500, b"", "DEV", "ghi ZCL_A")
    e = exc_info.value
    assert e.status == 500
    assert "ghi ZCL_A" in str(e)
    assert "DEV" in str(e)


def test_raise_for_salvages_plain_text_body():
    with pytest.raises(AdtError) as exc_info:
        raise_for(500, b"Internal Server Error at node 3", "DEV", "ghi ZCL_A")
    assert "Internal Server Error at node 3" in str(exc_info.value)


@pytest.mark.parametrize("status,body", [
    (500, b"Internal Server Error at node 3"),
    (423, EXC),
    (502, HTML_BODY),
    (500, b""),
])
def test_raise_for_and_describe_agree(status, body):
    described = describe(status, body, "DEV", "ghi ZCL_A")
    with pytest.raises(AdtError) as exc_info:
        raise_for(status, body, "DEV", "ghi ZCL_A")
    assert described == str(exc_info.value)


def test_nested_type_does_not_win():
    code, message = parse_exception(NESTED)
    assert code == "RealOuterType"
    assert message == "Outer message"


def test_bom_prefixed_xml_is_not_echoed():
    msg = describe(423, BOM_EXC, "DEV", "khoá ZCL_A")
    assert "DEVUSER" in msg
    assert "<" not in msg


def test_html_body_is_not_echoed():
    msg = describe(502, HTML_BODY, "DEV", "ghi ZCL_A")
    assert "<html" not in msg
    assert "<body" not in msg


def test_secrets_are_redacted():
    msg = describe(500, b"Authorization: Basic ZGV2OnBhc3M= failed", "DEV", "ghi ZCL_A")
    assert "ZGV2OnBhc3M=" not in msg
    assert "[đã ẩn]" in msg


def test_salvaged_text_is_truncated():
    body = b"x" * 1000
    msg = describe(500, body, "DEV", "ghi ZCL_A")
    assert msg.count("x") <= 200
    assert msg.rstrip().endswith("…")


SAP_DUMP_PAGE = (
    '<!DOCTYPE html>\n<html><head>\n'
    '<meta http-equiv="content-type" content="text/html; charset=windows-1252" />\n'
    '<title>Application Server Error</title>\n'
    '<style>\nbody { background: #ffffff; text-align: center; width:100%; '
    'height:100%; overflow:hidden; }\n.content { display: table; position:absolute; '
    'width:100%; height:80%; }\n.valigned { display: table-cell; }\n'
    '.errorTextHeader { font-size: 40px; color: #444444; }\n</style>\n'
    '</head><body><div class="content"><div class="valigned">\n'
    '<p class="errorTextHeader">500 Internal Server Error</p>\n'
    '<p class="detailText">LOAD_PROGRAM_NOT_FOUND</p>\n'
    '</div></div>\n<script>var d = "20260806"; document.write(d);</script>\n'
    '</body></html>').encode("utf-8")


def test_html_error_page_surfaces_the_real_reason():
    """Trang lỗi của SAP mở đầu bằng ~200 ký tự CSS. Cắt thô ở 200 ký tự thì
    lý do thật (LOAD_PROGRAM_NOT_FOUND) không bao giờ tới agent — thông điệp
    dài mà rỗng nghĩa còn tệ hơn không có."""
    msg = describe(500, SAP_DUMP_PAGE, "DEV", "chạy report")
    assert "LOAD_PROGRAM_NOT_FOUND" in msg
    assert "background: #ffffff" not in msg
    assert "document.write" not in msg


def test_html_stripping_keeps_secrets_hidden():
    body = b"<html><body>Authorization: Basic YWRtaW46c2VjcmV0</body></html>"
    msg = describe(500, body, "DEV", "thu")
    assert "YWRtaW46c2VjcmV0" not in msg
