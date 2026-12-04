"""QuickFix, CDS dependencies/annotations, FindUser, ReadFeed, SetSQLTrace, RunHttp.

Payload shapes come from ADT-MCP, which ran them on real systems; these tests
pin the request each call sends and the parsing, not SAP's behaviour.
"""
import dataclasses
import urllib.parse

import httpx
import pytest

from sap_mcp.adt import cds, diagnostics as diag, execute, feeds, quickfix, users
from sap_mcp.config.registry import System
from sap_mcp.tools import format as fmt
from sap_mcp.transport.session import AdtSession

SYS = System.from_dict("DEV", {"url": "https://sap:44300", "username": "devuser",
                               "client": "200"})


def sess(handler, system=SYS) -> AdtSession:
    return AdtSession(system, transport=httpx.MockTransport(handler))


# --- CDS ---

GRAPH = b"""<?xml version="1.0" encoding="utf-8"?>
<adtcore:elementInfo xmlns:adtcore="http://www.sap.com/adt/core" adtcore:name="ZDEMO_I_ITEM">
 <adtcore:properties><adtcore:entry adtcore:key="ENTITY_NAME">ZDEMO_I_ITEM</adtcore:entry>
  <adtcore:entry adtcore:key="TYPE">DDLS</adtcore:entry><adtcore:entry adtcore:key="HAS_DCL">X</adtcore:entry></adtcore:properties>
 <adtcore:elementInfo adtcore:name="A"><adtcore:properties>
  <adtcore:entry adtcore:key="ENTITY_NAME">ZDEMO_TABLE</adtcore:entry>
  <adtcore:entry adtcore:key="TYPE">TABL</adtcore:entry>
  <adtcore:entry adtcore:key="RELATION">FROM</adtcore:entry></adtcore:properties></adtcore:elementInfo>
 <adtcore:elementInfo adtcore:name="B"><adtcore:properties>
  <adtcore:entry adtcore:key="TYPE">RELATED_OBJECTS_TREE</adtcore:entry></adtcore:properties></adtcore:elementInfo>
</adtcore:elementInfo>"""


def test_dependency_tree_requests_by_name_and_drops_related_objects():
    seen = []

    def handler(request):
        seen.append(request.url)
        return httpx.Response(200, content=GRAPH)

    tree = cds.dependency_tree(sess(handler), "zdemo_i_item")
    assert seen[-1].params["ddlsourceName"] == "ZDEMO_I_ITEM"
    assert [c["name"] for c in tree["children"]] == ["ZDEMO_TABLE"]
    assert fmt.cds_dependencies(tree).splitlines() == [
        "ZDEMO_I_ITEM (DDLS) [DCL]", "  FROM ZDEMO_TABLE (TABL)"]


def test_dependency_tree_of_a_missing_view_says_not_found():
    def handler(request):
        if "graphdata" in request.url.path:
            return httpx.Response(400, text="Dependencies can only be calculated for CDS views")
        return httpx.Response(404)

    with pytest.raises(ValueError, match="ZZ_NO_SUCH_CDS not found"):
        cds.dependency_tree(sess(handler), "zz_no_such_cds")


CHAIN = b"""<?xml version="1.0" encoding="utf-8"?>
<adtcore:elementInfo xmlns:adtcore="http://www.sap.com/adt/core">
 <adtcore:elementInfo adtcore:name="EndUserText.label"><adtcore:properties>
  <adtcore:entry adtcore:key="ANNOTATION_VALUE">Net amount</adtcore:entry>
  <adtcore:entry adtcore:key="SOURCE_TYPE">DDLX/EX</adtcore:entry>
  <adtcore:entry adtcore:key="SOURCE_NAME">ZDEMO_C_ITEM</adtcore:entry>
  <adtcore:entry adtcore:key="IS_ACTIVE">X</adtcore:entry></adtcore:properties></adtcore:elementInfo>
 <adtcore:elementInfo adtcore:name="EndUserText.label"><adtcore:properties>
  <adtcore:entry adtcore:key="ANNOTATION_VALUE">Amount</adtcore:entry>
  <adtcore:entry adtcore:key="SOURCE_TYPE">DTEL/DE</adtcore:entry>
  <adtcore:entry adtcore:key="SOURCE_NAME">ZDEMO_AMOUNT</adtcore:entry>
  <adtcore:entry adtcore:key="IS_ACTIVE"></adtcore:entry></adtcore:properties></adtcore:elementInfo>
</adtcore:elementInfo>"""


def test_annotation_chain_separates_overridden_values():
    seen = []

    def handler(request):
        seen.append(request.url.params)
        return httpx.Response(200, content=CHAIN)

    items = cds.annotation_chain(sess(handler), "zdemo_c_item", "Amount")
    assert (seen[0]["entity"], seen[0]["element"]) == ("ZDEMO_C_ITEM", "Amount")
    out = fmt.annotation_chain(items, "ZDEMO_C_ITEM.Amount", "Amount")
    assert "EndUserText.label = Net amount   [DDLX ZDEMO_C_ITEM]" in out
    assert out.index("Overridden") < out.index("[DTEL ZDEMO_AMOUNT]")


# --- QuickFix ---

PROPOSALS = b"""<?xml version="1.0" encoding="utf-8"?>
<qf:evaluationResults xmlns:qf="http://www.sap.com/adt/quickfixes" xmlns:adtcore="http://www.sap.com/adt/core">
 <evaluationResult><adtcore:objectReference adtcore:uri="/sap/bc/adt/quickfixes/proposals/p1"
   adtcore:type="declare_local_variable" adtcore:name="Declare local variable lv_x"
   adtcore:description="&lt;p&gt;Adds DATA&lt;/p&gt;"/>
  <userContent>name=lv_x</userContent></evaluationResult>
</qf:evaluationResults>"""

DELTAS = b"""<?xml version="1.0" encoding="utf-8"?>
<qf:proposalResult xmlns:qf="http://www.sap.com/adt/quickfixes" xmlns:adtcore="http://www.sap.com/adt/core">
 <deltas><unit><content>  DATA lv_x TYPE i.
</content><adtcore:objectReference adtcore:uri="/sap/bc/adt/programs/programs/zdemo_report/source/main#start=2,0"/></unit></deltas>
</qf:proposalResult>"""


def test_apply_deltas_inserts_and_replaces_from_the_end():
    text = "a\nbcd\ne"
    out = quickfix.apply_deltas(text, [
        {"start": (2, 1), "end": (2, 2), "content": "X"},
        {"start": (1, 0), "end": None, "content": ">"}])
    assert out == ">a\nbXd\ne"
    with pytest.raises(ValueError):
        quickfix.apply_deltas(text, [{"start": (9, 0), "end": None, "content": ""}])


def test_quick_fix_lists_then_applies_without_query_string():
    src = "REPORT zdemo_report.\nlv_x = 1.\n"
    calls = []

    def handler(request):
        calls.append(request)
        path = request.url.path
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        if path.endswith("/quickfixes/evaluation"):
            return httpx.Response(200, content=PROPOSALS)
        if path.endswith("/proposals/p1"):
            return httpx.Response(200, content=DELTAS)
        if path.endswith("/source/main") and request.method == "GET":
            return httpx.Response(200, text=src)
        if request.url.params.get("_action") == "LOCK":
            return httpx.Response(200, content=b"<asx:abap xmlns:asx='x'><asx:values><DATA>"
                                               b"<LOCK_HANDLE>H</LOCK_HANDLE></DATA></asx:values></asx:abap>")
        if "/activation" in path:
            return httpx.Response(200, content=b"")
        if path.lower().endswith("/zdemo_report") and request.method == "GET":
            return httpx.Response(200, content=b'<p xmlns:adtcore="http://www.sap.com/adt/core">'
                                               b'<adtcore:packageRef adtcore:name="$TMP"/></p>')
        return httpx.Response(200)

    system = dataclasses.replace(SYS, allow_write=True)
    found = quickfix.proposals(sess(handler, system), "PROG", "ZDEMO_REPORT", 2, column=1)[2]
    assert found[0]["name"] == "Declare local variable lv_x"
    assert found[0]["description"] == "Adds DATA"
    ev = next(c for c in calls if c.url.path.endswith("/evaluation"))
    assert urllib.parse.unquote(ev.url.params["uri"]).endswith("/source/main#start=2,1")

    calls.clear()
    out = quickfix.apply(sess(handler, system), "PROG", "ZDEMO_REPORT", 2, 1, column=1)
    assert out.startswith("OK: applied 'Declare local variable lv_x'"), out
    proposal = next(c for c in calls if c.url.path.endswith("/proposals/p1"))
    # A query string makes the proposal handler dump: client goes as a header.
    assert proposal.url.query == b"" and proposal.headers["sap-client"] == "200"
    assert b"source/main#start=2,1" in proposal.content and b"name=lv_x" in proposal.content
    put = next(c for c in calls if c.method == "PUT")
    assert put.content.decode() == "REPORT zdemo_report.\n  DATA lv_x TYPE i.\nlv_x = 1.\n"


def test_quick_fix_apply_needs_allow_write():
    out = quickfix.apply(sess(lambda r: httpx.Response(500)), "PROG", "ZDEMO_REPORT", 2, 1)
    assert out.startswith("Error") and "allow_write" in out


# --- FindUser ---

USERS = b"""<?xml version="1.0" encoding="utf-8"?>
<atom:feed xmlns:atom="http://www.w3.org/2005/Atom">
 <atom:entry><atom:id>DEVUSER</atom:id><atom:title>Tr\xe1\xba\xa7n H\xc3\xb2a</atom:title></atom:entry>
 <atom:entry><atom:id>OTHER</atom:id><atom:title>Someone Else</atom:title></atom:entry>
</atom:feed>"""


def test_find_users_matches_name_without_accents():
    hits, total = users.find_users(sess(lambda r: httpx.Response(200, content=USERS)), "hoa")
    assert hits == [("DEVUSER", "Trần Hòa")] and total == 2
    assert "DEVUSER" in fmt.users(hits, total, "hoa", 20)


# --- ReadFeed ---

CATALOG = b"""<?xml version="1.0" encoding="utf-8"?>
<atom:feed xmlns:atom="http://www.w3.org/2005/Atom">
 <atom:entry><atom:title>SAP Gateway Error Log</atom:title>
  <atom:link href="/sap/bc/adt/gw/errorlog?max=50"/></atom:entry>
</atom:feed>"""

ENTRIES = b"""<?xml version="1.0" encoding="utf-8"?>
<atom:feed xmlns:atom="http://www.w3.org/2005/Atom">
 <atom:entry><atom:title>ZDEMO_SRV: Resource not found</atom:title>
  <atom:updated>2026-01-15T09:12:03Z</atom:updated>
  <atom:author><atom:name>DEVUSER</atom:name></atom:author>
  <atom:summary>&lt;p&gt;Entity Items not found&lt;/p&gt;</atom:summary></atom:entry>
</atom:feed>"""


def test_feed_found_by_alias_and_its_query_kept():
    seen = []

    def handler(request):
        seen.append(request.url)
        return httpx.Response(200, content=CATALOG if request.url.path.endswith("/feeds")
                              else ENTRIES)

    s = sess(handler)
    match = feeds.find(feeds.catalog(s), "gateway_log")
    rows = feeds.entries(s, match["href"])
    assert seen[1].params["max"] == "50" and seen[1].params["sap-client"] == "200"
    out = fmt.feed_entries(match["title"], rows, 10, 0, diag.html_to_text)
    assert "DEVUSER" in out and "Entity Items not found" in out
    with pytest.raises(ValueError):
        feeds.entries(s, "https://evil/x")


# --- SetSQLTrace ---

STATE = b"""<?xml version="1.0" encoding="utf-8"?>
<ts:traceStates xmlns:ts="http://www.sap.com/adt/perf/trace/state"><ts:traceStateInstance>
<ts:instance>DEV_00</ts:instance><ts:isLocal>true</ts:isLocal>
<ts:sqlOn>false</ts:sqlOn><ts:traceUser/></ts:traceStateInstance></ts:traceStates>"""


def test_set_sql_trace_puts_the_state_back_with_flag_and_user():
    puts = []

    def handler(request):
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        if request.method == "PUT":
            puts.append(request.content.decode())
        return httpx.Response(200, content=STATE)

    diag.set_sql_trace(sess(handler), True)
    assert "<ts:sqlOn>true</ts:sqlOn>" in puts[0]
    assert "<ts:traceUser>DEVUSER</ts:traceUser>" in puts[0]
    diag.set_sql_trace(sess(handler), False)
    assert "<ts:sqlOn>false</ts:sqlOn><ts:traceUser></ts:traceUser>" in puts[1]


# --- RunHttp ---

def test_run_http_keeps_query_and_fetches_token_at_service_root():
    calls = []

    def handler(request):
        calls.append(request)
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "SVC"})
        return httpx.Response(201, headers={"content-type": "application/json"},
                              text='{"ok":true}')

    s = sess(handler)
    out = execute.run_http(s, "post", "/sap/opu/odata/sap/ZDEMO_SRV/Items?$format=json",
                           body="{}", content_type="application/json",
                           headers={"If-Match": "*"})
    assert out == 'HTTP 201 application/json\n{"ok":true}'
    probe = next(c for c in calls if c.url.path == "/sap/opu/odata/sap/ZDEMO_SRV/")
    assert probe.method == "GET"
    post = calls[-1]
    assert post.url.params["$format"] == "json" and post.url.params["sap-client"] == "200"
    assert post.headers["x-csrf-token"] == "SVC" and post.headers["if-match"] == "*"


def test_run_http_refuses_unsafe_input():
    s = sess(lambda r: httpx.Response(200))
    for kwargs in ({"path": "https://evil/x"}, {"path": "//evil/x"},
                   {"path": "/x", "headers": {"Cookie": "a"}}, {"path": "/x", "method": "TRACE"}):
        args = {"method": "GET", **kwargs}
        with pytest.raises(ValueError):
            execute.run_http(s, args.pop("method"), args.pop("path"), **args)
    rfc = dataclasses.replace(SYS, rfc_sysnr="00", rfc_library="x.dll")
    with pytest.raises(ValueError, match="RFC"):
        execute.run_http(AdtSession(rfc, transport=httpx.MockTransport(
            lambda r: httpx.Response(200))), "GET", "/x")


def test_run_http_cuts_long_bodies():
    s = sess(lambda r: httpx.Response(200, headers={"content-type": "text/plain"},
                                      text="x" * 50))
    assert "cut at 10 of 50" in execute.run_http(s, "GET", "/x", max_chars=10)


def test_contract_violations_alias_matches_either_title_prefix():
    for title in ("ABAP Contract Check Violations", "RAP Contract Check Violations"):
        catalog = [{"title": title, "href": "/sap/bc/adt/x", "summary": ""}]
        assert feeds.find(catalog, "contract_violations") is catalog[0]
        assert "(alias: contract_violations)" in fmt.feed_catalog(catalog, feeds.alias_of)


def test_structured_feed_pages_get_no_menu_snippet():
    rows = [{"title": "Dump X", "author": "DEVUSER", "date": "2026-01-15T09:00:00Z",
             "summary": "<a>Show in Runtime Error Viewer</a><h3>What happened?</h3><p>x</p>"}]
    out = fmt.feed_entries("ABAP Runtime Errors", rows, 10, 0, diag.html_to_text)
    assert "Runtime Error Viewer" not in out and "Dump X" in out


def test_sql_trace_switched_on_everywhere_is_not_reported_as_someone_else():
    state = {"instance": "DEV_00", "types": {"sqlOn": True}, "filter": {},
             "others_on": ["DEV_01: sqlOn"]}
    out = fmt.sql_trace_state(state, switched=True)
    assert "also switched on, application server DEV_01" in out
    assert "SetSQLTrace(on=False)" in out
    assert "other application server" in fmt.sql_trace_state(state)
