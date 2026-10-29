# tests/unit/test_compare_clone.py
import httpx

from sap_mcp.adt import clone, compare
from sap_mcp.config.registry import System
from sap_mcp.transport.session import AdtSession

LOCK_OK = b"""<?xml version="1.0"?><asx:abap xmlns:asx="http://www.sap.com/abapxml">
<asx:values><DATA><LOCK_HANDLE>LH1</LOCK_HANDLE></DATA></asx:values></asx:abap>"""


def system(**over):
    d = {"url": "https://sap:44300", "username": "U", "allow_write": True}
    d.update(over)
    return System.from_dict("DEV", d)


def sess(handler, sys_=None) -> AdtSession:
    return AdtSession(sys_ or system(), transport=httpx.MockTransport(handler))


def test_rename_in_source_is_case_insensitive_and_word_bounded():
    src = "CLASS zcl_a DEFINITION.\n* ZCL_A và zcl_ab\nENDCLASS."
    out = clone.rename_in_source(src, "ZCL_A", "ZCL_B")
    assert "CLASS zcl_b DEFINITION." in out
    assert "ZCL_B và zcl_ab" in out


def test_compare_source_produces_unified_diff():
    def handler(request):
        if "ZCL_A" in request.url.path:
            return httpx.Response(200, text="line1\nline2\n")
        return httpx.Response(200, text="line1\nline2 sửa\n")

    out = compare.compare_source(sess(handler), "CLAS", "zcl_a", "CLAS", "zcl_b")
    assert "--- CLAS ZCL_A" in out
    assert "+++ CLAS ZCL_B" in out
    assert "-line2" in out and "+line2 sửa" in out


def test_compare_identical_sources_says_so():
    def handler(request):
        return httpx.Response(200, text="giống nhau\n")

    out = compare.compare_source(sess(handler), "CLAS", "zcl_a", "CLAS", "zcl_b")
    assert "identical" in out


def test_clone_object_creates_target_and_rewrites_references():
    written = {}
    activations = []

    def handler(request):
        path, method = request.url.path, request.method
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        if method == "GET" and path.endswith("/source/main"):
            return httpx.Response(200, text="CLASS zcl_a DEFINITION.\nENDCLASS.")
        if method == "GET" and path == "/sap/bc/adt/oo/classes/ZCL_A/includes/testclasses":
            return httpx.Response(200, text="CLASS ltc DEFINITION FOR TESTING.\n"
                                            "* NEW zcl_a( )\nENDCLASS.")
        if method == "GET" and path == "/sap/bc/adt/oo/classes/ZCL_A/includes/definitions":
            return httpx.Response(200, text='*"* use this source file for any type\n')
        if method == "GET" and "/includes/" in path:
            return httpx.Response(404)
        if method == "GET" and path == "/sap/bc/adt/oo/classes/ZCL_B":
            return httpx.Response(404)
        if method == "POST" and path == "/sap/bc/adt/oo/classes":
            return httpx.Response(201)
        if method == "POST" and path.endswith("/checkruns"):
            return httpx.Response(200, content=b"<empty/>")
        if method == "POST" and "UNLOCK" in str(request.url.query):
            return httpx.Response(200)
        if method == "POST" and "LOCK" in str(request.url.query):
            return httpx.Response(200, content=LOCK_OK)
        if method == "POST" and path.endswith("/activation"):
            activations.append(path)
            return httpx.Response(200)
        if method == "PUT":
            written[path] = request.content.decode()
            return httpx.Response(200)
        return httpx.Response(200, content=b"""<?xml version="1.0"?>
<class:abapClass xmlns:class="http://www.sap.com/adt/oo/classes"
    xmlns:adtcore="http://www.sap.com/adt/core">
  <adtcore:packageRef adtcore:name="$TMP"/></class:abapClass>""")

    out = clone.clone_object(sess(handler), "CLAS", "zcl_a", "zcl_b",
                             package="$TMP")
    assert out.startswith("OK"), out
    base = "/sap/bc/adt/oo/classes/ZCL_B"
    # main + testclasses copied; template-only and missing includes skipped
    assert set(written) == {f"{base}/source/main", f"{base}/includes/testclasses"}
    for body in written.values():
        assert "zcl_b" in body.lower() and "zcl_a" not in body.lower()
    assert len(activations) == 1


def test_clone_refuses_when_target_exists():
    def handler(request):
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        return httpx.Response(200, content=b"<x/>")

    out = clone.clone_object(sess(handler), "CLAS", "zcl_a", "zcl_b",
                             package="$TMP")
    assert out.startswith("Error:") and "already exists" in out


def test_clone_blocked_without_allow_write():
    def handler(request):
        return httpx.Response(200, text="src")

    out = clone.clone_object(sess(handler, system(allow_write=False)),
                             "CLAS", "zcl_a", "zcl_b", package="$TMP")
    assert "allow_write" in out
