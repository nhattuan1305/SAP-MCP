import xml.etree.ElementTree as ET

import httpx
import pytest

from sap_mcp.adt import crud, devtools, enhancements
from sap_mcp.config import safety
from sap_mcp.config.registry import System
from sap_mcp.tools import format as fmt
from sap_mcp.transport.session import AdtSession

# Shapes measured on NetWeaver 7.58, names replaced by placeholders.
SPOT = b"""<?xml version="1.0" encoding="utf-8"?>
<enhs:objectData adtcore:name="ZDEMO_SPOT" adtcore:type="ENHS/XSB" adtcore:description="Demo spot"
 xmlns:enhs="http://www.sap.com/adt/enhancements/enhs" xmlns:adtcore="http://www.sap.com/adt/core">
<adtcore:packageRef adtcore:name="ZDEMO"/>
<enhs:badiDefinition enhs:name="ZDEMO_BADI" enhs:shorttext="Precheck" enhs:singleUse="false">
 <enhs:interface adtcore:uri="/sap/bc/adt/oo/interfaces/zif_demo_badi" adtcore:type="INTF/OI" adtcore:name="ZIF_DEMO_BADI"/>
 <enhs:filters><enhs:filter enhs:filterName="ACTION" enhs:filterType="C" enhs:shorttext="Action">
  <enhs:filterCheck xsi:type="enhcore:DictionaryCheck" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xmlns:enhcore="http://www.sap.com/abapsource/enhancementscore">
   <enhcore:checkObject adtcore:uri="/sap/bc/adt/ddic/dataelements/zdemo_action" adtcore:type="DTEL/DE" adtcore:name="ZDEMO_ACTION"/>
  </enhs:filterCheck></enhs:filter></enhs:filters>
</enhs:badiDefinition>
<enhs:badiDefinition enhs:name="ZDEMO_BADI_SINGLE" enhs:shorttext="Single" enhs:singleUse="true">
 <enhs:interface adtcore:uri="/sap/bc/adt/oo/interfaces/zif_demo_single" adtcore:type="INTF/OI" adtcore:name="ZIF_DEMO_SINGLE"/>
</enhs:badiDefinition>
</enhs:objectData>"""

# What SAP returns right after creating an empty implementation: the root
# binds enho and adtcore only, enhcore is bound per element.
EMPTY_ENHO = """<?xml version="1.0" encoding="utf-8"?><enho:objectData adtcore:name="ZDEMO_ENHO" adtcore:type="ENHO/XHB" xmlns:enho="http://www.sap.com/adt/enhancements/enho" xmlns:adtcore="http://www.sap.com/adt/core"><adtcore:packageRef adtcore:name="ZDEMO"/><enho:contentCommon enho:toolType="BADI_IMPL"/><enho:contentSpecific><enho:badiTechnology/></enho:contentSpecific></enho:objectData>"""


def _impl(**kw):
    args = dict(impl="ZDEMO_ENHO", text="Demo", spot="ZDEMO_SPOT", badi="ZDEMO_BADI",
                class_name="ZCL_DEMO", active=True, filters={})
    args.update(kw)
    return enhancements.implementation_element(**args)


def test_parse_spot_reads_interface_filters_and_their_ddic_check():
    spot = enhancements.parse_spot(SPOT)
    assert spot["package"] == "ZDEMO"
    badi = spot["badis"][0]
    assert (badi["name"], badi["interface"], badi["filters"]) == (
        "ZDEMO_BADI", "ZIF_DEMO_BADI", ["ACTION"])
    assert badi["filter_defs"]["ACTION"]["check"]["name"] == "ZDEMO_ACTION"
    assert spot["badis"][1]["single_use"] is True


def test_filter_check_is_well_formed_inside_sap_document():
    # Without its own xmlns:enhcore the element is unparseable in SAP's
    # document (CX_SXML_PARSE_ERROR on the PUT, measured on 7.58).
    defs = enhancements.parse_spot(SPOT)["badis"][0]["filter_defs"]
    body = enhancements.merge_implementation(
        EMPTY_ENHO, "ZDEMO_ENHO", _impl(filters={"ACTION": "Z<1>"}, filter_defs=defs))
    root = ET.fromstring(body.encode())
    impl = enhancements.parse_implementation(body.encode())["implementations"][0]
    assert impl["filters"] == ["ACTION = Z<1>"]
    checks = [e for e in root.iter() if e.tag.endswith("checkObject")]
    assert checks[0].get("{http://www.sap.com/adt/core}name") == "ZDEMO_ACTION"


def test_merge_replaces_an_implementation_of_the_same_name_and_keeps_others():
    two = enhancements.merge_implementation(EMPTY_ENHO, "ZDEMO_ENHO", _impl())
    two = enhancements.merge_implementation(two, "ZDEMO_OTHER",
                                            _impl(impl="ZDEMO_OTHER"))
    again = enhancements.merge_implementation(two, "ZDEMO_ENHO",
                                              _impl(active=False))
    impls = enhancements.parse_implementation(again.encode())["implementations"]
    assert [(i["name"], i["active"]) for i in impls] == [
        ("ZDEMO_ENHO", False), ("ZDEMO_OTHER", True)]
    assert impls[0]["class"] == "ZCL_DEMO" and impls[0]["badi"] == "ZDEMO_BADI"


def test_merge_refuses_unexpected_content():
    with pytest.raises(ValueError):
        enhancements.merge_implementation("<x/>", "ZDEMO_ENHO", _impl())


def test_names_are_checked_before_they_reach_sql():
    with pytest.raises(ValueError):
        enhancements._check("X' OR '1'='1")
    assert enhancements._check(" zdemo_badi ") == "ZDEMO_BADI"


def test_class_skeleton_implements_every_method():
    src = enhancements.class_skeleton("ZCL_DEMO", "ZIF_DEMO_BADI", ["CHECK", "RUN"])
    assert "INTERFACES zif_demo_badi." in src
    assert "METHOD zif_demo_badi~check." in src and "METHOD zif_demo_badi~run." in src


@pytest.fixture
def sap(monkeypatch):
    """Existing ENHO and class; records the PUT body."""
    seen = {}

    def handler(request):
        if request.method == "PUT":
            seen["body"] = request.content.decode()
            return httpx.Response(200)
        if "/enhsxsb/" in request.url.path:
            return httpx.Response(200, content=SPOT)
        if "/enhoxhb/" in request.url.path:
            return httpx.Response(200, content=EMPTY_ENHO.encode())
        return httpx.Response(404)

    monkeypatch.setattr(enhancements, "spot_of", lambda s, b: "ZDEMO_SPOT")
    monkeypatch.setattr(safety, "check_write", lambda *a: None)
    monkeypatch.setattr(crud, "exists", lambda *a: True)
    monkeypatch.setattr(crud, "lock_path", lambda *a: "HANDLE")
    monkeypatch.setattr(crud, "unlock_path", lambda *a: None)
    monkeypatch.setattr(devtools, "activate_refs", lambda *a: [])
    system = System.from_dict("DEV", {"url": "https://sap:44300"})
    seen["session"] = AdtSession(system, transport=httpx.MockTransport(handler))
    return seen


def test_write_implementation_puts_filter_with_ddic_check(sap):
    out = enhancements.write_implementation(
        sap["session"], "ZDEMO_ENHO", "ZDEMO_BADI", class_name="ZCL_DEMO",
        active=False, filters={"action": "ZTEST"})
    assert out.startswith("OK:") and "switched OFF" in out
    assert 'enho:filterName="ACTION"' in sap["body"]
    assert 'adtcore:name="ZDEMO_ACTION"' in sap["body"]
    ET.fromstring(sap["body"].encode())


def test_write_implementation_rejects_unknown_filter(sap):
    out = enhancements.write_implementation(
        sap["session"], "ZDEMO_ENHO", "ZDEMO_BADI", filters={"BUKRS": "1000"})
    assert out.startswith("Error:") and "its filters: ACTION" in out
    assert "body" not in sap


def test_format_lists_implementations_of_a_badi():
    spot = enhancements.parse_spot(SPOT)
    spot["badis"] = spot["badis"][:1]
    spot["implementations"] = {"rows": [{"enhancement": "ZDEMO_ENHO",
                                         "implementation": "ZDEMO_ENHO",
                                         "badi": "ZDEMO_BADI", "active": True}],
                               "total": 1}
    out = fmt.badi({"kind": "badi", **spot})
    assert "ZIF_DEMO_BADI" in out and "ZDEMO_ENHO" in out
