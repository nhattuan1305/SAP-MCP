# tests/integration/test_live_report.py
"""RunReport trên hệ SAP thật.

Report thử kết thúc bằng ALV — đúng loại report sẽ dump trong phiên external
nếu không chặn hiển thị. Đó là điểm mấu chốt cần kiểm.

Report thử: fixture `report` trong conftest.py.
"""

import pytest

from sap_mcp.adt import runner

pytestmark = pytest.mark.integration

def test_runner_class_installs_and_activates(session, debug_system):
    if runner.needs_install(session):
        from sap_mcp.adt import edit
        edit.write_source(session, "CLAS", runner.CLASS_NAME,
                          runner.template(), package=runner.PACKAGE)
    assert runner.needs_install(session) is False


def test_run_report_captures_alv_without_dumping(session, debug_system, report):
    r = runner.run_report(session, report, max_rows=5)
    assert r["error"] == "", r["error"]
    assert r["total"] > 0, "không lấy được dòng ALV nào"
    assert r["columns"], "không lấy được tên cột"
    assert len(r["rows"]) <= 5
    assert r["truncated"] is (r["total"] > 5)


def test_run_report_with_a_select_option(session, debug_system, report):
    """Select-option là chỗ vibing-steampunk làm sai (hardcode kind='P').

    Lấy giá trị BUKRS đầu tiên từ lần chạy không lọc, chạy lại có lọc, rồi
    khẳng định MỌI dòng trả về đều mang đúng giá trị đó. Nếu tham số bị truyền
    sai kiểu, SAP bỏ qua bộ lọc và ta sẽ thấy nhiều mã công ty khác nhau.
    """
    full = runner.run_report(session, report, max_rows=1)
    assert full["error"] == "", full["error"]
    col = full["columns"].index("BUKRS")     # không giả định BUKRS là cột đầu
    first = full["rows"][0][col]

    filtered = runner.run_report(session, report,
                                 parameters={"S_BUKRS": first}, max_rows=50)
    assert filtered["error"] == "", filtered["error"]
    assert filtered["total"] <= full["total"]
    assert filtered["rows"], "bộ lọc đúng mà không trả dòng nào"
    assert all(row[col] == first for row in filtered["rows"]), (
        f"select-option không lọc: mong mọi dòng có BUKRS={first!r}, "
        f"nhận {sorted({row[col] for row in filtered['rows']})}")


def test_two_reports_in_a_row_do_not_leak_the_old_block(session, debug_system, report):
    """Class trung gian dùng chung: nếu bước 'nhắm lại' hỏng, lần chạy thứ hai
    trả về dữ liệu của report thứ nhất dưới cái tên thứ hai — sai âm thầm.

    Dùng chính ZPG_DEMO_AI hai lần với hai bộ lọc khác nhau: lần một không
    lọc, lần hai lọc theo một mã công ty. Số dòng phải khác nhau.
    """
    everything = runner.run_report(session, report, max_rows=1)
    assert everything["error"] == "", everything["error"]
    col = everything["columns"].index("BUKRS")
    one = everything["rows"][0][col]

    narrowed = runner.run_report(session, report,
                                 parameters={"S_BUKRS": one}, max_rows=1)
    assert narrowed["error"] == "", narrowed["error"]
    assert narrowed["total"] < everything["total"], (
        "khối lệnh cũ còn dính lại: lần chạy thứ hai trả đúng số dòng của "
        "lần thứ nhất")

    # ...rồi quay lại không lọc: phải trở về số dòng đầy đủ, chứng minh khối
    # lệnh được ghi lại chứ không chỉ được thêm vào.
    again = runner.run_report(session, report, max_rows=1)
    assert again["total"] == everything["total"]


def test_unknown_report_is_reported_clearly(session, debug_system):
    """A missing report must be an error, never an empty "finished" result.
    The runner checks TRDIR first: SUBMIT of a missing program is an
    uncatchable LOAD_PROGRAM_NOT_FOUND dump (HTTP 500)."""
    r = runner.run_report(session, "ZZ_KHONG_TON_TAI_XYZ")
    assert "does not exist" in r["error"], r["error"]


def test_a_failed_run_does_not_poison_the_next_one(session, debug_system, report):
    """After a run aimed at a broken report, the next run must work again."""
    bad = runner.run_report(session, "ZZ_KHONG_TON_TAI_XYZ")
    assert bad["error"]

    healthy = runner.run_report(session, report, max_rows=2)
    assert healthy["error"] == "", healthy["error"]
    assert healthy["total"] > 0
    assert healthy["report"] == report


def test_unknown_variant_is_an_error_not_http_500(session, debug_system, report):
    r = runner.run_report(session, report, variant="ZZ_NO_SUCH")
    assert f"variant ZZ_NO_SUCH does not exist for report {report}" in r["error"]


def test_wildcard_select_option_filters_like_se38(session, debug_system, report):
    """'X*' must become option CP; as EQ it matches no company code at all."""
    first = runner.run_report(session, report, max_rows=1)
    col = first["columns"].index("BUKRS")
    lead = first["rows"][0][col][0]
    r = runner.run_report(session, report, parameters={"S_BUKRS": f"{lead}*"},
                          max_rows=500)
    assert r["error"] == "", r["error"]
    assert r["rows"] and all(row[col].startswith(lead) for row in r["rows"])


def test_classic_write_list_is_returned_as_text(session, debug_system):
    """A WRITE list used to dump (screen SAPMSSY0 0120 in an external session)."""
    r = runner.run_report(session, "DEMO_LIST_FORMAT_COLOR_1", max_rows=50)
    assert r["error"] == "", r["error"]
    assert r["total"] == 0 and r["list_total"] > 0
    assert any("COL_HEADING" in ln for ln in r["list"]), r["list"]


def test_unknown_parameter_is_refused_with_the_real_names(session, debug_system, report):
    """SUBMIT ignores an unknown SELNAME and runs unfiltered: plausible but
    wrong numbers. The runner must refuse and list what the screen has."""
    r = runner.run_report(session, report, parameters={"S_KHONG": "1"},
                          max_rows=1)
    assert "S_KHONG" in r["error"] and "S_BUKRS(S)" in r["error"], r["error"]
