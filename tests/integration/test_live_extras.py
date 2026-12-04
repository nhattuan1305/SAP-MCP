"""QuickFix, GetCdsDependencies, GetAnnotationChain, FindUser, ReadFeed,
SetSQLTrace, RunHttp trên hệ SAP thật.

QuickFix ghi một program tạm trong $TMP rồi xoá. SetSQLTrace bật trace cho
chính user đăng nhập và luôn tắt lại trong finally.
"""
import pytest

from sap_mcp.adt import cds, diagnostics as diag, edit, execute, feeds, quickfix
from sap_mcp.adt import query, source as source_mod, users

pytestmark = pytest.mark.integration


def _some_ddls(session) -> str:
    rows = query.run_query(
        session, "SELECT obj_name FROM tadir WHERE pgmid = 'R3TR' "
                 "AND object = 'DDLS' AND delflag = ' '", 1)["rows"]
    if not rows:
        pytest.skip("no CDS view on this system")
    return rows[0][0].strip()


def test_cds_dependencies_and_annotations(session):
    name = _some_ddls(session)
    tree = cds.dependency_tree(session, name)
    assert tree["name"]
    # The DDLS name is not always the entity name: only the call must work.
    assert isinstance(cds.annotation_chain(session, name), list)


def test_find_user_finds_the_logged_on_user(session, system):
    hits, total = users.find_users(session, system.username)
    assert total > 0
    assert system.username.upper() in [u for u, _ in hits]


def test_feed_catalog_and_one_feed(session):
    available = feeds.catalog(session)
    assert available, "the system offers no ABAP feed"
    assert isinstance(feeds.entries(session, available[0]["href"]), list)


def test_sql_trace_on_and_off(session, debug_system):
    try:
        state = diag.set_sql_trace(session, True)
        assert state["types"].get("sqlOn") is True
        assert state["filter"].get("traceUser") == debug_system.username.upper()
    finally:
        state = diag.set_sql_trace(session, False)
    assert state["types"].get("sqlOn") is False


def test_run_http_reads_a_service(session, debug_system):
    if debug_system.rfc_sysnr:
        pytest.skip("RunHttp needs an HTTP connection")
    out = execute.run_http(session, "GET", "/sap/bc/adt/discovery")
    assert out.startswith("HTTP 200"), out[:200]


def test_quick_fix_declares_a_variable(session, scratch_program):
    name = scratch_program
    ok = edit.write_source(session, "PROG", name,
                           f"REPORT {name.lower()}.\nWRITE 'x'.\n", package="$TMP")
    assert ok.startswith("OK"), ok
    broken = f"REPORT {name.lower()}.\nlv_total = 1.\nWRITE lv_total.\n"
    found = quickfix.proposals(session, "PROG", name, 2, source=broken)[2]
    assert found, "SAP proposed no quick fix for an undeclared variable"
    number = next((i for i, p in enumerate(found, 1)
                   if "lv_total" in p["name"].lower()), 1)
    out = quickfix.apply(session, "PROG", name, 2, number, source=broken)
    assert out.startswith("OK"), out
    assert "lv_total" in source_mod.get_source(session, "PROG", name).lower()
