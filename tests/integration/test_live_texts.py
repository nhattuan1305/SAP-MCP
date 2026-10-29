"""Live checks for text elements and message classes.

Creates its own probe objects in $TMP and deletes them at the end.
"""
import pytest

from sap_mcp.adt import crud, devtools, edit, msgclass, query, textelements

pytestmark = pytest.mark.integration

PROG = "ZMCP_TXT_PROBE"
CLAS = "ZCL_MCP_TXT_PROBE"
FUGR = "ZMCP_TXT_FG"
MSAG = "ZMCP_MSG_PROBE"

PROG_SRC = """REPORT zmcp_txt_probe.
TABLES mara.
SELECT-OPTIONS: s_matnr FOR mara-matnr,
                s_mtart FOR mara-mtart.
PARAMETERS p_max TYPE i DEFAULT 10.
START-OF-SELECTION.
  MESSAGE TEXT-001 TYPE 'S'.
"""

CLAS_SRC = """CLASS zcl_mcp_txt_probe DEFINITION PUBLIC FINAL CREATE PUBLIC.
  PUBLIC SECTION.
    METHODS run RETURNING VALUE(r) TYPE string.
ENDCLASS.
CLASS zcl_mcp_txt_probe IMPLEMENTATION.
  METHOD run.
    r = TEXT-001.
  ENDMETHOD.
ENDCLASS.
"""


@pytest.fixture(scope="module")
def s(pool, system):
    with pool.use(system) as session:
        for kind, name in (("PROG", PROG), ("CLAS", CLAS), ("FUGR", FUGR),
                           ("MSAG", MSAG)):
            if crud.exists(session, kind, name):
                crud.delete(session, kind, name)
        assert edit.write_source(session, "PROG", PROG, PROG_SRC,
                                 package="$TMP").startswith("OK")
        assert edit.write_source(session, "CLAS", CLAS, CLAS_SRC,
                                 package="$TMP").startswith("OK")
        crud.create(session, "FUGR", FUGR, "$TMP", description="MCP text probe")
        assert devtools.activate(session, [("FUGR", FUGR, None)]) == []
        yield session
        for kind, name in (("PROG", PROG), ("CLAS", CLAS), ("FUGR", FUGR),
                           ("MSAG", MSAG)):
            try:
                crud.delete(session, kind, name)
            except Exception:  # teardown must not hide the test result
                pass


def texts(state, kind):
    return {e["key"]: e["text"] for e in state[kind]}


def inactive(session, name):
    return [o for o in devtools.inactive_objects(session)
            if o["name"].startswith(name)]


def test_program_text_elements_merge_and_activate(s):
    first = textelements.write(s, "PROG", PROG,
                               selections={"P_MAX": "Max rows"},
                               symbols={"001": "No stock found"})
    assert first.startswith("OK"), first

    result = textelements.write(s, "PROG", PROG,
                                selections={"S_MATNR": "Material",
                                            "s_mtart": "Material type"},
                                symbols={"002": "Second symbol"})
    assert result.startswith("OK"), result

    state = textelements.read(s, "PROG", PROG)
    assert texts(state, "selections") == {"P_MAX": "Max rows",
                                          "S_MATNR": "Material",
                                          "S_MTART": "Material type"}
    assert texts(state, "symbols") == {"001": "No stock found",
                                       "002": "Second symbol"}
    assert inactive(s, PROG) == []


def test_unknown_selection_is_rejected_and_nothing_written(s):
    before = textelements.read(s, "PROG", PROG)
    result = textelements.write(s, "PROG", PROG,
                                selections={"S_WERKS": "Plant"},
                                symbols={"009": "never"})
    assert result.startswith("Error:") and "S_WERKS" in result
    assert textelements.read(s, "PROG", PROG)["symbols"] == before["symbols"]


def test_too_long_selection_text_reports_sap_reason(s):
    result = textelements.write(s, "PROG", PROG,
                                selections={"P_MAX": "x" * 31})
    assert result.startswith("Error:") and "30" in result
    assert inactive(s, PROG) == []


def test_class_symbols(s):
    assert textelements.write(s, "CLAS", CLAS,
                              selections={"X": "y"}).startswith("Error:")
    result = textelements.write(s, "CLAS", CLAS, symbols={"001": "Class text"})
    assert result.startswith("OK"), result
    assert texts(textelements.read(s, "CLAS", CLAS),
                 "symbols") == {"001": "Class text"}
    assert inactive(s, CLAS) == []


def test_function_group_symbols(s):
    result = textelements.write(s, "FUGR", FUGR, symbols={"001": "Group text"})
    assert result.startswith("OK"), result
    assert texts(textelements.read(s, "FUGR", FUGR),
                 "symbols") == {"001": "Group text"}
    assert inactive(s, FUGR) == []


def test_message_class_create_update_never_delete(s):
    assert msgclass.show(s, MSAG).startswith("Error:")
    assert msgclass.write(s, MSAG, {"001": "x"}).startswith("Error:")

    created = msgclass.write(s, MSAG, {"001": "No stock found",
                                       "002": "Plant &1 not allowed"},
                             description="MCP probe", package="$TMP")
    assert created.startswith("OK: created"), created

    updated = msgclass.write(s, MSAG, {"001": "No stock found for &1",
                                       "003": "Third", "004": "z" * 73})
    assert updated.startswith("OK: wrote"), updated

    mc = msgclass.read(s, MSAG)
    assert mc["description"] == "MCP probe"
    assert {no: m["text"] for no, m in mc["messages"].items()} == {
        "001": "No stock found for &1", "002": "Plant &1 not allowed",
        "003": "Third", "004": "z" * 73}

    rows = query.run_query(
        s, f"SELECT msgnr, text FROM t100 WHERE arbgb = '{MSAG}' "
           f"AND sprsl = '{s.system.language[:1]}'")
    assert "Third" in str(rows)
