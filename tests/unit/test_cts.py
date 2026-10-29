# tests/unit/test_cts.py
import httpx

from sap_mcp.adt import cts
from sap_mcp.config.registry import System
from sap_mcp.transport.session import AdtSession

SYS = System.from_dict("DEV", {"url": "https://sap:44300", "username": "DEVUSER"})

TR_XML = """<?xml version="1.0" encoding="utf-8"?>
<tm:root xmlns:tm="http://www.sap.com/cts/adt/tm"
         xmlns:adtcore="http://www.sap.com/adt/core">
  <tm:workbench>
    <tm:modifiable>
      <tm:request tm:number="DEVK900123" tm:desc="Sửa báo cáo FI"
                  tm:type="K" tm:status="D" tm:target="QAS"
                  adtcore:createdBy="DEVUSER">
        <tm:task tm:number="DEVK900124" tm:owner="DEVUSER"/>
      </tm:request>
      <tm:request tm:number="DEVK900125" tm:desc="Không có owner"
                  tm:type="K" tm:status="D">
        <tm:task tm:number="DEVK900126" tm:owner="OTHER"/>
      </tm:request>
    </tm:modifiable>
  </tm:workbench>
</tm:root>""".encode("utf-8")

CREATED = """<?xml version="1.0" encoding="utf-8"?>
<tm:root xmlns:tm="http://www.sap.com/cts/adt/tm">
  <tm:request tm:number="DEVK900999" tm:desc="Mới"/>
</tm:root>""".encode("utf-8")


def sess(handler) -> AdtSession:
    return AdtSession(SYS, transport=httpx.MockTransport(handler))


def csrf(request):
    return request.headers.get("x-csrf-token") == "fetch"


def test_parse_transports():
    rows = cts.parse_transports(TR_XML)
    assert rows[0] == {"number": "DEVK900123", "description": "Sửa báo cáo FI",
                       "type": "K", "status": "D", "target": "QAS",
                       "owner": "DEVUSER"}


def test_parse_transports_falls_back_to_task_owner():
    assert cts.parse_transports(TR_XML)[1]["owner"] == "OTHER"


def test_parse_transports_empty():
    assert cts.parse_transports(b"<tm:root/>") == []


def test_list_transports_filters_to_modifiable_workbench():
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        return httpx.Response(200, content=TR_XML)

    rows = cts.list_transports(sess(handler))
    assert len(rows) == 2
    assert "targets=true" in seen["url"]
    assert "DEVUSER" in seen["url"]
    # trfunction/trstatus are silently ignored by SAP (empty list on DEV).
    assert "requestType=K" in seen["url"]
    assert "requestStatus=D" in seen["url"]


def test_build_transport_body():
    body = cts.build_transport_body("Sửa & xem", "K", "DEVUSER")
    assert 'tm:useraction="newrequest"' in body
    assert "Sửa &amp; xem" in body
    assert 'tm:type="K"' in body
    assert 'tm:owner="DEVUSER"' in body


def test_create_transport_returns_number():
    seen = {}

    def handler(request):
        if csrf(request):
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        seen["body"] = request.content.decode()
        seen["accept"] = request.headers.get("accept")
        return httpx.Response(200, content=CREATED)

    assert cts.create_transport(sess(handler), "Mới") == "DEVK900999"
    assert "newrequest" in seen["body"]
    # SAP answers 406 to any other Accept (measured on DEV).
    assert seen["accept"] == "application/vnd.sap.adt.transportorganizer.v1+xml"


def test_create_transport_without_number_raises():
    def handler(request):
        if csrf(request):
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        return httpx.Response(200, content=b"<tm:root/>")

    try:
        cts.create_transport(sess(handler), "Mới")
        assert False, "phải ném AdtError"
    except Exception as e:
        assert "no transport number" in str(e)


def test_release_transport_posts_newreleasejobs():
    seen = {}

    def handler(request):
        if csrf(request):
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        seen["path"] = request.url.path
        return httpx.Response(200, content=b"<tm:root/>")

    cts.release_transport(sess(handler), "devk900123")
    assert seen["path"] == \
        "/sap/bc/adt/cts/transportrequests/DEVK900123/newreleasejobs"
