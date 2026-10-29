# tests/unit/test_metadata.py
import httpx

from sap_mcp.adt import search, source, uri
from sap_mcp.config.registry import System
from sap_mcp.transport.session import AdtSession

SYS = System.from_dict("DEV", {"url": "https://sap:44300", "username": "U"})

CLASS_META = """<?xml version="1.0" encoding="utf-8"?>
<class:abapClass xmlns:class="http://www.sap.com/adt/oo/classes"
    xmlns:adtcore="http://www.sap.com/adt/core"
    adtcore:name="ZCL_ORDER" adtcore:description="Đơn hàng"
    class:final="true" class:abstract="false" class:visibility="public">
  <adtcore:packageRef adtcore:name="ZSD"/>
  <class:superClassRef adtcore:name="ZCL_BASE"/>
  <class:interface adtcore:name="ZIF_ORDER"/>
  <class:interface adtcore:name="IF_SERIALIZABLE_OBJECT"/>
  <class:include class:includeType="definitions"/>
  <class:include class:includeType="testclasses"/>
</class:abapClass>""".encode("utf-8")

OUTLINE = b"""<?xml version="1.0" encoding="utf-8"?>
<abapsource:objectStructureElement
    xmlns:abapsource="http://www.sap.com/adt/abapsource"
    xmlns:adtcore="http://www.sap.com/adt/core">
  <objectStructureElement adtcore:name="GET_ITEMS" adtcore:type="CLAS/OM"
                          visibility="public"/>
</abapsource:objectStructureElement>"""


def fugr_nodes():
    return (b'<?xml version="1.0"?><asx:abap xmlns:asx="http://www.sap.com/abapxml">'
            b'<asx:values><DATA><TREE_CONTENT>'
            b'<SEU_ADT_REPOSITORY_OBJ_NODE>'
            b'<OBJECT_TYPE>FUGR/FF</OBJECT_TYPE>'
            b'<OBJECT_NAME>Z_GET_ORDER</OBJECT_NAME>'
            b'<OBJECT_URI>/sap/bc/adt/functions/groups/ZFG/fmodules/Z_GET_ORDER</OBJECT_URI>'
            b'<DESCRIPTION>Lay don hang</DESCRIPTION>'
            b'</SEU_ADT_REPOSITORY_OBJ_NODE>'
            b'</TREE_CONTENT></DATA></asx:values></asx:abap>')


def sess(handler) -> AdtSession:
    return AdtSession(SYS, transport=httpx.MockTransport(handler))


def test_class_info_reads_metadata_and_methods():
    def handler(request):
        if request.url.path.endswith("/objectstructure"):
            return httpx.Response(200, content=OUTLINE)
        return httpx.Response(200, content=CLASS_META)

    info = source.class_info(sess(handler), "zcl_order")
    assert info["name"] == "ZCL_ORDER"
    assert info["description"] == "Đơn hàng"
    assert info["package"] == "ZSD"
    assert info["final"] is True
    assert info["abstract"] is False
    assert info["visibility"] == "public"
    assert info["superclass"] == "ZCL_BASE"
    assert info["interfaces"] == ["ZIF_ORDER", "IF_SERIALIZABLE_OBJECT"]
    assert info["includes"] == ["definitions", "testclasses"]
    assert info["members"] == [{"name": "GET_ITEMS", "type": "CLAS/OM",
                                "visibility": "public"}]


def test_class_info_without_superclass():
    meta = CLASS_META.replace(b'<class:superClassRef adtcore:name="ZCL_BASE"/>', b"")

    def handler(request):
        if request.url.path.endswith("/objectstructure"):
            return httpx.Response(200, content=OUTLINE)
        return httpx.Response(200, content=meta)

    assert source.class_info(sess(handler), "zcl_order")["superclass"] == ""


def test_function_group_lists_modules():
    seen = {}

    def handler(request):
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        seen["url"] = str(request.url)
        return httpx.Response(200, content=fugr_nodes())

    modules = search.function_group(sess(handler), "zfg")
    assert modules[0]["name"] == "Z_GET_ORDER"
    assert modules[0]["type"] == "FUGR/FF"
    assert "parent_name=ZFG" in seen["url"]
    assert "FUGR" in seen["url"]


def test_function_group_sends_accept_sap_as_xml():
    """Cùng endpoint nodestructure với list_package — cùng ràng buộc 406."""
    def handler(request):
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        if request.headers.get("accept") != uri.AS_XML:
            return httpx.Response(406, content=b"not acceptable")
        return httpx.Response(200, content=fugr_nodes())

    assert search.function_group(sess(handler), "zfg")[0]["name"] == "Z_GET_ORDER"
