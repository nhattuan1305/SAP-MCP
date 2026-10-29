# tests/unit/test_devtools_extra.py
import httpx

from sap_mcp.adt import crud, devtools
from sap_mcp.config.registry import System
from sap_mcp.transport.session import AdtSession

SYS = System.from_dict("DEV", {"url": "https://sap:44300", "username": "U"})

INACTIVE = b"""<?xml version="1.0"?>
<ioc:inactiveObjects xmlns:ioc="http://www.sap.com/adt/ioc"
                     xmlns:adtcore="http://www.sap.com/adt/core">
  <ioc:entry><ioc:object><ioc:ref adtcore:name="ZCL_A" adtcore:type="CLAS/OC"
      adtcore:uri="/sap/bc/adt/oo/classes/ZCL_A"/></ioc:object></ioc:entry>
  <ioc:entry><ioc:object><ioc:ref adtcore:name="ZCL_NGOAI" adtcore:type="CLAS/OC"
      adtcore:uri="/sap/bc/adt/oo/classes/ZCL_NGOAI"/></ioc:object></ioc:entry>
</ioc:inactiveObjects>"""


def pkg_nodes(*names):
    inner = b"".join(
        b"<SEU_ADT_REPOSITORY_OBJ_NODE><OBJECT_TYPE>CLAS/OC</OBJECT_TYPE>"
        b"<OBJECT_NAME>" + n + b"</OBJECT_NAME>"
        b"<OBJECT_URI>/sap/bc/adt/oo/classes/" + n + b"</OBJECT_URI>"
        b"<DESCRIPTION></DESCRIPTION></SEU_ADT_REPOSITORY_OBJ_NODE>"
        for n in names)
    return (b'<?xml version="1.0"?><asx:abap xmlns:asx="http://www.sap.com/abapxml">'
            b"<asx:values><DATA><TREE_CONTENT>" + inner +
            b"</TREE_CONTENT></DATA></asx:values></asx:abap>")


def sess(handler) -> AdtSession:
    return AdtSession(SYS, transport=httpx.MockTransport(handler))


def csrf(request):
    return request.headers.get("x-csrf-token") == "fetch"


def test_pretty_print_posts_source_and_returns_formatted():
    seen = {}

    def handler(request):
        if csrf(request):
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        seen["path"] = request.url.path
        seen["body"] = request.content.decode()
        return httpx.Response(200, text="REPORT ztest.\n  WRITE 'x'.")

    out = devtools.pretty_print(sess(handler), "report ztest. write 'x'.")
    assert out.startswith("REPORT")
    assert seen["path"] == "/sap/bc/adt/abapsource/prettyprinter"
    assert "report ztest." in seen["body"]


def test_activate_refs_uses_given_uris():
    seen = {}

    def handler(request):
        if csrf(request):
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        seen["body"] = request.content.decode()
        return httpx.Response(200)

    assert devtools.activate_refs(
        sess(handler), [("/sap/bc/adt/oo/classes/ZCL_A", "ZCL_A")]) == []
    assert 'adtcore:uri="/sap/bc/adt/oo/classes/ZCL_A"' in seen["body"]


def test_activate_package_only_activates_objects_of_that_package():
    seen = {}

    def handler(request):
        if csrf(request):
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        if request.method == "GET":
            return httpx.Response(200, content=INACTIVE)
        if request.url.path.endswith("/nodestructure"):
            return httpx.Response(200, content=pkg_nodes(b"ZCL_A"))
        seen["body"] = request.content.decode()
        return httpx.Response(200)

    result = devtools.activate_package(sess(handler), "ZFI")
    assert result["activated"] == ["ZCL_A"]
    assert result["errors"] == []
    assert "ZCL_NGOAI" not in seen["body"]


def test_activate_package_with_nothing_inactive():
    def handler(request):
        if csrf(request):
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        if request.method == "GET":
            return httpx.Response(200, content=b"<ioc:inactiveObjects/>")
        return httpx.Response(200, content=pkg_nodes(b"ZCL_A"))

    result = devtools.activate_package(sess(handler), "ZFI")
    assert result["activated"] == []


def test_create_package_body_for_local_package():
    body = crud.build_package_body("$ZTEST", "Gói thử", "$TMP", "EN")
    assert 'adtcore:name="$ZTEST"' in body
    assert 'adtcore:type="DEVC/K"' in body
    assert 'pak:name="LOCAL"' in body
    assert 'adtcore:name="$TMP"' in body


def test_create_package_body_for_transportable_package():
    body = crud.build_package_body("ZFI_CORE", "Gói FI", "ZFI", "EN")
    assert 'pak:name="HOME"' in body


def test_create_package_posts_to_packages_collection():
    seen = {}

    def handler(request):
        if csrf(request):
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        seen["path"] = request.url.path
        seen["url"] = str(request.url)
        return httpx.Response(201)

    crud.create_package(sess(handler), "$ZTEST", "Gói thử", "$TMP")
    assert seen["path"] == "/sap/bc/adt/packages"
    assert "corrNr" not in seen["url"]


def test_create_package_accept_matches_content_type():
    """SAP trả 415 khi Content-Type là packages.v1+xml còn Accept là '*/*'.
    Riêng collection này Accept phải trùng Content-Type."""
    seen = {}

    def handler(request):
        if csrf(request):
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        seen["accept"] = request.headers.get("accept")
        seen["ctype"] = request.headers.get("content-type")
        if seen["accept"] != seen["ctype"]:
            return httpx.Response(415, content=b"Unsupported Media Type")
        return httpx.Response(201)

    crud.create_package(sess(handler), "$ZTEST", "Gói thử", "$TMP")
    assert seen["accept"] == seen["ctype"] == crud.PACKAGE_CONTENT_TYPE


def test_create_package_sends_logged_in_user_as_responsible():
    seen = {}

    def handler(request):
        if csrf(request):
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        seen["body"] = request.content.decode("utf-8")
        return httpx.Response(201)

    crud.create_package(sess(handler), "$ZTEST", "Gói thử", "$TMP")
    assert 'adtcore:responsible="U"' in seen["body"]
