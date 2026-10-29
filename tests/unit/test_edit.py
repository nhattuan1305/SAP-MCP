# tests/unit/test_edit.py
import httpx
import pytest

from sap_mcp.adt import edit
from sap_mcp.config.registry import System
from sap_mcp.transport.session import AdtSession

LOCK_OK = b"""<?xml version="1.0"?><asx:abap xmlns:asx="http://www.sap.com/abapxml">
<asx:values><DATA><LOCK_HANDLE>LH1</LOCK_HANDLE></DATA></asx:values></asx:abap>"""

CLASS_META = b"""<?xml version="1.0"?>
<class:abapClass xmlns:class="http://www.sap.com/adt/oo/classes"
                 xmlns:adtcore="http://www.sap.com/adt/core">
  <adtcore:packageRef adtcore:name="$TMP"/>
</class:abapClass>"""

CHECK_ERR = """<?xml version="1.0"?>
<chkrun:checkRunReports xmlns:chkrun="http://www.sap.com/adt/checkrun">
  <chkrun:checkMessage chkrun:type="E" chkrun:shortText="Statement không hợp lệ"
     chkrun:uri="/x#start=3"/>
</chkrun:checkRunReports>""".encode("utf-8")

LOCK_TAKEN = b"""<?xml version="1.0" encoding="utf-8"?>
<exc:exception xmlns:exc="http://www.sap.com/abapxml/types/communicationframework">
  <type id="ExceptionResourceAlreadyLocked"/>
  <message lang="EN">locked by DEVUSER2</message>
</exc:exception>"""


def system(**over):
    d = {"url": "https://sap:44300", "username": "U", "allow_write": True}
    d.update(over)
    return System.from_dict("DEV", d)


class Recorder:
    """Giả lập hệ SAP đủ cho một chu trình ghi."""

    def __init__(self, source="REPORT zt.\nWRITE 'a'.", check=b"<empty/>"):
        self.source = source
        self.check = check
        self.calls = []
        self.written = None

    def __call__(self, request):
        path, method = request.url.path, request.method
        query = str(request.url.query)
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        self.calls.append(f"{method} {path}")
        if method == "POST" and path.endswith("/checkruns"):
            return httpx.Response(200, content=self.check)
        if method == "POST" and b"LOCK" in query.encode():
            if "UNLOCK" in query:
                self.calls[-1] = "UNLOCK"
                return httpx.Response(200)
            self.calls[-1] = "LOCK"
            return httpx.Response(200, content=LOCK_OK)
        if method == "POST" and path.endswith("/activation"):
            self.calls[-1] = "ACTIVATE"
            return httpx.Response(200)
        if method == "PUT":
            self.calls[-1] = "PUT"
            self.written = request.content.decode()
            return httpx.Response(200)
        if method == "GET" and path.endswith("/source/main"):
            self.calls[-1] = "GET_SOURCE"
            return httpx.Response(200, text=self.source)
        if method == "GET":
            self.calls[-1] = "GET_META"
            return httpx.Response(200, content=CLASS_META)
        return httpx.Response(200)


def sess(rec, sys_=None) -> AdtSession:
    return AdtSession(sys_ or system(), transport=httpx.MockTransport(rec))


def test_edit_source_replaces_and_activates():
    rec = Recorder()
    out = edit.edit_source(sess(rec), "PROG", "zt", "WRITE 'a'.",
                           "WRITE 'b'.")
    assert out.startswith("OK")
    assert rec.written == "REPORT zt.\nWRITE 'b'."
    assert "LOCK" in rec.calls and "PUT" in rec.calls
    assert "UNLOCK" in rec.calls and "ACTIVATE" in rec.calls


def test_unlock_runs_before_activate():
    rec = Recorder()
    edit.edit_source(sess(rec), "PROG", "zt", "WRITE 'a'.", "WRITE 'b'.")
    assert rec.calls.index("UNLOCK") < rec.calls.index("ACTIVATE")


def test_edit_source_rejects_missing_old_text():
    rec = Recorder()
    out = edit.edit_source(sess(rec), "PROG", "zt", "KHONG_CO", "x")
    assert out.startswith("Error:") and "không tìm thấy" in out
    assert "PUT" not in rec.calls


def test_edit_source_rejects_ambiguous_old_text():
    rec = Recorder(source="WRITE 'a'.\nWRITE 'a'.")
    out = edit.edit_source(sess(rec), "PROG", "zt", "WRITE 'a'.", "x")
    assert out.startswith("Error:") and "2 lần" in out
    assert "PUT" not in rec.calls


def test_syntax_errors_abort_before_lock():
    rec = Recorder(check=CHECK_ERR)
    out = edit.edit_source(sess(rec), "PROG", "zt", "WRITE 'a'.", "WRITE 'b'.")
    assert out.startswith("Error:") and "Statement không hợp lệ" in out
    assert "LOCK" not in rec.calls and "PUT" not in rec.calls


def test_write_blocked_when_allow_write_false():
    rec = Recorder()
    out = edit.edit_source(sess(rec, system(allow_write=False)),
                           "PROG", "zt", "WRITE 'a'.", "x")
    assert "allow_write" in out
    assert rec.calls == []


def test_unlock_still_runs_when_put_fails():
    rec = Recorder()
    original = rec.__call__

    def failing(request):
        resp = original(request)
        if request.method == "PUT":
            return httpx.Response(500, content=b"<x/>")
        return resp

    session = AdtSession(system(), transport=httpx.MockTransport(failing))
    out = edit.edit_source(session, "PROG", "zt", "WRITE 'a'.", "WRITE 'b'.")
    assert out.startswith("Error:")
    assert "UNLOCK" in rec.calls


def test_write_source_creates_object_when_missing():
    created = []

    def handler(request):
        path, method = request.url.path, request.method
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        if method == "GET" and path == "/sap/bc/adt/oo/classes/ZCL_NEW":
            return httpx.Response(404)
        if method == "POST" and path == "/sap/bc/adt/oo/classes":
            created.append(request.content.decode())
            return httpx.Response(201)
        if method == "POST" and path.endswith("/checkruns"):
            return httpx.Response(200, content=b"<empty/>")
        if method == "POST" and "UNLOCK" in str(request.url.query):
            return httpx.Response(200)
        if method == "POST" and "LOCK" in str(request.url.query):
            return httpx.Response(200, content=LOCK_OK)
        if method == "POST" and path.endswith("/activation"):
            return httpx.Response(200)
        if method == "PUT":
            return httpx.Response(200)
        return httpx.Response(200, content=CLASS_META)

    session = AdtSession(system(), transport=httpx.MockTransport(handler))
    out = edit.write_source(session, "CLAS", "zcl_new",
                            "CLASS zcl_new DEFINITION.", package="$TMP")
    assert out.startswith("OK") and "tạo mới" in out
    assert created and "ZCL_NEW" in created[0]


def test_write_source_reports_leftover_shell_when_syntax_fails():
    created = []

    def handler(request):
        path, method = request.url.path, request.method
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        if method == "GET" and path == "/sap/bc/adt/oo/classes/ZCL_NEW":
            return httpx.Response(404)
        if method == "POST" and path == "/sap/bc/adt/oo/classes":
            created.append(request.content.decode())
            return httpx.Response(201)
        if method == "POST" and path.endswith("/checkruns"):
            return httpx.Response(200, content=CHECK_ERR)
        if method == "POST" and "UNLOCK" in str(request.url.query):
            return httpx.Response(200)
        if method == "POST" and "LOCK" in str(request.url.query):
            return httpx.Response(200, content=LOCK_OK)
        if method == "POST" and path.endswith("/activation"):
            return httpx.Response(200)
        if method == "PUT":
            return httpx.Response(200)
        return httpx.Response(200, content=CLASS_META)

    session = AdtSession(system(), transport=httpx.MockTransport(handler))
    out = edit.write_source(session, "CLAS", "zcl_new",
                            "CLASS zcl_new DEFINITION.", package="$TMP")
    assert out.startswith("Error:") and "Statement không hợp lệ" in out
    assert "vẫn còn trên hệ" in out
    assert created and "ZCL_NEW" in created[0]


def test_write_source_reports_leftover_shell_when_lock_fails():
    created = []

    def handler(request):
        path, method = request.url.path, request.method
        query = str(request.url.query)
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        if method == "GET" and path == "/sap/bc/adt/oo/classes/ZCL_NEW":
            return httpx.Response(404)
        if method == "POST" and path == "/sap/bc/adt/oo/classes":
            created.append(request.content.decode())
            return httpx.Response(201)
        if method == "POST" and path.endswith("/checkruns"):
            return httpx.Response(200, content=b"<empty/>")
        if method == "POST" and "LOCK" in query:
            return httpx.Response(403, content=LOCK_TAKEN)
        return httpx.Response(200, content=CLASS_META)

    session = AdtSession(system(), transport=httpx.MockTransport(handler))
    out = edit.write_source(session, "CLAS", "zcl_new",
                            "CLASS zcl_new DEFINITION.", package="$TMP")
    assert out.startswith("Error:") and "Eclipse" in out
    assert "vẫn còn trên hệ" in out
    assert created and "ZCL_NEW" in created[0]


def test_write_source_says_nothing_about_shell_when_object_existed():
    rec = Recorder(check=CHECK_ERR)
    out = edit.write_source(sess(rec), "PROG", "zt", "WRITE 'a'.")
    assert out.startswith("Error:")
    assert "vẫn còn trên hệ" not in out


def test_write_source_no_note_on_success():
    def handler(request):
        path, method = request.url.path, request.method
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        if method == "GET" and path == "/sap/bc/adt/oo/classes/ZCL_NEW":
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
            return httpx.Response(200)
        if method == "PUT":
            return httpx.Response(200)
        return httpx.Response(200, content=CLASS_META)

    session = AdtSession(system(), transport=httpx.MockTransport(handler))
    out = edit.write_source(session, "CLAS", "zcl_new",
                            "CLASS zcl_new DEFINITION.", package="$TMP")
    assert out.startswith("OK")
    assert "vẫn còn trên hệ" not in out


def test_write_source_requires_package_for_new_object():
    def handler(request):
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        return httpx.Response(404)

    session = AdtSession(system(), transport=httpx.MockTransport(handler))
    out = edit.write_source(session, "CLAS", "zcl_new", "CLASS x.")
    assert out.startswith("Error:") and "package" in out


def test_transport_required_for_transportable_package():
    def handler(request):
        path, method = request.url.path, request.method
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        if method == "GET" and path.endswith("/source/main"):
            return httpx.Response(200, text="WRITE 'a'.")
        return httpx.Response(200, content=b"""<?xml version="1.0"?>
<class:abapClass xmlns:class="http://www.sap.com/adt/oo/classes"
                 xmlns:adtcore="http://www.sap.com/adt/core">
  <adtcore:packageRef adtcore:name="ZFI_CORE"/></class:abapClass>""")

    session = AdtSession(system(), transport=httpx.MockTransport(handler))
    out = edit.edit_source(session, "CLAS", "zcl_a", "WRITE 'a'.", "WRITE 'b'.")
    assert out.startswith("Error:") and "transport" in out.lower()


def test_activate_false_skips_activation():
    rec = Recorder()
    out = edit.edit_source(sess(rec), "PROG", "zt", "WRITE 'a'.",
                           "WRITE 'b'.", activate=False)
    assert "chưa activate" in out
    assert "ACTIVATE" not in rec.calls


def test_activation_errors_are_reported():
    rec = Recorder()
    original = rec.__call__

    def failing(request):
        if (request.method == "POST"
                and request.url.path.endswith("/activation")
                and request.headers.get("x-csrf-token") != "fetch"):
            return httpx.Response(200, content="""<?xml version="1.0"?>
<chkl:messages xmlns:chkl="http://www.sap.com/abapxml/checklist">
  <msg type="E" shortText="Chưa cài đặt method"/></chkl:messages>""".encode("utf-8"))
        return original(request)

    session = AdtSession(system(), transport=httpx.MockTransport(failing))
    out = edit.edit_source(session, "PROG", "zt", "WRITE 'a'.", "WRITE 'b'.")
    assert out.startswith("Error:") and "Chưa cài đặt method" in out


def test_warns_when_unlock_fails_after_successful_write():
    rec = Recorder()
    original = rec.__call__

    def flaky_unlock(request):
        if (request.method == "POST"
                and "UNLOCK" in str(request.url.query)
                and request.headers.get("x-csrf-token") != "fetch"):
            return httpx.Response(500, content=b"<x/>")
        return original(request)

    session = AdtSession(system(), transport=httpx.MockTransport(flaky_unlock))
    out = edit.edit_source(session, "PROG", "zt", "WRITE 'a'.", "WRITE 'b'.")
    assert out.startswith("OK")
    assert "KHÔNG nhả được lock" in out
