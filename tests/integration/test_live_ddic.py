# tests/integration/test_live_ddic.py
"""DDIC create/update on a real system: TABL/STRU via WriteSource, DTEL/DOMA
via ddicwrite. Probe objects live in $TMP and are deleted before and after."""
import pytest

from sap_mcp.adt import crud, ddic, ddicwrite, devtools, edit, query

pytestmark = pytest.mark.integration

PKG = "$TMP"
TABL, STRU, DTEL, DOMA = ("ZMCP_TT_PROBE", "ZMCP_ST_PROBE", "ZMCP_DE_PROBE",
                          "ZMCP_DO_PROBE")
BAD_TABL, BAD_DTEL, BAD_DOMA = ("ZMCP_TT_BAD", "ZMCP_DE_BAD", "ZMCP_DO_BAD")
# Dependents first, so the domain is free to delete last.
PROBES = [("TABL", TABL), ("STRU", STRU), ("DTEL", DTEL), ("DOMA", DOMA),
          ("TABL", BAD_TABL), ("DTEL", BAD_DTEL), ("DOMA", BAD_DOMA)]

TABLE_SRC = """@EndUserText.label : 'MCP probe table'
@AbapCatalog.enhancement.category : #NOT_EXTENSIBLE
@AbapCatalog.tableCategory : #TRANSPARENT
@AbapCatalog.deliveryClass : #A
@AbapCatalog.dataMaintenance : #ALLOWED
define table zmcp_tt_probe {
  key client : abap.clnt not null;
  key id     : abap.numc(10) not null;
  text       : abap.char(40);
%s}
"""

STRUCT_SRC = """@EndUserText.label : 'MCP probe structure'
@AbapCatalog.enhancement.category : #NOT_EXTENSIBLE
define structure zmcp_st_probe {
  id   : abap.numc(10);
%s}
"""


def _drop_probes(session):
    for code, name in PROBES:
        try:
            if crud.exists(session, code, name):
                crud.delete(session, code, name)
        except Exception:  # cleanup must not hide the test result
            pass


@pytest.fixture(scope="module", autouse=True)
def clean(pool, system):
    with pool.use(system) as s:
        _drop_probes(s)
    yield
    with pool.use(system) as s:
        _drop_probes(s)


def rows(session, sql):
    return query.run_query(session, sql, 50)["rows"]


def assert_active(session, name):
    pending = [o for o in devtools.inactive_objects(session) if o["name"] == name]
    assert pending == [], f"{name} still inactive: {pending}"


def fields(session, name):
    return [r[0] for r in ddic.table_structure(session, name)["rows"]]


def test_table_create_then_update(session):
    out = edit.write_source(session, "TABL", TABL, TABLE_SRC % "", package=PKG)
    assert out.startswith("OK: created TABL"), out
    assert_active(session, TABL)
    assert fields(session, TABL) == ["CLIENT", "ID", "TEXT"]

    out = edit.write_source(session, "TABL", TABL,
                            TABLE_SRC % "  note       : abap.char(20);\n")
    assert out.startswith("OK: wrote TABL"), out
    assert_active(session, TABL)
    assert fields(session, TABL) == ["CLIENT", "ID", "TEXT", "NOTE"]


def test_structure_create_then_update(session):
    out = edit.write_source(session, "STRU", STRU,
                            STRUCT_SRC % "  text : abap.char(40);\n", package=PKG)
    assert out.startswith("OK: created STRU"), out
    assert_active(session, STRU)
    assert fields(session, STRU) == ["ID", "TEXT"]

    out = edit.write_source(session, "STRU", STRU,
                            STRUCT_SRC % "  text : abap.char(60);\n")
    assert out.startswith("OK: wrote STRU"), out
    assert ddic.table_structure(session, STRU)["rows"][1][3] == "60"


def test_structure_syntax_error_writes_nothing(session):
    out = edit.write_source(session, "STRU", STRU,
                            STRUCT_SRC % "  text abap.nonsense(1)\n")
    assert out.startswith("Error: STRU ZMCP_ST_PROBE has syntax errors"), out
    assert fields(session, STRU) == ["ID", "TEXT"]


def test_domain_create_then_update(session):
    out = ddicwrite.write_domain(session, DOMA, "MCP probe status", "CHAR", 1,
                                 fixed_values={"A": "Active", "I": "Inactive"},
                                 package=PKG)
    assert out.startswith("OK: created DOMA"), out
    assert_active(session, DOMA)
    assert rows(session, f"SELECT valpos, ddtext FROM dd07t WHERE domname = "
                         f"'{DOMA}' AND as4local = 'A' ORDER BY valpos") == [
        ["0001", "Active"], ["0002", "Inactive"]]

    out = ddicwrite.write_domain(session, DOMA, "MCP probe status", "CHAR", 2,
                                 fixed_values={"AC": "Active", "IN": "Inactive",
                                               "XX": "Unknown"},
                                 lowercase=True)
    assert out.startswith("OK: updated DOMA"), out
    assert_active(session, DOMA)
    assert rows(session, f"SELECT leng, outputlen, lowercase FROM dd01l WHERE "
                         f"domname = '{DOMA}' AND as4local = 'A'") == [
        ["000002", "000002", "X"]]
    assert rows(session, f"SELECT domvalue_l, ddtext FROM dd07t WHERE domname = "
                         f"'{DOMA}' AND as4local = 'A' ORDER BY valpos") == [
        ["AC", "Active"], ["IN", "Inactive"], ["XX", "Unknown"]]


def test_data_element_create_then_update(session):
    out = ddicwrite.write_data_element(
        session, DTEL, "MCP probe status", domain=DOMA,
        labels={"short": "Status", "medium": "Probe status"}, package=PKG)
    assert out.startswith("OK: created DTEL"), out
    assert_active(session, DTEL)
    assert rows(session, f"SELECT domname FROM dd04l WHERE rollname = '{DTEL}' "
                         f"AND as4local = 'A'") == [[DOMA]]
    assert rows(session, f"SELECT scrtext_s, scrtext_m, scrtext_l, reptext "
                         f"FROM dd04t WHERE rollname = '{DTEL}' AND as4local = 'A'"
                         f" AND ddlanguage = 'E'") == [
        ["Status", "Probe status", "MCP probe status", "MCP probe status"]]

    out = ddicwrite.write_data_element(session, DTEL, "MCP probe text",
                                       data_type="CHAR", length=30)
    assert out.startswith("OK: updated DTEL"), out
    assert_active(session, DTEL)
    assert rows(session, f"SELECT domname, datatype, leng FROM dd04l WHERE "
                         f"rollname = '{DTEL}' AND as4local = 'A'") == [
        ["", "CHAR", "000030"]]


def test_data_element_missing_domain_is_refused_before_writing(session):
    out = ddicwrite.write_data_element(session, DTEL, "x",
                                       domain="ZMCP_NO_SUCH_DOMA")
    assert out.startswith("Error: domain ZMCP_NO_SUCH_DOMA does not exist"), out
    assert_active(session, DTEL)
    out = ddicwrite.write_data_element(session, DTEL, "MCP probe text",
                                       data_type="CHAR", length=30)
    assert out.startswith("OK: updated DTEL"), out
    assert_active(session, DTEL)


def assert_gone(session, code, name):
    assert not crud.exists(session, code, name), f"{code} {name} was left behind"
    assert_active(session, name)


def test_new_table_with_syntax_errors_leaves_nothing(session):
    src = TABLE_SRC.replace("zmcp_tt_probe", BAD_TABL.lower())
    out = edit.write_source(session, "TABL", BAD_TABL,
                            src % "  bad        : abap.foo(1);\n", package=PKG)
    assert out.startswith(f"Error: TABL {BAD_TABL} has syntax errors"), out
    assert "Nothing was left behind" in out
    assert_gone(session, "TABL", BAD_TABL)


@pytest.mark.parametrize("kwargs,expected", [
    ({"data_type": "FOO", "length": 5}, "unknown DDIC data type 'FOO'"),
    ({"data_type": "CHAR", "length": 1, "fixed_values": {"AB": "x"}},
     "longer than the domain length 1"),
])
def test_bad_domain_input_writes_nothing(session, kwargs, expected):
    out = ddicwrite.write_domain(session, BAD_DOMA, "MCP bad", package=PKG,
                                 **kwargs)
    assert out.startswith("Error:") and expected in out, out
    assert_gone(session, "DOMA", BAD_DOMA)


def test_new_domain_that_fails_activation_is_rolled_back(session):
    out = ddicwrite.write_domain(session, BAD_DOMA, "MCP bad", "NUMC", 300,
                                 package=PKG)
    assert "activation failed" in out and "Rolled back" in out, out
    assert_gone(session, "DOMA", BAD_DOMA)


def test_existing_domain_failed_update_reports_inactive_version(session):
    assert ddicwrite.write_domain(session, BAD_DOMA, "MCP bad", "CHAR", 2,
                                  package=PKG).startswith("OK")
    out = ddicwrite.write_domain(session, BAD_DOMA, "MCP bad", "NUMC", 300)
    assert "activation failed" in out and "INACTIVE version" in out, out
    out = ddicwrite.write_domain(session, BAD_DOMA, "MCP bad", "CHAR", 2)
    assert out.startswith("OK: updated DOMA"), out
    assert_active(session, BAD_DOMA)
    crud.delete(session, "DOMA", BAD_DOMA)


def test_data_element_on_missing_domain_writes_nothing(session):
    out = ddicwrite.write_data_element(session, BAD_DTEL, "MCP bad",
                                       domain="ZMCP_NO_SUCH_DOMA", package=PKG)
    assert out.startswith("Error: domain ZMCP_NO_SUCH_DOMA does not exist"), out
    assert_gone(session, "DTEL", BAD_DTEL)
