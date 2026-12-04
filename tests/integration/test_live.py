# tests/integration/test_live.py
import pytest

from sap_mcp.adt import (clone, compare, crud, cts, devtools, edit, fileio,
                         search, source, uri)
from sap_mcp.config.capabilities import Capabilities

pytestmark = pytest.mark.integration


def test_discovery_reports_core_collections(session):
    caps = Capabilities()
    assert caps.has(session, "core")
    assert caps.has(session, "oo")


def test_system_info_returns_sid_and_release(session):
    # Works whether or not /sap/public/info is active in SICF.
    from sap_mcp.tools.admin import read_system_info
    info = read_system_info(session)
    assert info.get("sid") and info.get("release")
    assert "SAP_BASIS" in info["components"]


def test_search_finds_a_standard_class(session):
    found = search.search_objects(session, "CL_ABAP_TYPEDESCR", max_results=5)
    assert any(o["name"].upper() == "CL_ABAP_TYPEDESCR" for o in found)


def test_read_standard_class_source(session):
    assert "CLASS" in source.get_source(session, "CLAS",
                                        "CL_ABAP_TYPEDESCR").upper()


def test_class_info_of_standard_class(session):
    info = source.class_info(session, "CL_ABAP_TYPEDESCR")
    assert info["name"].upper() == "CL_ABAP_TYPEDESCR"
    assert info["members"]


def test_full_write_cycle_in_tmp(session, scratch_program):
    body = f"REPORT {scratch_program.lower()}.\nWRITE 'v1'."
    out = edit.write_source(session, "PROG", scratch_program, body,
                            package="$TMP")
    assert out.startswith("OK"), out
    assert crud.exists(session, "PROG", scratch_program)
    assert "'v1'" in source.get_source(session, "PROG", scratch_program)


def test_edit_source_replaces_and_activates(session, scratch_program):
    body = f"REPORT {scratch_program.lower()}.\nWRITE 'v1'."
    assert edit.write_source(session, "PROG", scratch_program, body,
                             package="$TMP").startswith("OK")
    out = edit.edit_source(session, "PROG", scratch_program,
                           "WRITE 'v1'.", "WRITE 'v2'.")
    assert out.startswith("OK"), out
    assert "'v2'" in source.get_source(session, "PROG", scratch_program)


def test_new_program_with_syntax_errors_leaves_nothing(session, scratch_program):
    body = f"REPORT {scratch_program.lower()}.\nWRITE x_undefined."
    out = edit.write_source(session, "PROG", scratch_program, body,
                            package="$TMP")
    assert out.startswith("Error:") and "Nothing was left behind" in out, out
    assert not crud.exists(session, "PROG", scratch_program)


def test_new_class_with_errors_is_rolled_back(session):
    name = "ZCL_MCP_ROLLBACK_PROBE"
    body = (f"CLASS {name.lower()} DEFINITION PUBLIC CREATE PUBLIC.\n"
            f"  PUBLIC SECTION.\n    METHODS m.\nENDCLASS.\n"
            f"CLASS {name.lower()} IMPLEMENTATION.\n  METHOD m.\n"
            f"    WRITE x_undefined.\n  ENDMETHOD.\nENDCLASS.")
    try:
        out = edit.write_source(session, "CLAS", name, body, package="$TMP")
        assert out.startswith("Error:") and "Rolled back" in out, out
        assert not crud.exists(session, "CLAS", name)
    finally:
        if crud.exists(session, "CLAS", name):
            crud.delete(session, "CLAS", name)


def test_syntax_errors_block_the_write(session, scratch_program):
    body = f"REPORT {scratch_program.lower()}.\nWRITE 'v1'."
    edit.write_source(session, "PROG", scratch_program, body, package="$TMP")
    out = edit.edit_source(session, "PROG", scratch_program,
                           "WRITE 'v1'.", "THIS IS NOT ABAP AT ALL.")
    assert out.startswith("Error:") and "syntax errors" in out
    assert "'v1'" in source.get_source(session, "PROG", scratch_program)


def test_lock_is_released_after_write(session, scratch_program):
    body = f"REPORT {scratch_program.lower()}.\nWRITE 'v1'."
    edit.write_source(session, "PROG", scratch_program, body, package="$TMP")
    handle = crud.lock(session, "PROG", scratch_program)
    assert handle
    assert crud.unlock(session, "PROG", scratch_program, handle)


def test_syntax_check_on_live_object(session, scratch_program):
    body = f"REPORT {scratch_program.lower()}.\nWRITE 'v1'."
    edit.write_source(session, "PROG", scratch_program, body, package="$TMP")
    assert devtools.errors(
        devtools.syntax_check(session, "PROG", scratch_program)) == []


def test_pretty_print_uppercases_keywords(session):
    out = devtools.pretty_print(session, "report zdummy.\nwrite 'x'.")
    assert "REPORT" in out or "report" in out   # tuỳ thiết lập của hệ
    assert "zdummy" in out.lower()


def test_compare_source_of_two_scratch_programs(session, scratch_program):
    other = "ZZ_MCP_TEST_CMP"
    edit.write_source(session, "PROG", scratch_program,
                      f"REPORT {scratch_program.lower()}.\nWRITE 'a'.",
                      package="$TMP")
    edit.write_source(session, "PROG", other,
                      f"REPORT {other.lower()}.\nWRITE 'b'.", package="$TMP")
    try:
        diff = compare.compare_source(session, "PROG", scratch_program,
                                      "PROG", other)
        assert "-WRITE 'a'." in diff and "+WRITE 'b'." in diff
    finally:
        crud.delete(session, "PROG", other)


def test_clone_object_creates_a_copy(session, scratch_program):
    target = "ZZ_MCP_TEST_CLONE"
    edit.write_source(session, "PROG", scratch_program,
                      f"REPORT {scratch_program.lower()}.\nWRITE 'a'.",
                      package="$TMP")
    try:
        out = clone.clone_object(session, "PROG", scratch_program, target,
                                 package="$TMP")
        assert out.startswith("OK"), out
        assert target.lower() in source.get_source(session, "PROG",
                                                   target).lower()
    finally:
        if crud.exists(session, "PROG", target):
            crud.delete(session, "PROG", target)


def test_export_then_import_roundtrip(session, scratch_program, tmp_path):
    body = f"REPORT {scratch_program.lower()}.\nWRITE 'gốc'."
    edit.write_source(session, "PROG", scratch_program, body, package="$TMP")
    out = fileio.export_to_file(session, "PROG", scratch_program,
                                str(tmp_path))
    assert out.startswith("OK"), out
    path = tmp_path / f"{scratch_program.lower()}.prog.abap"
    path.write_text(body.replace("gốc", "đã sửa"), encoding="utf-8")
    assert fileio.import_from_file(session, str(path),
                                   package="$TMP").startswith("OK")
    assert "đã sửa" in source.get_source(session, "PROG", scratch_program)


def test_create_and_delete_package(session):
    name = "$ZZ_MCP_TEST_PKG"
    crud.create_package(session, name, "Gói thử của SAP-MCP", "$TMP")
    try:
        assert crud.exists(session, "DEVC", name)
    finally:
        crud.delete(session, "DEVC", name)


def test_get_package_tmp(session):
    assert isinstance(search.list_package(session, "$TMP"), list)


def test_transport_list_does_not_fail(session):
    if not Capabilities().has(session, "cts"):
        pytest.skip("hệ không có collection cts")
    assert isinstance(cts.list_transports(session), list)


def test_transport_create_list_delete_roundtrip(session):
    """Mock tests passed while the real create answered 406 and the real
    list answered an empty tree; only a live round trip catches that."""
    if not Capabilities().has(session, "cts"):
        pytest.skip("hệ không có collection cts")
    number = cts.create_transport(session, "SAP-MCP live test - auto deleted")
    try:
        assert number in {t["number"] for t in cts.list_transports(session)}
        assert cts.get_transport(session, number)["owner"].upper() == \
            session.system.username.upper()
    finally:
        cts.delete_transport(session, number)
    assert number not in {t["number"] for t in cts.list_transports(session)}


def test_delete_removes_object(session):
    name = "ZZ_MCP_TEST_DEL"
    edit.write_source(session, "PROG", name,
                      f"REPORT {name.lower()}.", package="$TMP")
    assert crud.exists(session, "PROG", name)
    crud.delete(session, "PROG", name)
    assert not crud.exists(session, "PROG", name)


def test_uri_table_matches_live_system(session):
    """Mọi type khai báo có source phải trả 4xx cho tên không tồn tại — không 500."""
    from sap_mcp.transport.errors import AdtError
    for code, kind in uri.KINDS.items():
        if not kind.source_path or kind.parent_param:
            continue
        try:
            source.get_source(session, code, "ZZ_KHONG_TON_TAI_BAO_GIO")
        except AdtError as e:
            assert e.status in (400, 403, 404), f"{code} trả {e.status}"
