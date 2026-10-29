# tests/unit/test_cts_extra.py
import httpx

from sap_mcp.adt import cts
from sap_mcp.config.registry import System
from sap_mcp.transport.session import AdtSession

SYS = System.from_dict("DEV", {"url": "https://sap:44300", "username": "DEVUSER"})

ONE_TR = """<?xml version="1.0" encoding="utf-8"?>
<tm:root xmlns:tm="http://www.sap.com/cts/adt/tm"
         xmlns:adtcore="http://www.sap.com/adt/core">
  <tm:request tm:number="DEVK900123" tm:desc="Sửa FI" tm:type="K"
              tm:status="D" tm:target="QAS" adtcore:createdBy="DEVUSER">
    <tm:abap_object tm:obj_name="ZCL_A" tm:obj_type="CLAS"
                    tm:obj_desc="Lớp A"/>
    <tm:abap_object tm:obj_name="ZREPORT" tm:obj_type="PROG"/>
  </tm:request>
</tm:root>""".encode("utf-8")


def sess(handler) -> AdtSession:
    return AdtSession(SYS, transport=httpx.MockTransport(handler))


def test_get_transport_returns_header_and_objects():
    seen = {}

    def handler(request):
        seen["path"] = request.url.path
        return httpx.Response(200, content=ONE_TR)

    tr = cts.get_transport(sess(handler), "devk900123")
    assert tr["number"] == "DEVK900123"
    assert tr["description"] == "Sửa FI"
    assert {"name": "ZCL_A", "type": "CLAS", "description": "Lớp A"} in tr["objects"]
    assert len(tr["objects"]) == 2
    assert seen["path"] == "/sap/bc/adt/cts/transportrequests/DEVK900123"


def test_get_transport_not_found_raises():
    def handler(request):
        return httpx.Response(404)

    try:
        cts.get_transport(sess(handler), "DEVK999999")
        assert False, "phải ném AdtError"
    except Exception as e:
        assert "404" in str(e)


def test_delete_transport_sends_delete():
    seen = {}

    def handler(request):
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        seen["method"] = request.method
        seen["path"] = request.url.path
        return httpx.Response(200)

    cts.delete_transport(sess(handler), "devk900123")
    assert seen["method"] == "DELETE"
    assert seen["path"] == "/sap/bc/adt/cts/transportrequests/DEVK900123"
