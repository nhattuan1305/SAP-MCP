# tests/unit/test_ddicwrite.py
import xml.etree.ElementTree as ET

import httpx
import pytest

from sap_mcp.adt import ddicwrite
from sap_mcp.config.registry import System
from sap_mcp.transport.session import AdtSession

LOCK_OK = b"""<?xml version="1.0"?><asx:abap xmlns:asx="http://www.sap.com/abapxml">
<asx:values><DATA><LOCK_HANDLE>LH1</LOCK_HANDLE></DATA></asx:values></asx:abap>"""

DOMA_META = b"""<?xml version="1.0"?>
<doma:domain xmlns:doma="http://www.sap.com/dictionary/domain"
  xmlns:adtcore="http://www.sap.com/adt/core" adtcore:masterLanguage="DE">
  <adtcore:packageRef adtcore:name="ZPKG"/>
</doma:domain>"""

ACT_ERR = (b'<chkl:messages xmlns:chkl="http://www.sap.com/abapxml/checklist">'
           b'<msg type="E" line="1"><shortText><txt>No active domain ZNONE'
           b'</txt></shortText></msg></chkl:messages>')

DOMA_CT = "application/vnd.sap.adt.domains.v2+xml"
DOMA_NS = "{http://www.sap.com/dictionary/domain}"
DTEL_NS = "{http://www.sap.com/adt/dictionary/dataelements}"


def system(**over):
    d = {"url": "https://sap:44300", "username": "U", "allow_write": True}
    d.update(over)
    return System.from_dict("DEV", d)


class Fake:
    def __init__(self, exists=True, activation=b""):
        self.exists = exists
        self.activation = activation
        self.calls = []
        self.put = None

    def __call__(self, request):
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        method, path, query = (request.method, request.url.path,
                               str(request.url.query))
        if method == "GET":
            self.calls.append("GET")
            if not self.exists:
                return httpx.Response(404)
            return httpx.Response(200, content=DOMA_META)
        if method == "POST" and "_action=UNLOCK" in query:
            self.calls.append("UNLOCK")
            return httpx.Response(200)
        if method == "POST" and "_action=LOCK" in query:
            self.calls.append("LOCK")
            return httpx.Response(200, content=LOCK_OK)
        if method == "POST" and path.endswith("/activation"):
            self.calls.append("ACTIVATE")
            return httpx.Response(200, content=self.activation)
        if method == "POST":
            self.calls.append(f"CREATE {request.headers['accept']}")
            self.exists = True
            return httpx.Response(201)
        if method == "PUT":
            self.calls.append("PUT")
            self.put = request
            return httpx.Response(200)
        return httpx.Response(500)


def sess(fake, sys_=None):
    return AdtSession(sys_ or system(), transport=httpx.MockTransport(fake))


def test_domain_xml_shape():
    root = ET.fromstring(ddicwrite.domain_xml(
        "zdo_x", "Status", "$tmp", "char", 2, fixed_values={"A": "Act & go"},
        lowercase=True))
    assert root.attrib["{http://www.sap.com/adt/core}name"] == "ZDO_X"
    assert root.attrib["{http://www.sap.com/adt/core}masterLanguage"] == "EN"
    assert root.find(f".//{DOMA_NS}datatype").text == "CHAR"
    assert root.find(f".//{DOMA_NS}lowercase").text == "true"
    fixed = root.find(f".//{DOMA_NS}fixValue")
    assert fixed.find(f"{DOMA_NS}position").text == "0001"
    assert fixed.find(f"{DOMA_NS}low").text == "A"
    assert fixed.find(f"{DOMA_NS}text").text == "Act & go"


def test_data_element_xml_domain_and_labels():
    root = ET.fromstring(ddicwrite.data_element_xml(
        "zde_x", "A long description of it", "$tmp", domain="zdo_x",
        labels={"short": "Stat"}))
    assert root.find(f".//{DTEL_NS}typeKind").text == "domain"
    assert root.find(f".//{DTEL_NS}typeName").text == "ZDO_X"
    assert root.find(f".//{DTEL_NS}shortFieldLabel").text == "Stat"
    assert root.find(f".//{DTEL_NS}mediumFieldLabel").text == "A long description o"


def test_data_element_xml_predefined_type():
    root = ET.fromstring(ddicwrite.data_element_xml(
        "zde_x", "d", "$tmp", data_type="char", length=30))
    assert root.find(f".//{DTEL_NS}typeKind").text == "predefinedAbapType"
    assert root.find(f".//{DTEL_NS}dataType").text == "CHAR"
    assert root.find(f".//{DTEL_NS}dataTypeLength").text == "30"


@pytest.mark.parametrize("kwargs,match", [
    ({}, "either domain or data_type"),
    ({"domain": "D", "data_type": "CHAR"}, "either domain or data_type"),
    ({"domain": "D", "labels": {"tiny": "x"}}, "unknown label"),
    ({"domain": "D", "labels": {"short": "x" * 11}}, "longer than 10"),
])
def test_data_element_xml_rejects_bad_input(kwargs, match):
    with pytest.raises(ValueError, match=match):
        ddicwrite.data_element_xml("zde_x", "d", "$tmp", **kwargs)


def test_create_new_domain_creates_puts_unlocks_activates():
    fake = Fake(exists=False)
    out = ddicwrite.write_domain(sess(fake), "zdo_x", "Status", "CHAR", 1,
                                 package="$TMP")
    assert out == "OK: created DOMA ZDO_X and activated it"
    assert fake.calls == ["GET", f"CREATE {DOMA_CT}", "LOCK", "PUT", "UNLOCK",
                          "ACTIVATE"]
    assert fake.put.headers["content-type"] == DOMA_CT
    assert "lockHandle=LH1" in str(fake.put.url)


def test_update_keeps_package_and_master_language():
    fake = Fake(exists=True)
    out = ddicwrite.write_domain(sess(fake), "zdo_x", "Status", "CHAR", 1,
                                 transport="DEVK900001")
    assert out.startswith("OK: updated DOMA ZDO_X")
    body = fake.put.content.decode()
    assert 'adtcore:name="ZPKG"' in body
    assert 'adtcore:masterLanguage="DE"' in body
    assert 'adtcore:language="EN"' in body
    assert "corrNr=DEVK900001" in str(fake.put.url)


def test_update_gates_on_the_real_package_not_the_passed_one():
    """A passed package must not stand in for the object's own package:
    package="$TMP" would otherwise unlock a domain in a forbidden package."""
    fake = Fake(exists=True)  # existing domain lives in ZPKG
    out = ddicwrite.write_domain(
        sess(fake, system(write_packages=["$TMP"])), "zdo_x", "d", "CHAR", 1,
        package="$TMP")
    assert out.startswith("Error:") and "ZPKG" in out
    assert "PUT" not in fake.calls


def test_new_object_needs_package():
    fake = Fake(exists=False)
    out = ddicwrite.write_data_element(sess(fake), "zde_x", "d", domain="D")
    assert out.startswith("Error:") and "package" in out
    assert fake.calls == ["GET"]


def test_write_gate_blocks_before_any_write():
    fake = Fake(exists=False)
    out = ddicwrite.write_domain(sess(fake, system(allow_write=False)),
                                 "zdo_x", "d", "CHAR", 1, package="$TMP")
    assert out.startswith("Error: writing is disabled")
    assert fake.calls == ["GET"]


def test_bad_input_creates_nothing():
    fake = Fake(exists=False)
    out = ddicwrite.write_data_element(sess(fake), "zde_x", "d",
                                       package="$TMP")
    assert out.startswith("Error: give either domain")
    assert fake.calls == ["GET"]


def test_activation_error_is_reported():
    fake = Fake(exists=True, activation=ACT_ERR)
    out = ddicwrite.write_data_element(sess(fake), "zde_x", "d",
                                       domain="ZNONE", transport="DEVK900001")
    assert out.startswith("Error: wrote DTEL ZDE_X but activation failed")
    assert "No active domain ZNONE" in out
    assert "UNLOCK" in fake.calls


@pytest.mark.parametrize("kwargs,match", [
    ({"data_type": "FOO", "length": 5}, "unknown DDIC data type 'FOO'"),
    ({"data_type": "", "length": 5}, "data_type is required"),
    ({"data_type": "CHAR", "length": 1, "fixed_values": {"AB": "x"}},
     "longer than the domain length 1"),
    ({"data_type": "NUMC", "length": 2, "fixed_values": {"A1": "x"}},
     "digits only"),
    ({"data_type": "INT4", "length": 10, "fixed_values": {"X": "x"}},
     "not a number"),
])
def test_domain_xml_rejects_bad_input(kwargs, match):
    with pytest.raises(ValueError, match=match):
        ddicwrite.domain_xml("zdo_x", "d", "$tmp", **kwargs)


def test_domain_xml_counts_digits_for_decimal_fixed_values():
    ddicwrite.domain_xml("zdo_x", "d", "$tmp", "DEC", 5, 2,
                         fixed_values={"-123.45": "x"})


def test_data_element_xml_rejects_unknown_type():
    with pytest.raises(ValueError, match="unknown DDIC data type"):
        ddicwrite.data_element_xml("zde_x", "d", "$tmp", data_type="FOO",
                                   length=5)


def test_bad_domain_type_creates_nothing():
    fake = Fake(exists=False)
    out = ddicwrite.write_domain(sess(fake), "zdo_x", "d", "FOO", 5,
                                 package="$TMP")
    assert out.startswith("Error: unknown DDIC data type 'FOO'")
    assert "Nothing was written" in out
    assert fake.calls == ["GET"]


class DtelFake(Fake):
    """Data element does not exist; the referenced domain answers `domain`."""

    def __init__(self, domain_status=200, domain_body=DOMA_META, **kw):
        super().__init__(exists=False, **kw)
        self.domain = (domain_status, domain_body)

    def __call__(self, request):
        if (request.method == "GET" and "/domains/" in request.url.path
                and request.headers.get("x-csrf-token") != "fetch"):
            self.calls.append("GET_DOMAIN")
            return httpx.Response(self.domain[0], content=self.domain[1])
        if request.url.path.endswith("/deletion/delete"):
            self.calls.append("DELETE")
            return httpx.Response(200, content=(
                b'<del:deletionResult xmlns:del="http://www.sap.com/adt/deletion">'
                b'<del:object del:isDeleted="true"/></del:deletionResult>'))
        return super().__call__(request)


def test_data_element_on_missing_domain_creates_nothing():
    fake = DtelFake(domain_status=404, domain_body=b"")
    out = ddicwrite.write_data_element(sess(fake), "zde_x", "d",
                                       domain="znone", package="$TMP")
    assert out.startswith("Error: domain ZNONE does not exist")
    assert not any(c.startswith("CREATE") for c in fake.calls)


def test_data_element_on_never_activated_domain_creates_nothing():
    body = DOMA_META.replace(b'adtcore:masterLanguage="DE"',
                             b'adtcore:masterLanguage="DE" adtcore:version="new"')
    fake = DtelFake(domain_body=body)
    out = ddicwrite.write_data_element(sess(fake), "zde_x", "d",
                                       domain="zdo_new", package="$TMP")
    assert out.startswith("Error: domain ZDO_NEW has no active version")
    assert not any(c.startswith("CREATE") for c in fake.calls)


def test_new_object_is_deleted_when_activation_fails():
    fake = DtelFake(activation=ACT_ERR)
    out = ddicwrite.write_data_element(sess(fake), "zde_x", "d",
                                       domain="zdo_x", package="$TMP")
    assert out.startswith("Error: wrote DTEL ZDE_X but activation failed")
    assert "Rolled back" in out
    assert fake.calls[-1] == "DELETE"


def test_existing_object_activation_failure_explains_inactive_version():
    fake = Fake(exists=True, activation=ACT_ERR)
    out = ddicwrite.write_domain(sess(fake), "zdo_x", "d", "CHAR", 1,
                                 transport="DEVK900001")
    assert out.startswith("Error: wrote DOMA ZDO_X but activation failed")
    assert "INACTIVE version" in out and "Version Management" in out
    assert "DELETE" not in fake.calls
