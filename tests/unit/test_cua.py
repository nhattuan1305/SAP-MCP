# tests/unit/test_cua.py
"""GUI status merge and drawing; the base is a trimmed copy of what
RS_CUA_INTERNAL_FETCH returned for DEMO_DYNPRO_GUI_STATUS on NW 758."""
import pytest

from sap_mcp.adt import cua

BASE = {
    "ADM": {"ACTCODE": "000001", "MENCODE": "000005", "PFKCODE": "000001"},
    "STA": [{"CODE": "STATUS_100", "MODAL": "D", "ACTCODE": "000001",
             "PFKCODE": "000001", "BUTCODE": "0001", "INT_NOTE": "Demo"}],
    "FUN": [{"CODE": "BACK", "TEXTNO": "001", "TEXT_TYPE": "S", "FUN_TEXT": "Back"}],
    "MEN": [], "MTX": [], "ACT": [],
    "BUT": [{"PFK_CODE": "000001", "CODE": "0001", "NO": "01", "PFNO": "03"}],
    "PFK": [{"CODE": "000001", "PFNO": "03", "FUNCODE": "BACK", "FUNNO": "001"}],
    "SET": [{"STATUS": "STATUS_100", "FUNCTION": "BACK"}],
    "DOC": [], "TIT": [{"CODE": "100", "TEXT": "Demo"}], "BIV": [],
}


def test_add_status_takes_fresh_codes_and_reuses_functions():
    new = cua.add_status(BASE, {
        "status": "status_0200", "title_code": "0200", "title": "Two",
        "buttons": [{"fcode": "refresh", "text": "Refresh", "icon": "ICON_REFRESH"}]},
        {"ICON_REFRESH": "@42@"})
    assert new["ADM"]["PFKCODE"] == "000002" and new["ADM"]["MENCODE"] == "000006"
    sta = new["STA"][-1]
    assert (sta["CODE"], sta["PFKCODE"], sta["BUTCODE"]) == ("STATUS_0200", "000002", "0001")
    keys = {p["PFNO"]: p["FUNCODE"] for p in new["PFK"] if p["CODE"] == "000002"}
    assert keys == {"03": "BACK", "15": "EXIT", "12": "CANCEL", "05": "REFRESH"}
    assert [f["CODE"] for f in new["FUN"]].count("BACK") == 1      # reused
    refresh = next(f for f in new["FUN"] if f["CODE"] == "REFRESH")
    assert (refresh["TEXT_NAME"], refresh["ICON_ID"]) == ("ICON_REFRESH", "@42@")
    assert next(f for f in new["FUN"] if f["CODE"] == "EXIT")["TYPE"] == "E"
    assert {"CODE": "0200", "TEXT": "Two"} in new["TIT"]
    assert BASE["ADM"]["PFKCODE"] == "000001"                       # input untouched
    drawn = cua.render(new, "zp", "STATUS_0200")
    assert 'Toolbar: REFRESH "Refresh" ICON_REFRESH' in drawn
    assert "F3=BACK, Shift+F3=EXIT, F12=CANCEL" in drawn


def test_add_status_refuses_duplicates_and_unknown_icons():
    with pytest.raises(ValueError, match="already exists"):
        cua.add_status(BASE, {"status": "STATUS_100"}, {})
    with pytest.raises(ValueError, match="ICON_NOPE"):
        cua.add_status(BASE, {"status": "S2", "buttons": [
            {"fcode": "X", "text": "x", "icon": "ICON_NOPE"}]}, {})


def test_replace_drops_the_old_status_and_what_only_it_used():
    two = cua.add_status(BASE, {"status": "S2", "buttons": [
        {"fcode": "A", "text": "a"}, {"fcode": "B", "text": "b"}]}, {})
    again = cua.add_status(cua.drop_status(two, "s2"), {"status": "S2"}, {})
    assert [s["CODE"] for s in again["STA"]] == ["STATUS_100", "S2"]
    pfk = again["STA"][-1]["PFKCODE"]
    assert {p["CODE"] for p in again["PFK"]} == {"000001", pfk}   # old set gone
    assert not [b for b in again["BUT"] if b["PFK_CODE"] != "000001"]
    assert [r for r in again["SET"] if r["STATUS"] == "S2"] == [
        {"STATUS": "S2", "FUNCTION": f} for f in ("BACK", "EXIT", "CANCEL")]
    assert cua.drop_status(BASE, "NOPE") == BASE


def test_payload_round_trips():
    again = cua.parse(cua.to_xml(BASE))
    assert again["STA"][0]["PFKCODE"] == "000001"
    assert again["PFK"][0]["FUNCODE"] == "BACK" and again["ADM"]["MENCODE"] == "000005"
    assert cua.render(cua.parse(cua.to_xml({k: (v if k == "ADM" else [])
                                            for k, v in BASE.items()})), "zp") \
        == "ZP has no GUI status yet."
