# tests/unit/test_runner.py
import httpx
import pytest

from sap_mcp.adt import runner
from sap_mcp.tools import format as fmt
from sap_mcp.config.registry import System
from sap_mcp.transport.session import AdtSession

SYS = System.from_dict("DEV", {"url": "https://sap:44300", "username": "U",
                               "allow_write": True})

TOKEN = "0123456789abcdef"


def out_with_token(rest: str, token: str = TOKEN) -> str:
    return f"{runner.OUT_TOKEN} {token}\n{rest}"


def test_template_carries_a_version_marker():
    """Server phải biết class trên hệ có cũ hơn template không mà vá lại.
    Không có mốc phiên bản thì một class cũ sẽ chạy sai âm thầm."""
    assert runner.VERSION in runner.template()


def test_template_never_mentions_a_concrete_report():
    """Cả điểm của bản 2: class là TỔNG QUÁT. Một tên report lọt vào template
    nghĩa là ai đó lại nhét tham số vào mã, và class phải sửa mỗi lần chạy."""
    body = runner.template().lower()
    assert "submit (mv_report)" in body
    assert "zpg_demo" not in body
    assert "with selection-table mt_sel" in body


def test_template_reads_its_arguments_at_runtime():
    body = runner.template()
    assert "READ REPORT c_args" in body
    assert runner.ARGS_NAME in body
    assert runner.MARK in body


def test_template_dispatches_the_log_actions():
    body = runner.template()
    assert "WHEN 'APPLOG'." in body and "WHEN 'JOBLOG'." in body
    assert "'BAL_DB_LOAD'" in body and "'BP_JOBLOG_READ'" in body
    # ABAP string templates need the escape itself, not a raw TAB character.
    assert "|LOG\\t{" in body and "\t" not in body


def test_template_lines_fit_abap_source():
    assert max(len(ln) for ln in runner.template().splitlines()) < 255


def test_template_blocks_alv_from_displaying():
    """Report kết thúc bằng ALV sẽ dump trong phiên external nếu không chặn."""
    body = runner.template()
    assert "cl_salv_bs_runtime_info=>set(" in body
    assert "display  = abap_false" in body or "display = abap_false" in body
    assert "get_data_ref" in body


def test_needs_install_when_class_is_missing():
    def handler(request):
        return httpx.Response(404)

    s = AdtSession(SYS, transport=httpx.MockTransport(handler))
    assert runner.needs_install(s) is True


def test_needs_install_when_version_marker_is_old():
    def handler(request):
        return httpx.Response(200, content=b"CLASS zcl_mcp_runner ... sap-mcp-runner/0")

    s = AdtSession(SYS, transport=httpx.MockTransport(handler))
    assert runner.needs_install(s) is True


def test_no_install_when_version_matches():
    body = runner.template().encode("utf-8")

    def handler(request):
        return httpx.Response(200, content=body)

    s = AdtSession(SYS, transport=httpx.MockTransport(handler))
    assert runner.needs_install(s) is False


# --- file tham số ---

def mcp_lines(args: str) -> list[str]:
    return [ln[len(runner.MARK) + 1:] for ln in args.splitlines()
            if ln.startswith(runner.MARK)]


def test_args_program_is_only_comments():
    """Chương trình tham số không được chứa lệnh nào: có lệnh là có cú pháp
    hỏng được, mà nó bị ghi lại trước MỖI lần chạy."""
    args = runner.build_args(TOKEN, "ZPG_DEMO_AI",
                             parameters={"S_BUKRS": ["1000", "2000"]})
    body = [ln for ln in args.splitlines()[1:] if ln.strip()]
    assert all(ln.startswith("*") for ln in body), body
    assert args.splitlines()[0] == f"REPORT {runner.ARGS_NAME.lower()}."


def test_args_carry_report_and_token():
    lines = mcp_lines(runner.build_args(TOKEN, "zpg_demo_ai"))
    assert f"TOKEN {TOKEN}" in lines
    assert "REPORT ZPG_DEMO_AI" in lines


def test_select_option_gets_kind_s_not_p():
    """vsp hardcode kind='P' nên select-option bị truyền sai kiểu.
    S_* là select-option: cần kind='S' kèm sign và option."""
    lines = mcp_lines(runner.build_args(TOKEN, "ZPG_DEMO_AI",
                                        parameters={"S_BUKRS": "1000"}))
    assert "SEL S_BUKRS S I EQ" in lines
    assert "LOW 1000" in lines


def test_parameter_gets_kind_p():
    lines = mcp_lines(runner.build_args(TOKEN, "ZPG_DEMO_AI",
                                        parameters={"P_DATE": "20260101"}))
    assert "SEL P_DATE P I EQ" in lines


def test_range_value_becomes_between():
    lines = mcp_lines(runner.build_args(TOKEN, "ZPG_DEMO_AI",
                                        parameters={"S_BUKRS": ["1000", "2000"]}))
    assert "SEL S_BUKRS S I BT" in lines
    assert "LOW 1000" in lines and "HIGH 2000" in lines


def test_variant_uses_selection_set():
    assert "VARIANT STANDARD" in mcp_lines(
        runner.build_args(TOKEN, "ZPG_DEMO_AI", variant="STANDARD"))


def test_max_rows_is_carried():
    assert "MAX 25" in mcp_lines(
        runner.build_args(TOKEN, "ZPG_DEMO_AI", max_rows=25))


def test_default_max_rows_matches_the_template_declaration():
    """Không truyền MAX thì giới hạn là giá trị khai báo sẵn trong class. Hai
    chỗ lệch nhau là max_rows mặc định sai âm thầm."""
    assert f"VALUE {runner.DEFAULT_MAX_ROWS}." in runner.template()
    assert f"MAX {runner.DEFAULT_MAX_ROWS}" in mcp_lines(
        runner.build_args(TOKEN, "ZPG_DEMO_AI"))


def test_no_agent_value_ever_becomes_abap_code():
    """Bản 1 nhúng giá trị vào literal ABAP nên phải escape dấu nháy. Bản 2
    không sinh mã từ giá trị nào cả — giá trị nằm trên dòng chú thích và tới
    SAP qua bảng RSPARAMS. Đây là điều phải giữ, không phải điều tình cờ."""
    nasty = "a' ). DELETE FROM t001. \"("
    args = runner.build_args(TOKEN, "ZPG_DEMO_AI", parameters={"P_X": nasty})
    for line in args.splitlines():
        if nasty in line:
            assert line.startswith(f"{runner.MARK} LOW "), line
            break
    else:
        raise AssertionError("giá trị biến mất khỏi file tham số")
    assert f"LOW {nasty}" in mcp_lines(args)


def test_newline_in_a_value_is_refused():
    """Xuống dòng là thứ DUY NHẤT phá được định dạng: nó đẻ ra một dòng tham
    số giả mà SAP sẽ đọc như thật."""
    with pytest.raises(ValueError, match="line breaks"):
        runner.build_args(TOKEN, "ZPG_DEMO_AI",
                          parameters={"P_X": f"1000\n{runner.MARK} REPORT RSUSR003"})


def test_too_long_a_value_is_refused_not_truncated():
    """RSPARAMS-LOW là CHAR45. Cắt cụt trong im lặng là lọc sai mà không ai biết."""
    with pytest.raises(ValueError, match="RSPARAMS"):
        runner.build_args(TOKEN, "ZPG_DEMO_AI", parameters={"P_X": "x" * 46})


def test_report_name_is_validated():
    with pytest.raises(ValueError):
        runner.build_args(TOKEN, "khong hop le!")


def test_variant_together_with_parameters_is_refused():
    """Ban cu bo im lang tham so khi co variant. Bo im lang la tra ve du lieu
    loc sai ma khong ai biet."""
    with pytest.raises(ValueError, match="variant"):
        runner.build_args(TOKEN, "ZPG_DEMO_AI", parameters={"S_BUKRS": "1000"},
                          variant="STANDARD")


# --- đọc kết quả ---

def test_parse_rows_reads_header_and_data():
    out = out_with_token("MCP-ROWS 3\nBUKRS\tBUTXT\n1000\tCong ty A\n2000\tCong ty B")
    r = runner.parse_output(out, TOKEN)
    assert r["total"] == 3
    assert r["columns"] == ["BUKRS", "BUTXT"]
    assert r["rows"] == [["1000", "Cong ty A"], ["2000", "Cong ty B"]]
    assert r["truncated"] is True          # total 3 nhưng chỉ có 2 dòng


def test_parse_rows_splits_heading_from_column_name():
    """Dynamic ALV columns (M00001...) carry their set_long_text heading."""
    out = out_with_token("MCP-ROWS 1\nM00001 Doanh thu T1\tBUKRS\n5\t1000")
    r = runner.parse_output(out, TOKEN)
    assert r["columns"] == ["M00001", "BUKRS"]
    assert r["headings"] == ["Doanh thu T1", ""]
    text = fmt.report_result({"report": "Z1", **r})
    assert "M00001 (Doanh thu T1)\tBUKRS" in text


def test_parse_not_truncated_when_all_rows_present():
    out = out_with_token("MCP-ROWS 2\nBUKRS\n1000\n2000")
    assert runner.parse_output(out, TOKEN)["truncated"] is False


def test_parse_report_without_alv():
    r = runner.parse_output(out_with_token("MCP-NOALV"), TOKEN)
    assert r["total"] == 0 and r["rows"] == [] and r["error"] == ""


def test_parse_error_from_abap():
    r = runner.parse_output(out_with_token("MCP-ERROR Division by zero"), TOKEN)
    assert r["error"] == "Division by zero"


def test_stale_token_is_an_error_not_silent_wrong_data():
    """Ghi tham số hỏng mà vẫn chạy tiếp thì report chạy bằng THAM SỐ CŨ rồi
    kết quả được gắn nhãn của lần hỏi mới — agent nhận dữ liệu của lần khác
    dưới đúng cái tên nó vừa hỏi."""
    out = out_with_token("MCP-ROWS 1\nA\n1", token="deadbeefdeadbeef")
    r = runner.parse_output(out, TOKEN)
    assert r["error"] and "token" in r["error"]
    assert r["rows"] == []


def test_missing_token_is_an_error():
    r = runner.parse_output("MCP-ROWS 1\nA\n1", TOKEN)
    assert r["error"]


def test_values_are_xml_unescaped():
    """classrun tra ve text da escape XML: mot o co gia tri that la
    'Lagerort WM&HU' se ve thanh 'WM&amp;HU'. Do duoc tren NW 758 o Task 1.
    Khong giai escape thi du lieu ALV sai am tham."""
    out = out_with_token("MCP-ROWS 1\n"
                         "BUKRS\tBUTXT\n"
                         "1000\tLagerort WM&amp;HU &lt;test&gt;")
    r = runner.parse_output(out, TOKEN)
    assert r["rows"] == [["1000", "Lagerort WM&HU <test>"]]


def test_unmarked_output_is_reported_not_swallowed():
    """Output không có mốc nào nghĩa là class trên hệ không phải bản ta nghĩ.
    Im lặng trả rỗng ở đây là giấu một hệ đang sai cấu hình."""
    r = runner.parse_output("Chay xong roi")
    assert r["error"] and "Chay xong roi" in r["error"]


def test_body_without_a_known_marker_is_reported():
    r = runner.parse_output(out_with_token("Chay xong roi"), TOKEN)
    assert r["error"] and "Chay xong roi" in r["error"]


def _sess_ok(payload: bytes):
    def handler(request):
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        return httpx.Response(200, content=payload)
    return AdtSession(SYS, transport=httpx.MockTransport(handler))


def test_cell_containing_encoded_tab_does_not_become_an_extra_column():
    """Unescape TOAN BO body truoc khi tach cot: mot o co noi dung that la
    '&#9;' se bien thanh TAB va de ra mot cot thua. Phai tach truoc, giai
    escape tung o sau."""
    r = runner.parse_output(out_with_token("MCP-ROWS 1\nA\tB\n1000\tx&#9;y"), TOKEN)
    assert r["rows"] == [["1000", "x\ty"]]
    assert len(r["rows"][0]) == 2


def test_cell_containing_encoded_newline_does_not_become_an_extra_row():
    r = runner.parse_output(out_with_token("MCP-ROWS 1\nA\n x&#10;y"), TOKEN)
    assert len(r["rows"]) == 1


def test_unparseable_row_count_is_an_error_not_a_silent_zero():
    """total=0 am tham khien formatter bao 'khong co ALV' du vua nhan du lieu."""
    r = runner.parse_output(out_with_token("MCP-ROWS abc\nA\n1"), TOKEN)
    assert r["error"], "so dong hong phai thanh loi, khong phai total=0"


def test_negative_row_count_is_an_error():
    assert runner.parse_output(out_with_token("MCP-ROWS -3\nA\n1"), TOKEN)["error"]


def test_abap_error_message_is_unescaped_too():
    r = runner.parse_output(out_with_token("MCP-ERROR Loi &amp; nghiem trong"), TOKEN)
    assert r["error"] == "Loi & nghiem trong"


def test_run_report_stops_when_the_args_write_fails():
    """edit.write_source TRA CHUOI, khong nem. Bo qua gia tri tra ve nghia la
    chay bang THAM SO CU roi gan nhan report moi -- agent nhan du lieu cua lan
    khac duoi ten no vua hoi."""
    import sap_mcp.adt.edit as edit_mod

    orig = edit_mod.write_source
    edit_mod.write_source = lambda *a, **k: "Error: co loi cu phap"
    try:
        sess = _sess_ok(runner.template().encode("utf-8"))
        with pytest.raises(ValueError, match="writing parameters"):
            runner.run_report(sess, "ZPG_DEMO_AI", parameters={"S_BUKRS": "9"})
    finally:
        edit_mod.write_source = orig


def test_bad_arguments_are_refused_before_anything_is_written():
    """Ten report bay phai dung TRUOC khi ghi, khong de lai rac tren he."""
    import sap_mcp.adt.edit as edit_mod

    calls = []
    orig = edit_mod.write_source
    edit_mod.write_source = lambda *a, **k: calls.append(a) or "OK"
    try:
        sess = _sess_ok(runner.template().encode("utf-8"))
        with pytest.raises(ValueError):
            runner.run_report(sess, "khong hop le!")
        assert calls == []
    finally:
        edit_mod.write_source = orig


@pytest.mark.parametrize("value, option", [("TG1*", "CP"), ("A+C", "CP"),
                                           ("TG1", "EQ"), (["1", "9"], "BT"),
                                           (["TG*"], "CP")])
def test_wildcard_value_becomes_pattern_like_the_selection_screen(value, option):
    lines = mcp_lines(runner.build_args(TOKEN, "ZPG_DEMO_AI",
                                        parameters={"S_MATNR": value}))
    assert f"SEL S_MATNR S I {option}" in lines


def test_classic_list_is_returned_when_there_is_no_alv():
    out = out_with_token("MCP-NOALV\nLIST\t5\n\nHeader &amp; title\n---")
    r = runner.parse_output(out, TOKEN)
    assert r["list_total"] == 5 and r["list"] == ["", "Header & title", "---"]
    text = fmt.report_result({"report": "Z1", **r})
    assert "classic list output, 5 lines" in text and "TRUNCATED" in text
    assert "Header & title" in text


def test_error_message_dump_becomes_a_clear_error():
    from sap_mcp.transport.errors import AdtError
    err = AdtError(500, "", "Application Server Error 500 Internal Server Error "
                   "No data for plant 1000 (Message E ZMM 012) Server time: x")
    r = runner._message_abort(err)
    assert r["message"] == {"type": "E", "id": "ZMM", "number": "012",
                            "text": "No data for plant 1000"}
    assert "E ZMM 012: No data for plant 1000" in fmt.report_result({"report": "Z1", **r})
    assert runner._message_abort(AdtError(500, "", "Program X not found")) is None


DUMP_FEED = b"""<?xml version="1.0" encoding="utf-8"?>
<atom:feed xmlns:atom="http://www.w3.org/2005/Atom">
<atom:entry>
 <atom:author><atom:name>U</atom:name></atom:author>
 <atom:category term="RAISE_EXCEPTION" label="ABAP runtime error"/>
 <atom:category term="CL_GUI_CUSTOM_CONTAINER=======CP" label="Terminated ABAP program"/>
 <atom:id>/sap/bc/adt/vit/runtime/dumps/D1</atom:id>
 <atom:title>Exception condition "CNTL_ERROR" triggered</atom:title>
</atom:entry>
</atom:feed>"""


def _session(feed=DUMP_FEED):
    def handler(request):
        return httpx.Response(200, content=feed)
    return AdtSession(SYS, transport=httpx.MockTransport(handler))


def test_dump_hint_names_the_dump_and_explains_gui_reports():
    from sap_mcp.transport.errors import AdtError
    err = AdtError(500, "", 'Internal Server Error Exception condition '
                   '"CNTL_ERROR" triggered (ABAP runtime error, see ST22)')
    hint = runner._dump_hint(_session(), err)
    assert "RAISE_EXCEPTION in CL_GUI_CUSTOM_CONTAINER" in hint
    assert "/sap/bc/adt/vit/runtime/dumps/D1" in hint
    assert "without SAP GUI" in hint


def test_dump_hint_is_empty_without_a_matching_dump():
    from sap_mcp.transport.errors import AdtError
    assert runner._dump_hint(_session(), AdtError(500, "", "other")) == ""
    assert runner._dump_hint(_session(), AdtError(404, "", "x")) == ""
