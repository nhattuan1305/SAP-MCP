# tests/unit/test_sform.py
"""Smart Form: parse/vẽ XML của SMARTFORMS, sửa XML, và cổng của WriteSmartForm.

XML mẫu rút gọn theo đúng hình dạng FB_CONVERT_FORM_TO_XML trả trên DEV 758.
"""
import pytest

from sap_mcp.adt import runner, sform

XML = b"""<?xml version="1.0" encoding="utf-8"?>
<sf:SMARTFORM xmlns:sf="urn:sap-com:SmartForms:2000:internal-structure"
 xmlns="urn:sap-com:sdixml-ifr:2000" sf:language="EN">
<HEADER><FORMNAME>ZSF_DEMO</FORMNAME><CAPTION>Booking</CAPTION>
<MASTERLANG>E</MASTERLANG><DEVCLASS>$TMP</DEVCLASS></HEADER>
<INTERFACE>
<item><IOTYPE>I</IOTYPE><NAME>OUTPUT_OPTIONS</NAME><TYPING>TYPE</TYPING>
<TYPENAME>SSFCOMPOP</TYPENAME><STANDARD>X</STANDARD></item>
<item><IOTYPE>T</IOTYPE><NAME>IM_BOOK</NAME><TYPING>TYPE</TYPING>
<TYPENAME>ZTTBOOK</TYPENAME></item>
</INTERFACE>
<GDATA><item><NAME>GS_BOOK</NAME><TYPING>TYPE</TYPING><TYPENAME>ZSBOOK</TYPENAME></item></GDATA>
<sf:VARHEADER><sf:item><PAGEFORMAT>DINA4</PAGEFORMAT><CPI>10.00</CPI><LPI>6.00</LPI>
<sf:PAGETREE><sf:NODE><NODETYPE>RP</NODETYPE><sf:SUCC><sf:item>
 <sf:NODE><NODETYPE>PA</NODETYPE>
  <sf:OBJ><sf:PAGE><NAME><INAME>%PAGE1</INAME></NAME><CAPTION>First</CAPTION>
   <NEXTPAGE><INAME>%PAGE1</INAME></NEXTPAGE><PAGEORTN>P</PAGEORTN></sf:PAGE></sf:OBJ>
  <sf:SUCC><sf:item>
   <sf:NODE><NODETYPE>WI</NODETYPE>
    <sf:OBJ><sf:WINDOW ID="409 "><NAME><INAME>MAIN</INAME></NAME>
     <CAPTION>Main Window</CAPTION><WTYPE>M</WTYPE>
     <sf:PROC_CTRL><sf:NODE><NODETYPE>RC</NODETYPE><sf:SUCC><sf:item>
      <sf:NODE><NODETYPE>TI</NODETYPE>
       <sf:OBJ><sf:TEXT><NAME><INAME>%TEXT1</INAME></NAME><CAPTION>Title</CAPTION>
        <TEXT><item><TDFORMAT>*</TDFORMAT><TDLINE>Email :</TDLINE></item></TEXT>
        <T_TEXT><item><FORMNAME>ZSF_DEMO</FORMNAME><TDLINE>Email :</TDLINE></item></T_TEXT>
       </sf:TEXT></sf:OBJ>
       <sf:COND><sf:CONDITION><NAME><INAME>%CONDITION1</INAME></NAME>
        <OCOND><LPAGE>X</LPAGE></OCOND></sf:CONDITION></sf:COND>
      </sf:NODE>
     </sf:item><sf:item>
      <sf:NODE><NODETYPE>SE</NODETYPE>
       <sf:OBJ><sf:SECTION><NAME><INAME>%LOOP1</INAME></NAME><CAPTION>Loop</CAPTION>
        <SECTTYPE>L</SECTTYPE><TABNAME>IM_BOOK</TABNAME><U_WIDTH>CM</U_WIDTH>
        <sf:WCOND><sf:item><sf:COP>EQ</sf:COP><sf:OP1>CARRID</sf:OP1>
         <sf:OP2>GS_BOOK-CARRID</sf:OP2><sf:ICON>@20@</sf:ICON></sf:item></sf:WCOND>
       </sf:SECTION></sf:OBJ>
       <sf:SUCC><sf:item><sf:NODE><NODETYPE>CO</NODETYPE>
        <sf:OBJ><sf:CODE><NAME><INAME>SUMS</INAME></NAME>
         <PLIST><item><OPD>GS_BOOK</OPD><OUTIN>I</OUTIN></item></PLIST>
         <CODE><item>* totals</item><item>  collect gs_book into gt.</item><item /></CODE>
        </sf:CODE></sf:OBJ></sf:NODE></sf:item></sf:SUCC>
      </sf:NODE>
     </sf:item></sf:SUCC></sf:NODE></sf:PROC_CTRL>
    </sf:WINDOW></sf:OBJ>
    <sf:OUTATTR><sf:OUTATTR><WLEFT>25.00</WLEFT><U_WLEFT>MM</U_WLEFT>
     <WTOP>7.00</WTOP><U_WTOP>CM</U_WTOP><WWIDTH>16.00</WWIDTH><U_WWIDTH>CM</U_WWIDTH>
     <WHEIGHT>20.00</WHEIGHT><U_WHEIGHT>CM</U_WHEIGHT></sf:OUTATTR></sf:OUTATTR>
   </sf:NODE>
  </sf:item></sf:SUCC>
 </sf:NODE>
</sf:item></sf:SUCC></sf:NODE></sf:PAGETREE></sf:item></sf:VARHEADER>
</sf:SMARTFORM>"""


def test_parse_walks_pages_windows_and_any_node_kind():
    form = sform.parse(XML)
    page = form["pages"][0]
    assert (page["type"], page["name"]) == ("PA", "%PAGE1")
    win = page["children"][0]
    assert win["name"] == "MAIN" and win["fields"]["WTYPE"] == "M"
    assert win["box"] == pytest.approx([2.5, 7.0, 16.0, 20.0])   # MM → cm
    text, loop = win["children"]                    # RC root is skipped
    assert text["lines"] == ["Email :"]
    assert text["cond"] == {"OCOND.LPAGE": "X"}
    assert loop["kind"] == "SECTION" and loop["fields"]["TABNAME"] == "IM_BOOK"
    assert "U_WIDTH" not in loop["fields"]
    assert loop["fields"]["WCOND"] == "[CARRID EQ GS_BOOK-CARRID]"
    code = loop["children"][0]
    assert code["kind"] == "CODE" and code["fields"]["PLIST"] == "[OPD=GS_BOOK,OUTIN=I]"
    assert code["fields"]["CODE"] == ["* totals", "  collect gs_book into gt."]


def test_render_draws_the_window_and_lists_the_tree():
    out = sform.render(sform.parse(XML))
    assert "┌ MAIN" in out
    assert "T IM_BOOK TYPE ZTTBOOK" in out
    assert "OUTPUT_OPTIONS" not in out              # standard parameters hidden
    assert "x=2.50 y=7.00 w=16.00 h=20.00 cm" in out
    assert "│ Email :" in out and "IF OCOND.LPAGE=X" in out
    assert "CODE:" in out and "│   collect gs_book into gt." in out
    assert "  ⋮" in out                             # identical rows collapsed


def test_edits_replace_every_match_and_keep_xml_valid():
    out, notes = sform.apply_edits(XML, [{"old": "<TDLINE>Email :</TDLINE>",
                                          "new": "<TDLINE>E-mail :</TDLINE>"}])
    assert out.count(b"E-mail :") == 2 and notes == ["edit 1: replaced 2 occurrence(s)"]
    with pytest.raises(ValueError, match="not found in XML"):
        sform.apply_edits(XML, [{"old": "<TDLINE>nope</TDLINE>", "new": ""}])
    with pytest.raises(ValueError, match="XML is invalid"):
        sform.apply_edits(XML, [{"old": "</HEADER>", "new": ""}])


def test_rename_and_language_and_name_check():
    copied = sform.rename(XML, "ZSF_DEMO", "ZSF_COPY")
    assert b"ZSF_DEMO" not in copied and copied.count(b"ZSF_COPY") == 2
    assert sform.language(XML) == "EN"
    assert sform.check_name(" zsf_x ") == "ZSF_X"
    with pytest.raises(ValueError):
        sform.check_name("Z' OR 1=1")


def test_write_xml_reads_fm_transport_and_warnings(monkeypatch):
    seen = {}

    def fake(session, action, values, payload=b"", timeout=None):
        seen.update(action=action, values=values, payload=payload)
        return f"{runner.OUT_OK}\nFM /1BCDWB/SF00000042\nCORR DEVK900001\nW %TEXT1: lech"

    monkeypatch.setattr(runner, "run_action", fake)
    out = sform.write_xml(None, "zsf_demo", XML, "zpkg", "devk900001", replace=True)
    assert out == {"fm": "/1BCDWB/SF00000042", "transport": "DEVK900001",
                   "messages": ["W %TEXT1: lech"]}
    assert seen["action"] == "SFORM_WRITE" and seen["payload"] == XML
    assert seen["values"] == {"PROG": "ZSF_DEMO", "DEVC": "ZPKG",
                              "CORR": "DEVK900001", "REPLACE": "X"}


# --- WriteSmartForm gates -----------------------------------------------------

@pytest.fixture
def tool(tmp_path, monkeypatch):
    from tests.unit.test_tools_debug import build
    from sap_mcp.tools import debug as debug_tools
    mcp, _ = build(tmp_path)
    calls = []
    monkeypatch.setattr(debug_tools.sform_mod, "read_xml", lambda s, n: XML)
    monkeypatch.setattr(debug_tools.sform_mod, "write_xml",
                        lambda *a, **k: calls.append((a, k)) or
                        {"fm": "/1BCDWB/SF1", "transport": "", "messages": []})
    return mcp.tools["WriteSmartForm"], calls, monkeypatch, debug_tools


def test_existing_form_needs_replace(tool):
    write, calls, mp, mod = tool
    mp.setattr(mod.sform_mod, "package", lambda s, n: "$TMP")
    assert "replace=True" in write("DEV", "ZSF_DEMO")
    assert not calls


def test_new_form_needs_a_package_and_copies_the_source(tool):
    write, calls, mp, mod = tool
    mp.setattr(mod.sform_mod, "package", lambda s, n: None)
    assert "package is required" in write("DEV", "ZSF_COPY", source="ZSF_DEMO")
    out = write("DEV", "ZSF_COPY", source="ZSF_DEMO", package="$TMP")
    assert out.startswith("OK: created ZSF_COPY"), out
    (args, kwargs), = calls
    assert b"ZSF_DEMO" not in args[2] and kwargs == {"replace": False}


def test_language_mismatch_is_refused(tool):
    write, calls, mp, mod = tool
    mp.setattr(mod.sform_mod, "package", lambda s, n: "$TMP")
    out = write("DEV", "ZSF_DEMO", replace=True,
                xml=XML.decode().replace('sf:language="EN"', 'sf:language="JA"'))
    assert "'DEV:JA'" in out and not calls


def test_standard_namespace_is_refused(tool):
    write, calls, mp, mod = tool
    mp.setattr(mod.sform_mod, "package", lambda s, n: "SSF")
    assert "Error" in write("DEV", "SF_EXAMPLE_01", replace=True)
    assert not calls
