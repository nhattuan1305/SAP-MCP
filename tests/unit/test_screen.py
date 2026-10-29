# tests/unit/test_screen.py
"""CreateScreen payload, its checks, and the ASCII drawing of GetScreen."""
import base64

import pytest

from sap_mcp.adt import runner, screen

FLOW = ("PROCESS BEFORE OUTPUT.\n  LOOP WITH CONTROL tc.\n    MODULE fill.\n"
        "  ENDLOOP.\nPROCESS AFTER INPUT.\n  LOOP WITH CONTROL tc.\n  ENDLOOP.")


def spec(**over):
    s = {"program": "zprog", "screen": "100", "lines": 10, "columns": 60,
         "okcode": "ok_code",
         "elements": [
             {"type": "text", "name": "lbl", "text": "Air line", "line": 1, "column": 1},
             {"type": "input", "name": "gv_x", "line": 1, "column": 12, "length": 3},
             {"type": "button", "name": "btn", "text": "Go", "fcode": "go",
              "line": 1, "column": 20}],
         "table_controls": [{"name": "tc", "line": 3, "column": 1, "length": 40,
                             "height": 6, "title": "Rows",
                             "columns": [{"name": "WA-A", "heading": "Col A",
                                          "length": 5, "dict": True},
                                         {"name": "WA-B", "length": 8, "input": True}]}],
         "flow_logic": FLOW}
    s.update(over)
    return s


def test_build_maps_the_spec_to_rpy_rows():
    b = screen.build(spec())
    assert b["header"]["SCREEN"] == "0100" and b["header"]["LINES"] == "010"
    f = {(x["NAME"], x["TYPE"]): x for x in b["fields"]}
    assert f[("LBL", "TEXT")]["TEXT"] == "Air_line"           # SAP stores '_'
    assert f[("GV_X", "TEMPLATE")]["INPUT_FLD"] == "X"
    assert f[("BTN", "PUSH")]["PUSH_FCODE"] == "GO"
    assert f[("OK_CODE", "OKCODE")]["CONT_TYPE"] == "SCREEN"
    # Own heading on a dict column: unbound, and renamed so it does not clash
    # with the bound WA-A template (generation error "defined differently").
    head = f[("TC_H01", "TEXT")]
    assert head["TC_HEADING"] == "X" and head["COLUMN"] == "001"
    assert head["FROM_DICT"] == "" and head["TEXT"] == "Col_A"
    assert f[("WA-B", "TEXT")]["TEXT"] == "WA-B"      # no heading, not dict
    assert f[("WA-A", "TEMPLATE")]["FROM_DICT"] == "X"
    assert f[("WA-A", "TEMPLATE")]["OUTPUTONLY"] == "X"
    assert f[("WA-B", "TEMPLATE")]["INPUT_FLD"] == "X"
    tc = b["containers"][1]
    assert tc["TYPE"] == "TABLE_CTRL" and tc["TC_TITLE"] == "X"


@pytest.mark.parametrize("change, message", [
    ({"elements": [{"type": "input", "name": "a", "line": 1, "column": 58,
                    "length": 5}]}, "does not fit"),
    ({"elements": [{"type": "text", "name": "a", "text": "xx", "line": 4,
                    "column": 2}]}, "overlaps"),
    ({"flow_logic": "PROCESS BEFORE OUTPUT.\nPROCESS AFTER INPUT."},
     "WITH CONTROL TC"),
    ({"elements": [{"type": "radio", "name": "a", "line": 1, "column": 1}]},
     "unsupported"),
    ({"program": "Z PROG"}, "program"),
])
def test_validation_says_what_is_wrong(change, message):
    with pytest.raises(ValueError, match=message):
        screen.build(spec(**change))


def test_payload_round_trips_and_draws():
    b = screen.build(spec())
    again = screen.parse(screen.to_xml(b))
    assert again["header"] == b["header"]
    assert again["fields"] == b["fields"]
    drawn = screen.render(again)
    lines = drawn.splitlines()
    assert lines[1].startswith("  1  Air line   ___     Go")
    assert "┌ Rows" in drawn and "← table control TC" in drawn
    assert "Col A" in drawn and "....." in drawn and "________" in drawn
    assert "OK code: OK_CODE" in drawn
    assert "LOOP WITH CONTROL tc." in drawn


def test_tabstrip_custom_control_and_standard_flow_forms():
    b = screen.build({
        "program": "zp", "screen": "100", "lines": 24, "columns": 120,
        "tabstrips": [{"name": "ts", "line": 3, "column": 1, "length": 100,
                       "height": 15, "area": "sub",
                       "tabs": [{"text": "One", "fcode": "T1"},
                                {"text": "Two", "fcode": "T2"}]}],
        "custom_controls": [{"name": "cc_alv", "line": 19, "column": 1,
                             "length": 60, "height": 5}],
        # Chained form, as DEMO_DYNPRO_SUBSCREENS writes it.
        "flow_logic": "PROCESS BEFORE OUTPUT.\n  CALL SUBSCREEN: sub INCLUDING "
                      "sy-repid gv_nr.\nPROCESS AFTER INPUT.\n  CALL SUBSCREEN sub."})
    kinds = {c["NAME"]: c for c in b["containers"]}
    assert kinds["TS"]["TYPE"] == "STRIP_CTRL"
    sub = kinds["SUB"]          # 2 down, 1 right, 3 smaller (DEMO_DYNPRO_TABSTRIP)
    assert (sub["TYPE"], sub["ELEMENT_OF"], sub["LINE"], sub["COLUMN"],
            sub["LENGTH"], sub["HEIGHT"]) == ("SUBSCREEN", "TS", "005", "002",
                                             "097", "012")
    assert kinds["CC_ALV"]["TYPE"] == "CUST_CTRL"
    tabs = [f for f in b["fields"] if f["CONT_TYPE"] == "STRIP_CTRL"]
    assert [(t["COLUMN"], t["PUSH_FCODE"], t["REF_FIELD"]) for t in tabs] == [
        ("001", "T1", "SUB"), ("002", "T2", "SUB")]
    drawn = screen.render(screen.parse(screen.to_xml(b)))
    assert "[One][Two]" in drawn and "CUST_CTRL CC_ALV 19,1 box 60x5" in drawn
    # LOOP AT itab variant: WITH CONTROL only in PBO, bare LOOP AT in PAI.
    screen.build(spec(flow_logic="PROCESS BEFORE OUTPUT.\n  LOOP AT it INTO wa "
                                 "WITH CONTROL tc.\n  ENDLOOP.\nPROCESS AFTER "
                                 "INPUT.\n  LOOP AT it.\n  ENDLOOP."))
    with pytest.raises(ValueError, match="CALL SUBSCREEN"):
        screen.build({"program": "zp", "screen": "100", "lines": 20,
                      "columns": 80,
                      "subscreens": [{"name": "a1", "line": 1, "column": 1,
                                      "length": 20, "height": 5}],
                      "flow_logic": "PROCESS BEFORE OUTPUT.\nPROCESS AFTER INPUT."})


def test_new_element_kinds_follow_the_sap_demos():
    b = screen.build(spec(
        elements=[{"type": "button", "name": "b1", "text": "Show", "icon": "icon_display",
                   "fcode": "show", "line": 1, "column": 30},
                  {"type": "checkbox", "name": "c1", "text": "Only open", "line": 2,
                   "column": 50},
                  {"type": "dropdown", "name": "d1", "line": 1, "column": 42,
                   "length": 3, "visible_length": 12, "fcode": "pick"},
                  {"type": "icon", "name": "i1", "line": 2, "column": 44},
                  {"type": "frame", "name": "f1", "text": "Box", "line": 8,
                   "column": 43, "length": 15, "height": 4}],
        lines=14,
        radio_groups=[{"line": 9, "column": 45, "fcode": "R",
                       "buttons": [{"name": "r1", "text": "One"},
                                   {"name": "r2", "text": "Two"}]}],
        table_controls=[]))
    f = {x["NAME"]: x for x in b["fields"]}
    assert (f["B1"]["ICON_NAME"], f["B1"]["WITH_ICON"], f["B1"]["LENGTH"]) == (
        "ICON_DISPLAY", "X", "008")                       # 4 columns for the icon
    assert f["C1"]["TEXT"] == "Only_open" and f["C1"]["LENGTH"] == "011"
    assert f["D1"]["DROPDOWN"] == "L" and f["D1"]["VISLENGTH"] == "012"
    assert f["I1"]["WITH_ICON"] == "X" and f["F1"]["TYPE"] == "FRAME"
    assert [f["R1"]["LINE"], f["R2"]["LINE"]] == ["009", "010"]
    assert {c["TYPE"] for c in b["containers"]} >= {"RADIOGROUP"}
    drawn = screen.render(screen.parse(screen.to_xml(b)))
    assert "[◆ Show]" in drawn and "☐ Only open" in drawn and "○ One" in drawn
    assert "▼" in drawn and "┌ Box" in drawn


def test_json_round_trip_through_raw_rows():
    original = screen.build(spec())
    again = screen.build(screen.to_json(screen.parse(screen.to_xml(original))))
    keys = ("CONT_NAME", "TYPE", "NAME", "LINE", "COLUMN", "VISLENGTH")
    assert [tuple(r[k] for k in keys) for r in again["fields"]] == \
        [tuple(r[k] for k in keys) for r in original["fields"]]
    assert again["header"]["PROGRAM"] == "ZPROG"
    with pytest.raises(ValueError, match="does not exist in SAP"):
        screen.build({**spec(), "raw_fields": [{"TYPE": "TEXT", "NAME": "X",
                                                "COLOR": "red"}]})


def test_action_args_carry_the_payload_in_base64_lines():
    payload = ("x" * 500 + " trailing space ").encode()
    args = runner.build_action_args("abcd1234", "SCREEN_INSERT",
                                    {"CORR": "S4HK900001"}, payload)
    lines = [ln for ln in args.splitlines() if ln.startswith(runner.MARK)]
    assert f"{runner.MARK} ACTION SCREEN_INSERT" in lines
    data = "".join(ln.split(" ", 2)[2] for ln in lines if " DATA " in ln)
    assert base64.b64decode(data) == payload
    assert all(len(ln) <= 255 for ln in args.splitlines())
    with pytest.raises(ValueError):
        runner.build_action_args("abcd1234", "X", {"PROG": "A B"})


def test_long_flow_lines_are_split_to_fit_char72():
    # One line over 72 chars fails the insert with CX_XSLT_DESERIALIZATION_ERROR.
    loop = ("  LOOP AT gt_flight_items INTO gs_flight_item WITH CONTROL tc "
            "CURSOR tc-current_line.  \" fill rows 'a b'")
    note = "* " + "word " * 20
    flow = FLOW.replace("  LOOP WITH CONTROL tc.", loop, 1) + "\n" + note
    b = screen.build(spec(flow_logic=flow))
    assert all(len(ln) <= screen.FLOW_WIDTH for ln in b["flow"])
    assert "  LOOP AT gt_flight_items INTO gs_flight_item WITH CONTROL tc CURSOR" in b["flow"]
    assert "    tc-current_line." in b["flow"]
    assert "  \" fill rows 'a b'" in b["flow"]
    # Comment pieces stay comments; nothing is lost.
    tail = [ln for ln in b["flow"] if ln.startswith("*")]
    assert len(tail) == 2 and " ".join(tail).split().count("word") == 20
    assert screen.build(spec())["flow"] == FLOW.splitlines()  # short: untouched
    with pytest.raises(ValueError, match="cannot be wrapped"):
        screen.build(spec(flow_logic=FLOW + "\n  MODULE " + "x" * 80 + "."))


def test_fields_not_declared_in_the_program_are_found(monkeypatch):
    from sap_mcp.adt import source
    texts = {"ZPROG": "REPORT zprog.\nINCLUDE ztop.\n* DATA gv_comment.\n"
                      "DATA gv_name TYPE c LENGTH 20. \" DATA gv_note\n",
             "ZTOP": "DATA: gv_inc TYPE c,\n      gv_chk TYPE c.\nTABLES sflight.\n"}
    monkeypatch.setattr(source, "get_source", lambda s, kind, name: texts[name])
    built = screen.build(spec(program="ZPROG", okcode="", table_controls=[], elements=[
        {"type": "input", "name": n, "line": i, "column": 1, "length": 5}
        for i, n in enumerate(["GV_NAME", "GV_INC", "GV_COMMENT", "GV_NOTE"], 1)]
        + [{"type": "text", "name": "LABEL_ONLY", "line": 9, "column": 1, "text": "x"}]))
    assert screen.undeclared_fields(None, built) == ["GV_COMMENT", "GV_NOTE"]

    def broken(s, kind, name):
        raise RuntimeError("no source")
    monkeypatch.setattr(source, "get_source", broken)
    assert screen.undeclared_fields(None, built) is None
