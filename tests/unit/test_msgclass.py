import xml.etree.ElementTree as ET

import httpx

from sap_mcp.adt import msgclass
from sap_mcp.config.registry import System
from sap_mcp.transport.session import AdtSession

LOCK_OK = b"""<?xml version="1.0"?><asx:abap xmlns:asx="http://www.sap.com/abapxml">
<asx:values><DATA><LOCK_HANDLE>LH1</LOCK_HANDLE></DATA></asx:values></asx:abap>"""

EXISTING = b"""<?xml version="1.0" encoding="utf-8"?>
<mc:messageClass xmlns:mc="http://www.sap.com/adt/MessageClass"
  xmlns:adtcore="http://www.sap.com/adt/core" adtcore:name="ZMC" adtcore:type="MSAG/N"
  adtcore:description="Old" adtcore:masterLanguage="EN" adtcore:language="EN">
  <adtcore:packageRef adtcore:name="{pkg}"/>
  <mc:messages mc:msgno="001" mc:msgtext="First" mc:selfexplainatory="false"/>
  <mc:messages mc:msgno="002" mc:msgtext="Second &amp;1" mc:selfexplainatory="true"/>
</mc:messageClass>"""


def system(**over):
    d = {"url": "https://sap:44300", "username": "U", "allow_write": True}
    d.update(over)
    return System.from_dict("DEV", d)


class Fake:
    def __init__(self, exists=True, pkg="$TMP"):
        self.body = EXISTING.replace(b"{pkg}", pkg.encode()) if exists else None
        self.calls = []
        self.put = None

    def __call__(self, request):
        path, method = request.url.path, request.method
        query = str(request.url.query)
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        if method == "POST" and "UNLOCK" in query:
            self.calls.append("UNLOCK")
            return httpx.Response(200)
        if method == "POST" and "LOCK" in query:
            self.calls.append("LOCK")
            return httpx.Response(200, content=LOCK_OK)
        if method == "POST":
            self.calls.append(f"CREATE {path}")
            self.created = request.content.decode()
            self.body = request.content
            return httpx.Response(201)
        if method == "PUT":
            self.calls.append("PUT")
            self.put = request.content.decode()
            self.body = request.content
            return httpx.Response(200)
        self.calls.append("GET")
        if self.body is None:
            return httpx.Response(404)
        return httpx.Response(200, content=self.body)


def sess(fake, sys_=None):
    return AdtSession(sys_ or system(), transport=httpx.MockTransport(fake))


def put_messages(xml: str) -> dict:
    ns = "{http://www.sap.com/adt/MessageClass}"
    return {el.get(f"{ns}msgno"): (el.get(f"{ns}msgtext"),
                                   el.get(f"{ns}selfexplainatory"))
            for el in ET.fromstring(xml).iter(f"{ns}messages")}


def test_read_and_show():
    fake = Fake()
    mc = msgclass.read(sess(fake), "zmc")
    assert mc["package"] == "$TMP" and mc["description"] == "Old"
    assert mc["messages"]["002"]["text"] == "Second &1"
    assert "002  Second &1" in msgclass.show(sess(fake), "ZMC")
    assert msgclass.show(sess(Fake(exists=False)), "ZMC").startswith("Error:")


def test_update_keeps_existing_messages_and_flags():
    fake = Fake()
    out = msgclass.write(sess(fake), "ZMC", {"002": "Changed", "003": "New"})
    assert out.startswith("OK: wrote MSAG ZMC"), out
    assert fake.calls[:4] == ["GET", "LOCK", "PUT", "UNLOCK"]
    assert put_messages(fake.put) == {"001": ("First", "false"),
                                      "002": ("Changed", "true"),
                                      "003": ("New", "true")}
    assert 'adtcore:description="Old"' in fake.put


def test_create_then_add_messages():
    fake = Fake(exists=False)
    out = msgclass.write(sess(fake), "ZMC", {"001": "No stock & more"},
                         package="$TMP")
    assert out.startswith("OK: created MSAG ZMC"), out
    assert fake.calls[:5] == ["GET", "CREATE /sap/bc/adt/messageclass", "LOCK",
                              "PUT", "UNLOCK"]
    assert 'adtcore:description="ZMC"' in fake.created
    assert '<adtcore:packageRef adtcore:name="$TMP"/>' in fake.created
    assert put_messages(fake.put) == {"001": ("No stock & more", "true")}


def test_refusals_write_nothing():
    cases = [
        (Fake(exists=False), system(), {"001": "x"}),
        (Fake(), system(), {"1": "x"}),
        (Fake(), system(), {"001": "x" * 74}),
        (Fake(), system(allow_write=False), {"001": "x"}),
        (Fake(pkg="SDYN"), system(), {"001": "x"}),
    ]
    for fake, sys_, messages in cases:
        out = msgclass.write(sess(fake, sys_), "ZMC", messages)
        assert out.startswith("Error:"), out
        assert not any(c in ("LOCK", "PUT") or c.startswith("CREATE")
                       for c in fake.calls)
