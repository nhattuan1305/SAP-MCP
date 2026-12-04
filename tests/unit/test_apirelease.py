import httpx
import pytest

from sap_mcp.adt import apirelease
from sap_mcp.config.registry import System
from sap_mcp.tools import format as fmt
from sap_mcp.transport.session import AdtSession

# Shape measured on NetWeaver 7.58; behaviour flags trimmed.
DEPRECATED = b"""<?xml version="1.0" encoding="utf-8"?>
<ars:apiRelease xmlns:ars="http://www.sap.com/adt/ars" xmlns:adtcore="http://www.sap.com/adt/core">
<ars:releasableObject adtcore:uri="/sap/bc/adt/oo/classes/cl_aunit_assert" adtcore:type="CLAS/OC" adtcore:name="CL_AUNIT_ASSERT"/>
<ars:behaviour ars:create="false"><ars:c1Release ars:create="false"/></ars:behaviour>
<ars:c1Release ars:contract="C1" ars:useInKeyUserApps="false" ars:useInSAPCloudPlatform="true" ars:comment="" adtcore:changedAt="2022-12-13T17:00:00Z">
 <ars:status ars:state="DEPRECATED" ars:stateDescription="Deprecated"/>
 <ars:successors><ars:successor adtcore:uri="/sap/bc/adt/oo/classes/cl_abap_unit_assert" adtcore:type="CLAS/OC" adtcore:name="CL_ABAP_UNIT_ASSERT"/></ars:successors>
 <ars:successorConceptName/>
 <ars:stateTransitions><ars:status ars:state="RELEASED"/></ars:stateTransitions>
</ars:c1Release>
</ars:apiRelease>"""

NOT_RELEASED = b"""<?xml version="1.0" encoding="utf-8"?>
<ars:apiRelease xmlns:ars="http://www.sap.com/adt/ars" xmlns:adtcore="http://www.sap.com/adt/core">
<ars:releasableObject adtcore:uri="/sap/bc/adt/ddic/tables/mara" adtcore:type="TABL/DT" adtcore:name="MARA"/>
<ars:c1Release ars:contract="C1" ars:useInKeyUserApps="false" ars:useInSAPCloudPlatform="false">
 <ars:status ars:state="NOT_TO_BE_RELEASED" ars:stateDescription="Not to Be Released"/>
 <ars:successors><ars:successor adtcore:uri="/sap/bc/adt/ddic/ddl/sources/i_product" adtcore:type="DDLS/DF" adtcore:name="I_PRODUCT"/></ars:successors>
</ars:c1Release>
</ars:apiRelease>"""


def test_parse_release_reads_contract_state_and_successor():
    r = apirelease.parse_release(DEPRECATED)
    assert r["object"]["name"] == "CL_AUNIT_ASSERT"
    # The <ars:behaviour> block also holds c1Release, without a contract: skip it.
    assert len(r["contracts"]) == 1
    c1 = r["contracts"][0]
    assert (c1["contract"], c1["state"]) == ("C1", "DEPRECATED")
    assert c1["cloud_development"] and not c1["key_user_apps"]
    assert c1["successors"][0]["name"] == "CL_ABAP_UNIT_ASSERT"


def test_verdict_for_deprecated_and_not_released():
    dep = apirelease.verdict(apirelease.parse_release(DEPRECATED))
    assert "Deprecated" in dep[0] and "CLAS CL_ABAP_UNIT_ASSERT" in dep[0]
    nr = apirelease.verdict(apirelease.parse_release(NOT_RELEASED))
    assert nr[0].startswith("Not released") and "DDLS I_PRODUCT" in nr[1]


def test_object_uri_accepts_search_uri_with_fragment():
    assert apirelease.object_uri(
        "", "", uri="/sap/bc/adt/ddic/ddl/sources/i_product/source/main#name=x"
    ) == "/sap/bc/adt/ddic/ddl/sources/i_product"
    assert apirelease.object_uri("TABL", "mara") == "/sap/bc/adt/ddic/tables/MARA"
    with pytest.raises(ValueError):
        apirelease.object_uri("", "", uri="http://evil/x")


def test_release_state_requests_the_encoded_object_uri():
    seen = []

    def handler(request):
        seen.append(request.url.raw_path.decode())
        if "/apireleases/" in request.url.path:
            return httpx.Response(200, content=NOT_RELEASED)
        return httpx.Response(200, content=b'<tabl xmlns:adtcore="http://www.sap.com/adt/core" '
                                           b'adtcore:abapLanguageVersion="standard"/>')

    system = System.from_dict("DEV", {"url": "https://sap:44300"})
    s = AdtSession(system, transport=httpx.MockTransport(handler))
    r = apirelease.release_state(s, "TABL", "MARA")
    assert seen[0].startswith("/sap/bc/adt/apireleases/%2Fsap%2Fbc%2Fadt%2Fddic%2Ftables%2FMARA?")
    assert r["language_version"] == "standard"
    out = fmt.api_release(r)
    assert "TABL MARA (ABAP language version: standard)" in out
    assert "successor: DDLS I_PRODUCT" in out


def test_function_module_is_labelled_func():
    assert apirelease.type_code("FUGR/FF") == "FUNC"
    assert apirelease.type_code("CLAS/OC") == "CLAS"


TWO_CONTRACTS_SAME_SUCCESSOR = NOT_RELEASED.replace(
    b"</ars:apiRelease>",
    b"""<ars:c0Release ars:contract="C0" ars:useInKeyUserApps="false" ars:useInSAPCloudPlatform="false">
 <ars:status ars:state="NOT_RELEASED" ars:stateDescription="Not Released"/>
 <ars:successors><ars:successor adtcore:uri="/sap/bc/adt/ddic/ddl/sources/i_product" adtcore:type="DDLS/DF" adtcore:name="I_PRODUCT"/></ars:successors>
</ars:c0Release></ars:apiRelease>""")


def test_successor_named_by_two_contracts_is_listed_once():
    lines = apirelease.verdict(apirelease.parse_release(TWO_CONTRACTS_SAME_SUCCESSOR))
    assert lines[1] == "Successor: DDLS I_PRODUCT"


def test_missing_object_is_reported_not_found():
    def handler(request):
        if "/apireleases/" in request.url.path:
            return httpx.Response(200, content=b'<ars:apiRelease xmlns:ars="http://www.sap.com/adt/ars"/>')
        return httpx.Response(404)

    s = AdtSession(System.from_dict("DEV", {"url": "https://sap:44300"}),
                   transport=httpx.MockTransport(handler))
    with pytest.raises(ValueError, match="TABL ZZ_NO_SUCH_TABLE not found"):
        apirelease.release_state(s, "TABL", "zz_no_such_table")
