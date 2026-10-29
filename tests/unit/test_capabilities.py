# tests/unit/test_capabilities.py
import pytest
import httpx

from sap_mcp.config.capabilities import Capabilities, parse_discovery
from sap_mcp.config.registry import System
from sap_mcp.transport.session import AdtSession

DISCOVERY_XML = b"""<?xml version="1.0" encoding="utf-8"?>
<app:service xmlns:app="http://www.w3.org/2007/app"
             xmlns:atom="http://www.w3.org/2005/Atom">
  <app:workspace>
    <atom:title>Core</atom:title>
    <app:collection href="/sap/bc/adt/programs/programs">
      <atom:title>Programs</atom:title>
    </app:collection>
    <app:collection href="/sap/bc/adt/oo/classes"/>
    <app:collection href="/sap/bc/adt/cts/transportrequests"/>
    <app:collection href="/sap/bc/adt/abapunit/testruns"/>
  </app:workspace>
</app:service>"""

SYS = System.from_dict("DEV", {"url": "https://sap:44300", "username": "U"})


def make_session(payload=DISCOVERY_XML, status=200) -> AdtSession:
    def handler(request):
        return httpx.Response(status, content=payload)
    return AdtSession(SYS, transport=httpx.MockTransport(handler))


def test_parse_discovery_collects_collection_hrefs():
    hrefs = parse_discovery(DISCOVERY_XML)
    assert "/sap/bc/adt/oo/classes" in hrefs
    assert "/sap/bc/adt/cts/transportrequests" in hrefs
    assert len(hrefs) == 4


def test_parse_discovery_tolerates_garbage():
    assert parse_discovery(b"<html>") == set()
    assert parse_discovery(b"") == set()


def test_has_feature_true_and_false():
    caps = Capabilities()
    session = make_session()
    assert caps.has(session, "cts") is True
    assert caps.has(session, "atc") is False


def test_require_returns_none_when_present():
    assert Capabilities().require(make_session(), "abapunit") is None


def test_require_explains_missing_feature():
    msg = Capabilities().require(make_session(), "atc")
    assert msg.startswith("Error:") and "atc" in msg and "DEV" in msg


def test_unknown_feature_name_is_a_programming_error():
    msg = Capabilities().require(make_session(), "khong-co-that")
    assert "unknown feature" in msg


def test_discovery_is_fetched_once_and_cached():
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(200, content=DISCOVERY_XML)

    session = AdtSession(SYS, transport=httpx.MockTransport(handler))
    caps = Capabilities()
    caps.has(session, "cts")
    caps.has(session, "core")
    assert len(calls) == 1


def test_invalidate_forces_refetch():
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(200, content=DISCOVERY_XML)

    session = AdtSession(SYS, transport=httpx.MockTransport(handler))
    caps = Capabilities()
    caps.has(session, "cts")
    caps.invalidate("DEV")
    caps.has(session, "cts")
    assert len(calls) == 2


def test_unreachable_discovery_reports_no_features():
    caps = Capabilities()
    assert caps.collections(make_session(payload=b"", status=500)) == set()


def _flaky_session():
    """AdtSession whose handler fails the very first call, then always
    succeeds — used to prove a failed probe does not poison the cache."""
    calls = []

    def handler(request):
        calls.append(1)
        if len(calls) == 1:
            raise httpx.ConnectError("boom", request=request)
        return httpx.Response(200, content=DISCOVERY_XML)

    return AdtSession(SYS, transport=httpx.MockTransport(handler)), calls


def test_failed_discovery_is_not_cached():
    session, calls = _flaky_session()
    caps = Capabilities()

    assert caps.collections(session) == set()
    assert caps.collections(session) == parse_discovery(DISCOVERY_XML)
    assert len(calls) == 2

    session2, calls2 = _flaky_session()
    caps2 = Capabilities()

    assert caps2.has(session2, "cts") is False
    assert caps2.has(session2, "cts") is True
    assert len(calls2) == 2


def test_successful_empty_discovery_is_cached():
    calls = []
    empty_xml = b"""<?xml version="1.0" encoding="utf-8"?>
<app:service xmlns:app="http://www.w3.org/2007/app"
             xmlns:atom="http://www.w3.org/2005/Atom">
  <app:workspace>
    <atom:title>Core</atom:title>
  </app:workspace>
</app:service>"""

    def handler(request):
        calls.append(1)
        return httpx.Response(200, content=empty_xml)

    session = AdtSession(SYS, transport=httpx.MockTransport(handler))
    caps = Capabilities()

    assert caps.collections(session) == set()
    assert caps.collections(session) == set()
    assert len(calls) == 1


def test_repeated_failures_keep_retrying():
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(500, content=b"")

    session = AdtSession(SYS, transport=httpx.MockTransport(handler))
    caps = Capabilities()

    assert caps.has(session, "cts") is False
    assert caps.has(session, "cts") is False
    assert caps.has(session, "cts") is False
    assert len(calls) == 3


def test_failed_logon_is_raised_not_reported_as_missing_feature():
    from sap_mcp.transport.errors import AdtError
    caps = Capabilities()
    with pytest.raises(AdtError) as e:
        caps.require(make_session(payload=b"", status=401), "cts")
    assert e.value.status == 401
