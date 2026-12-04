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


@pytest.mark.parametrize("code,parent", [("INCL", None), ("FUGR/I", "ZFG")])
def test_create_function_group_include_posts_under_the_group(code, parent):
    """SAP refuses L... under programs/includes ("Program names L... are
    reserved"); the include is created in its function group."""
    seen = {}

    def handler(request):
        if csrf(request):
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        seen["url"] = str(request.url)
        seen["body"] = request.content.decode()
        return httpx.Response(201)

    crud.create(sess(handler), code, "lzfgf01", "$TMP", "d", parent=parent)
    assert "/sap/bc/adt/functions/groups/ZFG/includes" in seen["url"]
    assert "finclude:abapFunctionGroupInclude" in seen["body"]
    assert 'adtcore:type="FUGR/I"' in seen["body"]
    body = seen["body"]
    assert 'adtcore:uri="/sap/bc/adt/functions/groups/zfg"' in body
    assert body.index("containerRef") < body.index("packageRef")


@pytest.mark.parametrize("code,ct", [
    ("TABL", "application/vnd.sap.adt.tables.v2+xml"),
    ("STRU", "application/vnd.sap.adt.structures.v2+xml"),
    ("DTEL", "application/vnd.sap.adt.dataelements.v2+xml"),
    ("DOMA", "application/vnd.sap.adt.domains.v2+xml"),
    ("DDLS", "application/vnd.sap.adt.ddlSource+xml"),
    ("DDLX", "application/vnd.sap.adt.ddic.ddlx.v1+xml"),
    ("SRVD", "application/vnd.sap.adt.ddic.srvd.v1+xml"),
])
def test_create_ddic_sends_accept_equal_to_content_type(code, ct):
    """Measured on DEV 758: Accept application/xml -> 406 for these."""
    seen = {}

    def handler(request):
        if csrf(request):
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        seen["ct"] = request.headers.get("content-type", "")
        seen["accept"] = request.headers.get("accept", "")
        return httpx.Response(201)

    crud.create(sess(handler), code, "zmcp_x", "$TMP", "d")
    assert seen["ct"] == ct and seen["accept"] == ct


def test_create_non_ddic_keeps_xml_accept():
    seen = {}

    def handler(request):
        if csrf(request):
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        seen["accept"] = request.headers.get("accept", "")
        return httpx.Response(201)

    crud.create(sess(handler), "PROG", "zmcp_x", "$TMP", "d")
    assert seen["accept"] == "application/xml"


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


CHECK_REFUSED = b"""<?xml version="1.0" encoding="utf-8"?><del:checkResponse
 xmlns:del="http://www.sap.com/adt/deletion"><del:object
 del:externalStrongReferences="1" del:externalWeakReferences="2"
 del:isDeletable="false" adtcore:name="ZMCP_X" adtcore:packageName="ZPKG"
 xmlns:adtcore="http://www.sap.com/adt/core"><del:lockingTransport>
 <del:recording>true</del:recording><del:lockingTransport>
 <del:trkorr>DEVK900123</del:trkorr></del:lockingTransport></del:lockingTransport>
 <del:message del:type="E"><del:text>Used by 1 other DDIC object</del:text></del:message>
 <del:message del:type="S"><del:text/></del:message></del:object></del:checkResponse>"""


def deletion_result(deleted: bool, text: str = "") -> bytes:
    flag = "true" if deleted else "false"
    return (f'<?xml version="1.0" encoding="utf-8"?><del:deletionResult '
            f'xmlns:del="http://www.sap.com/adt/deletion"><del:object '
            f'del:isDeleted="{flag}"><del:message del:type="E"><del:text>{text}'
            f'</del:text></del:message></del:object></del:deletionResult>'
            ).encode()


def test_parse_deletion_reads_verdict_refs_transport_and_messages():
    assert crud.parse_deletion(CHECK_REFUSED) == {
        "ok": False, "strong": 1, "weak": 2, "transport": "DEVK900123",
        "messages": [("E", "Used by 1 other DDIC object")]}
    assert crud.parse_deletion(b"<nope/>") is None


def test_check_deletion_posts_object_uri():
    seen = {}

    def handler(request):
        if csrf(request):
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        seen["path"] = request.url.path
        seen["ct"] = request.headers["content-type"]
        seen["body"] = request.content.decode()
        return httpx.Response(200, content=CHECK_REFUSED)

    verdict = crud.check_deletion(sess(handler), "FUNC", "z_fm", "zgroup")
    assert seen["path"] == "/sap/bc/adt/deletion/check"
    assert seen["ct"] == crud.DELETION_CHECK_TYPE
    assert ('adtcore:uri="/sap/bc/adt/functions/groups/ZGROUP/fmodules/Z_FM"'
            in seen["body"])
    assert verdict["ok"] is False


def test_delete_uses_deletion_api_with_transport_and_no_lock():
    seen = []

    def handler(request):
        if csrf(request):
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        seen.append((request.method, request.url.path, request.content.decode()))
        return httpx.Response(200, content=deletion_result(True))

    crud.delete(sess(handler), "CLAS", "zcl_a", transport="devk900123")
    assert [(m, p) for m, p, _ in seen] == [("POST", "/sap/bc/adt/deletion/delete")]
    body = seen[0][2]
    assert 'adtcore:uri="/sap/bc/adt/oo/classes/ZCL_A"' in body
    assert "<del:transportNumber>DEVK900123</del:transportNumber>" in body


def test_delete_raises_when_sap_does_not_delete():
    def handler(request):
        if csrf(request):
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        return httpx.Response(200, content=deletion_result(False, "ZCL_A does not exist"))

    with pytest.raises(AdtError, match="ZCL_A does not exist"):
        crud.delete(sess(handler), "CLAS", "zcl_a")


def test_creation_body_srvb_carries_service_and_binding_version():
    import xml.etree.ElementTree as ET
    ns = "{http://www.sap.com/adt/ddic/ServiceBindings}"
    root = ET.fromstring(crud.build_creation_body(
        "SRVB", "zui_demo_o4", "$tmp", "d", "EN",
        service_definition="zui_demo", binding_version="v4"))
    sd = root.find(f"{ns}services/{ns}content/{ns}serviceDefinition")
    assert sd.attrib["{http://www.sap.com/adt/core}name"] == "ZUI_DEMO"
    assert root.find(f"{ns}binding").attrib[f"{ns}version"] == "V4"


def test_creation_body_srvb_rejects_unknown_version():
    with pytest.raises(ValueError, match="V2 or V4"):
        crud.build_creation_body("SRVB", "z_bind", "$tmp", "d", "EN",
                                 service_definition="zsd", binding_version="V3")


def test_lock_object_cannot_be_created_as_empty_shell():
    with pytest.raises(ValueError, match="ENQU"):
        crud.build_creation_body("ENQU", "ezdemo", "$tmp", "d", "EN")


def test_delete_srvb_uses_lock_and_delete_not_the_deletion_api():
    seen = []

    def handler(request):
        if csrf(request):
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        q = str(request.url.query)
        seen.append((request.method, request.url.path.rsplit("/", 1)[-1].lower(),
                     "LOCK" if "_action=LOCK" in q else
                     "UNLOCK" if "_action=UNLOCK" in q else ""))
        if "_action=LOCK" in q:
            return httpx.Response(200, content=(
                b'<asx:abap xmlns:asx="http://www.sap.com/abapxml"><asx:values>'
                b'<DATA><LOCK_HANDLE>LH1</LOCK_HANDLE></DATA></asx:values>'
                b'</asx:abap>'))
        return httpx.Response(200)

    crud.delete(sess(handler), "SRVB", "zui_demo_o4")
    assert seen == [("POST", "zui_demo_o4", "LOCK"),
                    ("DELETE", "zui_demo_o4", ""),
                    ("POST", "zui_demo_o4", "UNLOCK")]
