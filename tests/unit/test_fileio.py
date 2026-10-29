# tests/unit/test_fileio.py
import httpx
import pytest

from sap_mcp.adt import fileio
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


@pytest.mark.parametrize("filename,expected_type,expected_name", [
    ("zcl_order.clas.abap", "CLAS", "ZCL_ORDER"),
    ("zreport.prog.abap", "PROG", "ZREPORT"),
    ("zif_order.intf.abap", "INTF", "ZIF_ORDER"),
    ("z_view.ddls.asddls", "DDLS", "Z_VIEW"),
    ("z_bo.bdef.asbdef", "BDEF", "Z_BO"),
    ("z_srv.srvd.srvdsrv", "SRVD", "Z_SRV"),
    ("z_meta.ddlx.asddlxs", "DDLX", "Z_META"),
])
def test_detect_type_from_filename(filename, expected_type, expected_name):
    assert fileio.detect(filename) == (expected_type, expected_name)


def test_detect_rejects_unknown_extension():
    with pytest.raises(ValueError, match="unrecognized file extension"):
        fileio.detect("zcl_order.txt")


def test_filename_for_roundtrips_with_detect():
    name = fileio.filename_for("CLAS", "ZCL_ORDER")
    assert name == "zcl_order.clas.abap"
    assert fileio.detect(name) == ("CLAS", "ZCL_ORDER")


def test_export_to_file_writes_source(tmp_path):
    def handler(request):
        return httpx.Response(200, text="CLASS zcl_order DEFINITION.")

    out = fileio.export_to_file(sess(handler), "CLAS", "zcl_order",
                                str(tmp_path))
    written = tmp_path / "zcl_order.clas.abap"
    assert written.read_text(encoding="utf-8") == "CLASS zcl_order DEFINITION."
    assert out.startswith("OK") and str(written) in out


def test_export_creates_missing_directory(tmp_path):
    def handler(request):
        return httpx.Response(200, text="x")

    target = tmp_path / "khong_co" / "con"
    out = fileio.export_to_file(sess(handler), "CLAS", "zcl_a", str(target))
    assert out.startswith("OK")
    assert (target / "zcl_a.clas.abap").read_text(encoding="utf-8") == "x"


def test_import_from_file_writes_to_sap(tmp_path):
    path = tmp_path / "zcl_new.clas.abap"
    path.write_text("CLASS zcl_new DEFINITION.", encoding="utf-8")
    seen = {}

    def handler(request):
        p, method = request.url.path, request.method
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        if method == "GET" and p == "/sap/bc/adt/oo/classes/ZCL_NEW":
            return httpx.Response(404)
        if method == "POST" and p == "/sap/bc/adt/oo/classes":
            return httpx.Response(201)
        if method == "POST" and p.endswith("/checkruns"):
            return httpx.Response(200, content=b"<empty/>")
        if method == "POST" and "UNLOCK" in str(request.url.query):
            return httpx.Response(200)
        if method == "POST" and "LOCK" in str(request.url.query):
            return httpx.Response(200, content=LOCK_OK)
        if method == "POST" and p.endswith("/activation"):
            return httpx.Response(200)
        if method == "PUT":
            seen["body"] = request.content.decode()
            return httpx.Response(200)
        return httpx.Response(200)

    out = fileio.import_from_file(sess(handler), str(path), package="$TMP")
    assert out.startswith("OK"), out
    assert seen["body"] == "CLASS zcl_new DEFINITION."


def test_import_rejects_missing_file(tmp_path):
    out = fileio.import_from_file(sess(lambda r: httpx.Response(200)),
                                  str(tmp_path / "khong_co.clas.abap"),
                                  package="$TMP")
    assert out.startswith("Error:") and "not found" in out


def test_import_reports_bad_extension(tmp_path):
    path = tmp_path / "abc.txt"
    path.write_text("x", encoding="utf-8")
    out = fileio.import_from_file(sess(lambda r: httpx.Response(200)),
                                  str(path), package="$TMP")
    assert out.startswith("Error:") and "unrecognized file extension" in out


def test_export_class_writes_one_file_per_include(tmp_path):
    texts = {
        "/source/main": "CLASS zcl_x DEFINITION.",
        "/includes/testclasses": "CLASS ltc DEFINITION FOR TESTING.",
        "/includes/implementations": "CLASS lcl DEFINITION.",
        "/includes/definitions": '*"* template only\n',
    }

    def handler(request):
        for suffix, text in texts.items():
            if request.url.path.endswith(suffix):
                return httpx.Response(200, text=text)
        return httpx.Response(404)

    out = fileio.export_to_file(sess(handler), "CLAS", "zcl_x", str(tmp_path))
    assert out.startswith("OK"), out
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "zcl_x.clas.abap", "zcl_x.clas.locals_imp.abap",
        "zcl_x.clas.testclasses.abap"]
    assert str(tmp_path / "zcl_x.clas.testclasses.abap") in out
    assert (tmp_path / "zcl_x.clas.locals_imp.abap").read_text(
        encoding="utf-8") == "CLASS lcl DEFINITION."


def test_class_include_files_are_recognized():
    assert fileio.class_include_of("d/zcl_x.clas.locals_def.abap") == (
        "ZCL_X", "definitions")
    assert fileio.class_include_of("zcl_x.clas.abap") is None
    assert fileio.detect("zcl_x.clas.testclasses.abap") == ("CLAS", "ZCL_X")


def _class_handler(puts, activations):
    def handler(request):
        p, method = request.url.path, request.method
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        if method == "POST" and p.endswith("/checkruns"):
            return httpx.Response(200, content=b"<empty/>")
        if method == "POST" and "UNLOCK" in str(request.url.query):
            return httpx.Response(200)
        if method == "POST" and "LOCK" in str(request.url.query):
            return httpx.Response(200, content=LOCK_OK)
        if method == "POST" and p.endswith("/activation"):
            activations.append(p)
            return httpx.Response(200)
        if method == "PUT":
            puts[p] = request.content.decode()
            return httpx.Response(200)
        return httpx.Response(200, text="x")
    return handler


def test_import_class_brings_sibling_includes(tmp_path):
    (tmp_path / "zcl_x.clas.abap").write_text("MAIN", encoding="utf-8")
    (tmp_path / "zcl_x.clas.testclasses.abap").write_text("TESTS",
                                                         encoding="utf-8")
    (tmp_path / "zcl_x.clas.macros.abap").write_text("MACROS",
                                                    encoding="utf-8")
    puts, activations = {}, []
    out = fileio.import_from_file(sess(_class_handler(puts, activations)),
                                  str(tmp_path / "zcl_x.clas.abap"),
                                  package="$TMP")
    assert out.startswith("OK"), out
    base = "/sap/bc/adt/oo/classes/ZCL_X"
    assert puts == {f"{base}/source/main": "MAIN",
                    f"{base}/includes/macros": "MACROS",
                    f"{base}/includes/testclasses": "TESTS"}
    assert len(activations) == 1


def test_import_single_include_file_writes_only_that_include(tmp_path):
    path = tmp_path / "zcl_x.clas.testclasses.abap"
    path.write_text("TESTS", encoding="utf-8")
    puts = {}
    out = fileio.import_from_file(sess(_class_handler(puts, [])), str(path),
                                  package="$TMP")
    assert out.startswith("OK"), out
    assert puts == {"/sap/bc/adt/oo/classes/ZCL_X/includes/testclasses": "TESTS"}
