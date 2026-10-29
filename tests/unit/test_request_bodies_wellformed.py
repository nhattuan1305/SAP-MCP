# tests/unit/test_request_bodies_wellformed.py
"""Mọi payload XML gửi lên SAP phải parse được.

build_package_body từng đóng thẻ bằng '<\\pak:transport>' (gạch chéo NGƯỢC)
— trong f-string Python '\\p' không phải escape hợp lệ nên ký tự đứng nguyên,
không có SyntaxError, và test cũ chỉ so chuỗi con nên không thấy gì. Hệ thật
trả HTTP 500 khi tạo package.

Kiểm bằng cách parse thay vì so chuỗi: XML hỏng thì ParseError, không cần
biết trước hỏng ở đâu.
"""
import xml.etree.ElementTree as ET

import pytest

from sap_mcp.adt import crud, cts

CREATABLE = [c for c, k in crud.uri.KINDS.items() if k.creatable]


def parses(body: str) -> ET.Element:
    return ET.fromstring(body)


def test_package_body_is_wellformed_xml():
    root = parses(crud.build_package_body("$ZTEST", "Gói thử", "$TMP", "EN"))
    assert root.tag.endswith("package")
    tags = {e.tag.rsplit("}", 1)[-1] for e in root.iter()}
    assert {"attributes", "superPackage", "transport", "softwareComponent"} <= tags


def test_package_body_closes_every_element():
    """Thẻ mở và thẻ đóng phải cân — ET bắt được thẻ đóng sai dạng."""
    body = crud.build_package_body("ZFI_CORE", "Gói FI", "ZFI", "EN")
    assert "<\\" not in body
    parses(body)


@pytest.mark.parametrize("code", CREATABLE)
def test_creation_body_is_wellformed_xml(code):
    kwargs = {}
    if code == "SRVB":
        kwargs["service_definition"] = "ZSD_ORDER"
    body = crud.build_creation_body(code, "ZTEST_OBJ", "$TMP", "Mô tả",
                                    "EN", **kwargs)
    root = parses(body)
    assert root.attrib
    assert any(e.tag.endswith("packageRef") for e in root.iter())


def test_transport_body_is_wellformed_xml():
    root = parses(cts.build_transport_body("Sửa đơn hàng", "K", "U", "QAS"))
    assert any(e.tag.endswith("request") for e in root.iter())


# Schema pak:package của ADT là một SEQUENCE bắt buộc, không phải tập tuỳ ý.
# Thiếu một phần tử thì SAP trả 400 "System expected the element '...'"; thiếu
# transportLayer thì handler dump NULL reference (HTTP 500) thay vì báo lỗi.
# Thứ tự dưới đây đã kiểm trực tiếp trên NW 758.
PACKAGE_SEQUENCE = ["attributes", "superPackage", "transport", "translation",
                    "useAccesses", "packageInterfaces", "subPackages"]


def test_package_body_has_every_element_sap_requires_in_order():
    root = parses(crud.build_package_body("$ZTEST", "Gói thử", "$TMP", "EN",
                                          responsible="NHATPD"))
    children = [e.tag.rsplit("}", 1)[-1] for e in root]
    assert children == PACKAGE_SEQUENCE


def test_package_transport_carries_software_component_and_layer():
    """transportLayer rỗng vẫn phải có mặt — thiếu nó SAP dump chứ không báo lỗi."""
    root = parses(crud.build_package_body("$ZTEST", "Gói thử", "$TMP", "EN",
                                          responsible="NHATPD"))
    transport = [e for e in root if e.tag.endswith("transport")][0]
    inner = [e.tag.rsplit("}", 1)[-1] for e in transport]
    assert inner == ["softwareComponent", "transportLayer"]


def test_package_body_names_the_responsible_user():
    """SAP từ chối: 'Enter a valid user, not , as the person responsible'."""
    body = crud.build_package_body("$ZTEST", "Gói thử", "$TMP", "EN",
                                   responsible="nhatpd")
    root = parses(body)
    key = "{http://www.sap.com/adt/core}responsible"
    assert root.attrib[key] == "NHATPD"
