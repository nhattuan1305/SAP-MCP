# tests/unit/test_accept_headers.py
"""ADT không chấp nhận Accept: application/xml.

Mỗi resource ADT khai báo content type riêng có version
(application/vnd.sap.adt.oo.classes.v4+xml, ...transportorganizertree.v1+xml,
...). Gửi 'application/xml' bị trả HTTP 406 "The message content is not
acceptable" trên hệ thật (đã kiểm trên NW 758) — nhưng MockTransport nhận
mọi Accept nên cả lớp lỗi này lọt qua unit test.

Cách chữa là để mặc định '*/*' của AdtSession: SAP tự trả biểu diễn nó ưu
tiên, và không phải khoá cứng version nào — hệ khác release sẽ trả v2 thay
vì v1 mà parser vẫn đọc được vì root element không đổi.

Handler ở đây bắt chước hệ thật: 406 nếu Accept là application/xml.
"""
import httpx
import pytest

from sap_mcp.adt import crud, cts, source
from sap_mcp.config.registry import System
from sap_mcp.transport.session import AdtSession

SYS = System.from_dict("DEV", {"url": "https://sap:44300", "username": "U"})

NOT_ACCEPTABLE = (b'<?xml version="1.0" encoding="utf-8"?>'
                  b'<exc:exception xmlns:exc="http://www.sap.com/abapxml">'
                  b"<localizedMessage>The message content is not acceptable."
                  b"</localizedMessage></exc:exception>")

CLASS_XML = """<?xml version="1.0" encoding="utf-8"?>
<class:abapClass xmlns:class="http://www.sap.com/adt/oo/classes"
   xmlns:adtcore="http://www.sap.com/adt/core"
   adtcore:name="ZCL_ORDER" class:final="true">
  <adtcore:packageRef adtcore:name="ZSD"/>
</class:abapClass>""".encode("utf-8")

OUTLINE_XML = """<?xml version="1.0" encoding="utf-8"?>
<abapsource:objectStructureElement
   xmlns:abapsource="http://www.sap.com/adt/abapsource"
   xmlns:adtcore="http://www.sap.com/adt/core" adtcore:name="ZCL_ORDER">
  <abapsource:objectStructureElement adtcore:name="GET_TOTAL"
     adtcore:type="CLAS/OM" abapsource:visibility="public"/>
</abapsource:objectStructureElement>""".encode("utf-8")

TRANSPORTS_XML = """<?xml version="1.0" encoding="utf-8"?>
<tm:root xmlns:tm="http://www.sap.com/cts/adt/tm">
  <tm:workbench><tm:modifiable>
    <tm:request tm:number="DEVK900123" tm:desc="Sua don hang"
       tm:type="K" tm:status="D" tm:target="QAS" tm:owner="U"/>
  </tm:modifiable></tm:workbench>
</tm:root>""".encode("utf-8")


def picky(payload: bytes):
    """Handler từ chối application/xml đúng như hệ SAP thật."""
    def handler(request):
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        if "application/xml" in (request.headers.get("accept") or ""):
            return httpx.Response(406, content=NOT_ACCEPTABLE)
        return httpx.Response(200, content=payload)
    return handler


def sess(payload: bytes) -> AdtSession:
    return AdtSession(SYS, transport=httpx.MockTransport(picky(payload)))


def test_exists_does_not_send_application_xml():
    assert crud.exists(sess(CLASS_XML), "CLAS", "zcl_order") is True


def test_class_info_does_not_send_application_xml():
    assert source.class_info(sess(CLASS_XML), "zcl_order")["final"] is True


def test_object_package_does_not_send_application_xml():
    assert source.object_package(sess(CLASS_XML), "CLAS", "zcl_order") == "ZSD"


def test_object_structure_does_not_send_application_xml():
    members = source.object_structure(sess(OUTLINE_XML), "zcl_order")
    assert [m["name"] for m in members] == ["GET_TOTAL"]


def test_list_transports_does_not_send_application_xml():
    trs = cts.list_transports(sess(TRANSPORTS_XML))
    assert [t["number"] for t in trs] == ["DEVK900123"]


def test_get_transport_does_not_send_application_xml():
    assert cts.get_transport(sess(TRANSPORTS_XML), "devk900123")["number"] == "DEVK900123"


@pytest.mark.parametrize("status", [404])
def test_exists_still_reports_missing_object(status):
    """Sửa Accept không được làm 404 biến thành lỗi."""
    def handler(request):
        return httpx.Response(status, content=b"")

    s = AdtSession(SYS, transport=httpx.MockTransport(handler))
    assert crud.exists(s, "CLAS", "zcl_nope") is False
