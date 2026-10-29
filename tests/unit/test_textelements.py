import httpx
import pytest

from sap_mcp.adt import textelements as te
from sap_mcp.config.registry import System
from sap_mcp.transport.session import AdtSession

LOCK_OK = b"""<?xml version="1.0"?><asx:abap xmlns:asx="http://www.sap.com/abapxml">
<asx:values><DATA><LOCK_HANDLE>LH1</LOCK_HANDLE></DATA></asx:values></asx:abap>"""

META = b"""<?xml version="1.0" encoding="utf-8"?>
<rept:textElement xmlns:rept="http://www.sap.com/adt/textelements"
  xmlns:adtcore="http://www.sap.com/adt/core" adtcore:name="ZR" adtcore:type="PROG/PX">
  <adtcore:packageRef adtcore:name="{pkg}"/>
</rept:textElement>"""

SELECTIONS = ("P_MAX   =?...\r\n\r\n@DDICReference\r\nS_MATNR =Material\r\n\r\n"
              "S_WERKS =?...")
SYMBOLS = "@MaxLength:20\r\n001=No stock found"


def system(**over):
    d = {"url": "https://sap:44300", "username": "U", "allow_write": True}
    d.update(over)
    return System.from_dict("DEV", d)


class Fake:
    def __init__(self, pkg="$TMP", put_status=200):
        self.pkg = pkg
        self.put_status = put_status
        self.calls = []
        self.puts = {}
        self.accepts = {}

    def __call__(self, request):
        path, method = request.url.path, request.method
        query = str(request.url.query)
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        if method == "POST" and "UNLOCK" in query:
            self.calls.append(f"UNLOCK {path}")
            return httpx.Response(200)
        if method == "POST" and "LOCK" in query:
            self.calls.append(f"LOCK {path}")
            return httpx.Response(200, content=LOCK_OK)
        if method == "POST" and path.endswith("/activation"):
            self.calls.append("ACTIVATE")
            self.activated = request.content.decode()
            return httpx.Response(200)
        kind = path.rsplit("/", 1)[1]
        if method == "PUT":
            self.calls.append(f"PUT {kind}")
            self.puts[kind] = request.content.decode()
            self.accepts[kind] = (request.headers["accept"],
                                  request.headers["content-type"],
                                  request.headers["x-sap-adt-sessiontype"])
            return httpx.Response(self.put_status)
        if path.endswith("/source/selections"):
            return httpx.Response(200, text=self.puts.get(kind, SELECTIONS))
        if path.endswith("/source/symbols"):
            return httpx.Response(200, text=self.puts.get(kind, SYMBOLS))
        self.calls.append(f"GET {path}")
        return httpx.Response(200, content=META.replace(b"{pkg}", self.pkg.encode()))


def sess(fake, sys_=None):
    return AdtSession(sys_ or system(), transport=httpx.MockTransport(fake))


def test_parse_and_serialize_round_trip():
    entries = te.parse(SELECTIONS)
    assert [e["key"] for e in entries] == ["P_MAX", "S_MATNR", "S_WERKS"]
    assert entries[1]["notes"] == ["@DDICReference"]
    assert te.serialize(entries, 8) == SELECTIONS
    assert te.serialize(te.parse(SYMBOLS)) == SYMBOLS
    assert te.parse("") == []


def test_merge_selections_drops_ddic_reference_and_rejects_unknown():
    entries = te.merge_selections(te.parse(SELECTIONS),
                                  {"s_matnr": "Own text", "P_MAX": ""})
    assert entries[1] == {"key": "S_MATNR", "text": "Own text", "notes": []}
    assert entries[0]["text"] == te.NO_TEXT
    with pytest.raises(ValueError, match="S_LGORT"):
        te.merge_selections(te.parse(SELECTIONS), {"S_LGORT": "x"})


def test_merge_symbols_sets_max_length():
    entries = te.merge_symbols(te.parse(SYMBOLS), {"001": "short", "002": "New text"})
    assert te.serialize(entries) == ("@MaxLength:20\r\n001=short\r\n\r\n"
                                     "@MaxLength:8\r\n002=New text")
    entries = te.merge_symbols(te.parse(SYMBOLS), {"001": "x" * 25})
    assert entries[0]["notes"] == ["@MaxLength:25"]
    with pytest.raises(ValueError, match="3"):
        te.merge_symbols([], {"1": "x"})


def test_write_merges_locks_text_pool_and_activates():
    fake = Fake()
    out = te.write(sess(fake), "PROG", "zr", selections={"S_WERKS": "Plant"},
                   symbols={"002": "Second"})
    assert out.startswith("OK: wrote the text elements of PROG ZR"), out
    base = "/sap/bc/adt/textelements/programs/ZR"
    assert fake.calls[:6] == [f"GET {base}", f"LOCK {base}", "PUT selections",
                              "PUT symbols", f"UNLOCK {base}", "ACTIVATE"]
    assert "S_WERKS =Plant" in fake.puts["selections"]
    assert "@DDICReference\r\nS_MATNR =Material" in fake.puts["selections"]
    assert fake.puts["symbols"].endswith("@MaxLength:6\r\n002=Second")
    mime = "application/vnd.sap.adt.textelements.symbols.v1"
    assert fake.accepts["symbols"] == (mime, f"{mime}; charset=utf-8", "stateful")
    assert base in fake.activated
    assert "S_WERKS   Plant" in out and "(from dictionary)" in out


def test_write_only_puts_given_part():
    fake = Fake()
    te.write(sess(fake), "FUGR", "ZFG", symbols={"001": "x"})
    assert list(fake.puts) == ["symbols"]
    assert "LOCK /sap/bc/adt/textelements/functiongroups/ZFG" in fake.calls


def test_write_unlocks_when_put_fails():
    fake = Fake(put_status=406)
    out = te.write(sess(fake), "PROG", "ZR", symbols={"001": "x"})
    assert out.startswith("Error:")
    assert "UNLOCK /sap/bc/adt/textelements/programs/ZR" in fake.calls
    assert "ACTIVATE" not in fake.calls


@pytest.mark.parametrize("kwargs, sys_kw, pkg", [
    ({"selections": {"S_WERKS": "x"}}, {"allow_write": False}, "$TMP"),
    ({"symbols": {"001": "x"}}, {}, "SDYN"),
    ({"selections": {"NOPE": "x"}}, {}, "$TMP"),
])
def test_write_refused_before_lock(kwargs, sys_kw, pkg):
    fake = Fake(pkg=pkg)
    out = te.write(sess(fake, system(**sys_kw)), "PROG", "ZR", **kwargs)
    assert out.startswith("Error:"), out
    assert not any(c.startswith(("LOCK", "PUT")) for c in fake.calls)


def test_class_has_no_selections_and_other_types_are_rejected():
    fake = Fake()
    assert te.write(sess(fake), "CLAS", "ZCL_X",
                    selections={"A": "b"}).startswith("Error: classes")
    assert te.write(sess(fake), "INTF", "ZIF_X",
                    symbols={"001": "b"}).startswith("Error: text elements")


def test_merge_selections_rejects_text_over_30_chars():
    entries = te.parse(SELECTIONS)
    with pytest.raises(ValueError, match="maximum is 30"):
        te.merge_selections(entries, {"S_WERKS": "x" * 31})
    te.merge_selections(te.parse(SELECTIONS), {"S_WERKS": "x" * 30})


def test_merge_symbols_rejects_text_over_132_chars():
    with pytest.raises(ValueError, match="maximum is 132"):
        te.merge_symbols(te.parse(SYMBOLS), {"002": "x" * 133})


def test_write_with_too_long_selection_text_writes_nothing():
    fake = Fake()
    out = te.write(sess(fake), "PROG", "zr", selections={"S_WERKS": "x" * 31})
    assert out.startswith("Error:") and "Nothing was written" in out
    assert not [c for c in fake.calls if c.startswith(("LOCK", "PUT"))]
