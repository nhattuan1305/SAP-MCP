# tests/unit/test_deletion.py
import httpx

from sap_mcp.adt import deletion
from sap_mcp.config.registry import System
from sap_mcp.transport.session import AdtSession

SYS = System.from_dict("DEV", {"url": "https://sap:44300", "username": "U"})


def verdict(deletable, messages="", weak=0, trkorr=""):
    return (f'<del:checkResponse xmlns:del="http://www.sap.com/adt/deletion">'
            f'<del:object del:isDeletable="{deletable}" '
            f'del:externalStrongReferences="0" del:externalWeakReferences="{weak}">'
            f'<del:lockingTransport><del:lockingTransport><del:trkorr>{trkorr}'
            f'</del:trkorr></del:lockingTransport></del:lockingTransport>'
            f'{messages}</del:object></del:checkResponse>').encode()


def msg(kind, text):
    return f'<del:message del:type="{kind}"><del:text>{text}</del:text></del:message>'


DELETED = (b'<del:deletionResult xmlns:del="http://www.sap.com/adt/deletion">'
           b'<del:object del:isDeleted="true"/></del:deletionResult>')


def run(check_body, exists_after=404, check_error=None, **kw):
    calls = []

    def handler(request):
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        calls.append(request.url.path)
        if request.url.path.endswith("/deletion/check"):
            if check_error:
                raise check_error
            return httpx.Response(200, content=check_body)
        if request.url.path.endswith("/deletion/delete"):
            return httpx.Response(200, content=DELETED)
        return httpx.Response(exists_after)

    session = AdtSession(SYS, transport=httpx.MockTransport(handler))
    out = deletion.delete_object(session, "PROG", "zmcp_x", **kw)
    return out, calls


def test_refused_object_is_not_deleted_and_reasons_are_listed():
    out, calls = run(verdict("false", msg("E", "Used by 1 other DDIC object")
                             + msg("W", "Repair in foreign namespace")))
    assert out == ("Error: SAP refuses to delete PROG ZMCP_X. Nothing was deleted:\n"
                   "  - Used by 1 other DDIC object\n"
                   "  - Repair in foreign namespace")
    assert not any(p.endswith("/deletion/delete") for p in calls)


def test_deleted_object_reports_transport_and_warnings():
    out, calls = run(verdict("true", msg("W", "Used by 3 other objects"), weak=3),
                     transport="devk900123")
    assert out == ("OK: deleted PROG ZMCP_X (recorded in transport DEVK900123)\n"
                   "  Warning: Used by 3 other objects")
    assert calls[-1] == "/sap/bc/adt/programs/programs/ZMCP_X"


def test_weak_references_without_sap_text_still_warn():
    out, _ = run(verdict("true", weak=2, trkorr="DEVK900999"))
    assert out.startswith("OK: deleted PROG ZMCP_X (recorded in transport DEVK900999)")
    assert "2 other objects still reference it" in out


def test_object_still_there_after_delete_is_an_error():
    out, _ = run(verdict("true"), exists_after=200)
    assert out.startswith("Error: SAP reported PROG ZMCP_X as deleted")


def test_check_timeout_deletes_nothing():
    out, calls = run(b"", check_error=httpx.ReadTimeout("timed out"))
    assert out.startswith("Error: SAP did not finish the deletion check")
    assert "Nothing was deleted" in out
    assert not any(p.endswith("/deletion/delete") for p in calls)
