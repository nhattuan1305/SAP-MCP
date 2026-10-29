# tests/unit/test_crud.py
import httpx
import pytest

from sap_mcp.adt import crud
from sap_mcp.config.registry import System
from sap_mcp.transport.errors import AdtError
from sap_mcp.transport.session import AdtSession

SYS = System.from_dict("DEV", {"url": "https://sap:44300", "username": "U"})

LOCK_OK = b"""<?xml version="1.0" encoding="utf-8"?>
<asx:abap xmlns:asx="http://www.sap.com/abapxml"><asx:values><DATA>
  <LOCK_HANDLE>LH-42</LOCK_HANDLE>
  <MODIFICATION_SUPPORT>modificationSupported</MODIFICATION_SUPPORT>
</DATA></asx:values></asx:abap>"""

LOCK_TAKEN = b"""<?xml version="1.0" encoding="utf-8"?>
<exc:exception xmlns:exc="http://www.sap.com/abapxml/types/communicationframework">
  <type id="ExceptionResourceAlreadyLocked"/>
  <message lang="EN">locked by DEVUSER2</message>
</exc:exception>"""


def sess(handler) -> AdtSession:
    return AdtSession(SYS, transport=httpx.MockTransport(handler))


def csrf(request):
    return request.headers.get("x-csrf-token") == "fetch"


def test_parse_lock_handle():
    assert crud.parse_lock_handle(LOCK_OK) == "LH-42"
    assert crud.parse_lock_handle(b"<nope/>") == ""


def test_lock_sends_action_and_stateful_header():
    seen = {}

    def handler(request):
        if csrf(request):
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        seen["url"] = str(request.url)
        seen["stateful"] = request.headers.get("x-sap-adt-sessiontype")
        seen["accept"] = request.headers.get("accept", "")
        return httpx.Response(200, content=LOCK_OK)

    assert crud.lock(sess(handler), "PROG", "ztest") == "LH-42"
    assert "_action=LOCK" in seen["url"] and "accessMode=MODIFY" in seen["url"]
    assert seen["stateful"] == "stateful"
    assert "com.sap.adt.lock.result" in seen["accept"]


def test_lock_conflict_explains_eclipse():
    def handler(request):
        if csrf(request):
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        return httpx.Response(403, content=LOCK_TAKEN)

    with pytest.raises(AdtError) as exc:
        crud.lock(sess(handler), "PROG", "ztest")
    assert "Eclipse" in str(exc.value)


def test_lock_without_handle_is_an_error():
    def handler(request):
        if csrf(request):
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        return httpx.Response(200, content=b"<empty/>")

    with pytest.raises(AdtError, match="lock handle"):
        crud.lock(sess(handler), "PROG", "ztest")


def test_unlock_passes_handle_and_never_raises():
    seen = {}

    def handler(request):
        if csrf(request):
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        seen["url"] = str(request.url)
        return httpx.Response(200)

    assert crud.unlock(sess(handler), "PROG", "ztest", "LH-42") is True
    assert "_action=UNLOCK" in seen["url"] and "lockHandle=LH-42" in seen["url"]


def test_unlock_swallows_failures():
    def handler(request):
        if csrf(request):
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        return httpx.Response(500)

    assert crud.unlock(sess(handler), "PROG", "ztest", "LH-42") is False


def test_unlock_never_raises_on_bad_input():
    def handler(request):
        return httpx.Response(200)

    assert crud.unlock(sess(handler), "ZZZZ", "ztest", "LH-42") is False
    assert crud.unlock(sess(handler), "PROG", "bad name", "LH-42") is False


def test_creation_body_has_mandatory_adtcore_attributes():
    body = crud.build_creation_body("CLAS", "zcl_a", "$tmp", "Mô tả", "EN")
    assert 'adtcore:name="ZCL_A"' in body
    assert 'adtcore:type="CLAS/OC"' in body
    assert 'adtcore:description="Mô tả"' in body
    assert 'adtcore:language="EN"' in body
    assert 'adtcore:masterLanguage="EN"' in body
    assert 'adtcore:packageRef' in body and 'adtcore:name="$TMP"' in body
    assert body.startswith("<?xml")


def test_creation_body_escapes_description():
    """Mô tả do người dùng nhập có thể chứa ", & , < — payload phải parse
    được và giá trị phải quay về nguyên vẹn."""
    import xml.etree.ElementTree as ET
    nasty = 'a "b" & <c> \'d\''
    body = crud.build_creation_body("CLAS", "zcl_a", "$tmp", nasty, "EN")
    root = ET.fromstring(body)
    described = root.attrib["{http://www.sap.com/adt/core}description"]
    assert described == nasty


def test_creation_body_srvd_adds_source_type():
    body = crud.build_creation_body("SRVD", "z_srv", "$tmp", "d", "EN")
    assert 'srvd:srvdSourceType="S"' in body


def test_creation_body_srvb_requires_service_definition():
    with pytest.raises(ValueError, match="service_definition"):
        crud.build_creation_body("SRVB", "z_bind", "$tmp", "d", "EN")


def test_create_rejects_non_creatable_type():
    def handler(request):
        return httpx.Response(200)

    with pytest.raises(ValueError, match="MSAG"):
        crud.create(sess(handler), "MSAG", "zmsg", "$tmp", "d")


def test_create_posts_to_collection_with_transport():
    seen = {}

    def handler(request):
        if csrf(request):
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        seen["url"] = str(request.url)
        seen["ct"] = request.headers.get("content-type", "")
        seen["body"] = request.content.decode()
        return httpx.Response(201)

    crud.create(sess(handler), "CLAS", "zcl_a", "ZFI_CORE", "Mô tả",
                transport="DEVK900123")
    assert "/sap/bc/adt/oo/classes" in seen["url"]
    assert "corrNr=DEVK900123" in seen["url"]
    assert seen["ct"] == "application/*"
    assert "ZCL_A" in seen["body"]


def test_exists_true_and_false():
    def found(request):
        return httpx.Response(200, content=b"<x/>")

    def missing(request):
        return httpx.Response(404)

    assert crud.exists(sess(found), "CLAS", "zcl_a") is True
    assert crud.exists(sess(missing), "CLAS", "zcl_a") is False


def test_exists_raises_on_server_error():
    def handler(request):
        return httpx.Response(500)

    with pytest.raises(AdtError):
        crud.exists(sess(handler), "CLAS", "zcl_a")


def test_exists_false_only_on_404():
    def handler(request):
        return httpx.Response(404)

    assert crud.exists(sess(handler), "CLAS", "zcl_a") is False


def test_delete_sends_lock_handle():
    seen = {}

    def handler(request):
        if csrf(request):
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        if request.method == "POST":
            return httpx.Response(200, content=LOCK_OK)
        seen["method"] = request.method
        seen["url"] = str(request.url)
        return httpx.Response(200)

    crud.delete(sess(handler), "CLAS", "zcl_a")
    assert seen["method"] == "DELETE"
    assert "lockHandle=LH-42" in seen["url"]
