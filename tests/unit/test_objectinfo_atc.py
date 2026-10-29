# tests/unit/test_objectinfo_atc.py
"""Parsers of the endpoints behind GetObjectInfo, GetTypeHierarchy, RunATC
and the where-used snippets. Payloads trimmed from real NW 758 answers."""
import httpx

from sap_mcp.adt import atc, navigate, objectinfo
from sap_mcp.config.registry import System
from sap_mcp.tools import format as fmt
from sap_mcp.transport.session import AdtSession


def sess(answer):
    def handler(request):
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        return httpx.Response(200, content=answer(request))
    return AdtSession(System.from_dict("DEV", {"url": "https://sap:44300"}),
                      transport=httpx.MockTransport(handler))


def test_transports_and_versions():
    tr = (b'<tpr:transportProperties xmlns:tpr="http://www.sap.com/adt/ris/'
          b'transportProperties"><tpr:transport number="S4HK902955" '
          b'description="test" owner="NHATPD" status="D" '
          b'changedAt="2025-07-24T10:34:28Z"/></tpr:transportProperties>')
    feed = (b'<atom:feed xmlns:atom="http://www.w3.org/2005/Atom"><atom:entry>'
            b'<atom:author><atom:name>YLN</atom:name></atom:author>'
            b'<atom:content type="text/plain" src="/x/versions/1/00000/content"/>'
            b'<atom:id>00000</atom:id><atom:updated>2026-10-23T15:13:08Z'
            b'</atom:updated></atom:entry></atom:feed>')
    s = sess(lambda r: tr if "transports" in r.url.path else feed)
    t = objectinfo.transports(s, "CLAS", "zcl_a")
    v = objectinfo.versions(s, "CLAS", "zcl_a")
    assert t[0]["number"] == "S4HK902955" and t[0]["status"] == "D"
    assert v[0] == {"id": "00000", "author": "YLN", "date": "2026-10-23T15:13:08Z",
                    "content": "/x/versions/1/00000/content", "title": ""}
    out = fmt.object_info("zcl_a", "ZPKG", t, v)
    assert "S4HK902955  D" in out and "[/x/versions/1/00000/content]" in out


def test_versions_path_per_type():
    assert objectinfo.versions_path("CLAS", "zcl_a").endswith(
        "/oo/classes/ZCL_A/includes/main/versions")
    assert objectinfo.versions_path("DDLS", "zc_x").endswith("/zc_x/versions") \
        or objectinfo.versions_path("DDLS", "zc_x").lower().endswith("/zc_x/versions")
    assert objectinfo.versions_path("PROG", "zp").lower().endswith(
        "/programs/programs/zp/source/main/versions")


def test_type_hierarchy_is_indented_by_parent():
    h = {"name": "CL_A", "direction": "sub", "entries": [
        {"name": "CL_A", "type": "CLAS/OC", "uri": "a", "parent": "",
         "description": "", "abstract": True, "final": False},
        {"name": "CL_B", "type": "CLAS/OC", "uri": "b", "parent": "a",
         "description": "", "abstract": False, "final": False},
        {"name": "CL_C", "type": "CLAS/OC", "uri": "c", "parent": "b",
         "description": "", "abstract": False, "final": True}]}
    lines = fmt.type_hierarchy(h).splitlines()
    assert lines[1].startswith("CLAS/OC  CL_A [abstract]")
    assert lines[2].startswith("  CLAS/OC  CL_B")
    assert lines[3].startswith("    CLAS/OC  CL_C [final]")


def test_atc_location_labels():
    assert atc._where("/sap/bc/adt/oo/classes/zcl_a/includes/testclasses"
                      "#start=13,0", "ZCL_A") == "ZCL_A[testclasses]:13"
    assert atc._where("/sap/bc/adt/oo/classes/zcl_a/source/main#type=CLAS%2FOM;"
                      "name=IF_X%7eMAIN;start=8", "ZCL_A") == \
        "ZCL_A[method IF_X~MAIN]:8"
    assert atc._where("/sap/bc/adt/programs/programs/zp/source/main#start=2,0",
                      "ZP") == "ZP:2"


def test_usage_snippets_map_identifier_to_lines():
    body = ('<u:usageSnippetResult xmlns:u="http://www.sap.com/adt/ris/'
            'usageReferences"><u:codeSnippetObjects><u:codeSnippetObject>'
            '<objectIdentifier>ID1</objectIdentifier><u:codeSnippets>'
            '<u:codeSnippet uri="/x/source/main#start=228,19;end=228,33">'
            "<content>    CALL FUNCTION 'RFC_READ_TABLE'</content>"
            '</u:codeSnippet></u:codeSnippets></u:codeSnippetObject>'
            '</u:codeSnippetObjects></u:usageSnippetResult>').encode()
    sent = {}

    def answer(request):
        sent["body"] = request.content.decode()
        return body

    got = navigate.usage_snippets(sess(answer), ["ID1", ""])
    assert got == {"ID1": [(228, "CALL FUNCTION 'RFC_READ_TABLE'")]}
    assert sent["body"].count("objectIdentifier optional") == 1
    out = fmt.references({"usages": [{"name": "Z_FM", "container": "ZFG",
                                      "container_type": "FUGR/F",
                                      "ident": "ID1"}], "total": 1, "nodes": 2},
                         snippets=got)
    assert "228: CALL FUNCTION 'RFC_READ_TABLE'" in out


def test_versions_path_of_types_without_source():
    assert objectinfo.versions_path("DTEL", "zde").endswith(
        "/ddic/dataelements/ZDE/versions")
    assert objectinfo.versions_path("DOMA", "zdo").endswith(
        "/ddic/domains/ZDO/versions")


def test_view_without_version_history_is_not_an_error():
    def handler(request):
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        return httpx.Response(404, text="No suitable resource found")
    s = AdtSession(System.from_dict("DEV", {"url": "https://sap:44300"}),
                   transport=httpx.MockTransport(handler))
    assert objectinfo.versions(s, "VIEW", "v_t001") is None
    assert "not available" in fmt.object_info("V_T001", "SX", [], None)


def test_transports_add_released_requests_from_e071():
    open_tr = (b'<tpr:transportProperties xmlns:tpr="http://www.sap.com/adt/ris/'
               b'transportProperties"><tpr:transport number="S4HK1" '
               b'description="open" owner="ME" status="D" changedAt="2025-01-01"/>'
               b'</tpr:transportProperties>')
    cols = ["TRKORR", "TRSTATUS", "AS4USER", "AS4DATE", "AS4TEXT"]
    rows = [["S4HK1", "D", "ME", "20250101", "open"],
            ["S4HK0", "R", "OLD", "20200507", "released"],
            ["S4HK0", "R", "OLD", "20200507", "released"]]
    preview = ('<dp:tableData xmlns:dp="http://www.sap.com/adt/dataPreview">'
               + "".join(f'<dp:columns><dp:metadata dp:name="{c}"/><dp:dataSet>'
                         + "".join(f"<dp:data>{r[i]}</dp:data>" for r in rows)
                         + "</dp:dataSet></dp:columns>"
                         for i, c in enumerate(cols))
               + "</dp:tableData>").encode()
    sent = []

    def answer(request):
        if "transports" in request.url.path:
            return open_tr
        sent.append(request.content.decode())
        return preview

    t = objectinfo.transports(sess(answer), "STRU", "zstr")
    assert [x["number"] for x in t] == ["S4HK1", "S4HK0"]
    assert t[1] == {"number": "S4HK0", "description": "released", "owner": "OLD",
                    "status": "R", "changed": "2020-05-07"}
    assert "e071~object = 'TABL'" in sent[0] and "'ZSTR'" in sent[0]


def test_type_hierarchy_is_capped_and_states_the_total():
    entries = [{"name": f"CL_{i}", "type": "CLAS/OC", "uri": str(i), "parent": "",
                "description": "", "abstract": False, "final": False}
               for i in range(120)]
    out = fmt.type_hierarchy({"name": "CL_X", "direction": "sub",
                              "entries": entries}, 50)
    assert len(out.splitlines()) == 52
    assert "120 entries" in out.splitlines()[0]
    assert "showing 50 of 120" in out


def test_interface_info_and_structure():
    meta = (b'<intf:abapInterface xmlns:intf="http://www.sap.com/adt/oo/interfaces"'
            b' xmlns:adtcore="http://www.sap.com/adt/core" adtcore:name="IF_X"'
            b' adtcore:description="Run me"><adtcore:packageRef adtcore:name="SEO"/>'
            b'</intf:abapInterface>')
    outline = (b'<a:objectStructureElement xmlns:a="http://www.sap.com/adt/abapsource"'
               b' xmlns:adtcore="http://www.sap.com/adt/core" adtcore:name="IF_X"'
               b' adtcore:type="INTF/OI"><a:objectStructureElement adtcore:type="INTF/IO"'
               b' adtcore:name="MAIN" visibility="public"/></a:objectStructureElement>')
    s = sess(lambda r: outline if r.url.path.endswith("/objectstructure") else meta)
    info = objectinfo.interface_info(s, "if_x")
    assert info["package"] == "SEO" and info["description"] == "Run me"
    assert info["members"] == [{"name": "MAIN", "type": "INTF/IO",
                                "visibility": "public"}]
    assert "IF_X (interface)" in fmt.class_info(info)
