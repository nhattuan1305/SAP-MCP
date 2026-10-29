# tests/integration/test_live_screen.py
"""GetScreen / CreateScreen trên hệ thật, với screen demo chuẩn của SAP."""
import pytest

from sap_mcp.adt import crud, edit, screen, source

pytestmark = pytest.mark.integration

DEMO, NR = "DEMO_DYNPRO_TABCONT_LOOP", "0100"
COPY = "ZZ_MCP_SCREEN_IT"


def test_read_and_draw_the_demo_screen(session, debug_system):
    s = screen.read(session, DEMO, NR)
    assert s["header"]["LINES"] and s["flow"], s["header"]
    drawn = screen.render(s)
    assert "← table control FLIGHTS" in drawn
    assert "DEMO_CONN-CITYFROM" in drawn and "LOOP WITH CONTROL FLIGHTS" in drawn
    assert [r[0] for r in screen.list_screens(session, DEMO)] == [NR]


@pytest.fixture
def copy_program(session):
    text = source.get_source(session, "PROG", DEMO)
    text = text.replace(DEMO.lower(), COPY.lower()).replace(DEMO, COPY)
    out = edit.write_source(session, "PROG", COPY, text, package="$TMP")
    assert out.startswith("OK"), out
    yield COPY
    if crud.exists(session, "PROG", COPY):
        crud.delete(session, "PROG", COPY)


def test_copy_of_the_demo_screen_round_trips(session, debug_system, copy_program):
    original = screen.read(session, DEMO, NR)
    original["header"]["PROGRAM"] = copy_program
    screen.insert(session, original)
    again = screen.read(session, copy_program, NR)
    # Generation fills DDIC flags (SET/GET_PARAM); compare the layout only.
    keys = ("CONT_NAME", "TYPE", "NAME", "LINE", "COLUMN", "VISLENGTH",
            "INPUT_FLD", "OUTPUT_FLD", "TC_HEADING")
    def layout(rows):
        return [tuple(r.get(k) for k in keys) for r in rows]
    assert layout(again["fields"]) == layout(original["fields"])
    assert again["flow"] == original["flow"]
    # A second insert must not overwrite: SAP refuses with ALREADY_EXISTS.
    with pytest.raises(ValueError, match="ALREADY_EXISTS"):
        screen.insert(session, original)
