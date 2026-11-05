# tests/unit/test_servicebinding.py
import httpx

from sap_mcp.adt import servicebinding
from sap_mcp.config.registry import System
from sap_mcp.transport.session import AdtSession


def binding(version="V4", package="$TMP"):
    return f"""<?xml version="1.0"?>
<srvb:serviceBinding xmlns:srvb="http://www.sap.com/adt/ddic/ServiceBindings"
  xmlns:adtcore="http://www.sap.com/adt/core" adtcore:name="ZUI_DEMO_O4">
  <adtcore:packageRef adtcore:name="{package}"/>
  <srvb:services srvb:name="ZUI_DEMO_O4"><srvb:content srvb:version="0001">
    <srvb:serviceDefinition adtcore:name="ZUI_DEMO"/></srvb:content></srvb:services>
  <srvb:binding srvb:type="ODATA" srvb:version="{version}" srvb:category="0"/>
</srvb:serviceBinding>""".encode()


def job(severity="OK", text="ZUI_DEMO_O4 published locally"):
    return (f'<asx:abap xmlns:asx="http://www.sap.com/abapxml"><asx:values>'
            f'<DATA><SEVERITY>{severity}</SEVERITY><SHORT_TEXT>{text}'
            f'</SHORT_TEXT><LONG_TEXT/></DATA></asx:values></asx:abap>').encode()


V4_GROUP = b"""<odatav4:serviceGroup xmlns:odatav4="http://www.sap.com/categories/odatav4"
  odatav4:published="true"><odatav4:services odatav4:serviceId="ZUI_DEMO_O4"
  odatav4:serviceUrl="/sap/opu/odata4/sap/zui_demo_o4/srvd/sap/zui_demo/0001/"/>
</odatav4:serviceGroup>"""


class Fake:
    def __init__(self, bind=None, answer=None):
        self.bind = bind or binding()
        self.answer = answer or job()
        self.posts = []

    def __call__(self, request):
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        path = request.url.path
        if request.method == "GET" and "/bindings/" in path:
            return httpx.Response(200, content=self.bind)
        if request.method == "GET" and "/odatav4/" in path:
            return httpx.Response(200, content=V4_GROUP)
        if request.method == "POST":
            self.posts.append(request)
            return httpx.Response(200, content=self.answer)
        return httpx.Response(404)


def sess(fake, **over):
    d = {"url": "https://sap:44300", "username": "U", "allow_write": True}
    d.update(over)
    return AdtSession(System.from_dict("DEV", d),
                      transport=httpx.MockTransport(fake))


def test_publish_posts_job_with_service_params_and_returns_url():
    fake = Fake()
    out = servicebinding.publish(sess(fake), "zui_demo_o4")
    assert out.startswith("OK: ZUI_DEMO_O4 published locally (OData V4)")
    assert "/sap/opu/odata4/sap/zui_demo_o4/srvd/sap/zui_demo/0001/" in out
    req = fake.posts[0]
    assert req.url.path.endswith("/businessservices/odatav4/publishjobs")
    assert req.url.params["servicename"] == "ZUI_DEMO_O4"
    assert req.url.params["serviceversion"] == "0001"
    # 406 with anything else (measured on 758).
    assert req.headers["accept"] == "application/vnd.sap.as+xml"


def test_unpublish_uses_unpublish_job():
    fake = Fake(answer=job(text="ZUI_DEMO_O4 un-published locally"))
    servicebinding.publish(sess(fake), "zui_demo_o4", unpublish=True)
    assert fake.posts[0].url.path.endswith("/odatav4/unpublishjobs")


def test_sap_error_in_a_200_answer_is_reported():
    fake = Fake(answer=job("E", "Service definition is not active"))
    out = servicebinding.publish(sess(fake), "zui_demo_o4")
    assert out.startswith("Error:") and "not active" in out


def test_publish_needs_allow_write_and_an_allowed_package():
    fake = Fake()
    assert "allow_write" in servicebinding.publish(
        sess(fake, allow_write=False), "zui_demo_o4")
    fake = Fake(bind=binding(package="SAPSTD"))
    out = servicebinding.publish(sess(fake), "zui_demo_o4")
    assert out.startswith("Error:") and not fake.posts


def test_non_odata_binding_is_refused():
    fake = Fake(bind=binding(version="1.0"))
    out = servicebinding.publish(sess(fake), "zui_demo_o4")
    assert "only OData V2 and V4" in out and not fake.posts
