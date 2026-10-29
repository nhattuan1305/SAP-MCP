# tests/integration/test_live_report.py
"""RunReport trên hệ SAP thật.

ZPG_DEMO_AI kết thúc bằng ALV — đúng loại report sẽ dump trong phiên external
nếu không chặn hiển thị. Đó là điểm mấu chốt cần kiểm.
"""
import pytest

from sap_mcp.adt import runner

pytestmark = pytest.mark.integration

REPORT = "ZPG_DEMO_AI"


def test_runner_class_installs_and_activates(session, debug_system):
    if runner.needs_install(session):
        from sap_mcp.adt import edit
        edit.write_source(session, "CLAS", runner.CLASS_NAME,
                          runner.template(), package=runner.PACKAGE)
    assert runner.needs_install(session) is False


def test_run_report_captures_alv_without_dumping(session, debug_system):
    r = runner.run_report(session, REPORT, max_rows=5)
    assert r["error"] == "", r["error"]
    assert r["total"] > 0, "không lấy được dòng ALV nào"
    assert r["columns"], "không lấy được tên cột"
    assert len(r["rows"]) <= 5
    assert r["truncated"] is (r["total"] > 5)


def test_run_report_with_a_select_option(session, debug_system):
    """Select-option là chỗ vibing-steampunk làm sai (hardcode kind='P').

    Lấy giá trị BUKRS đầu tiên từ lần chạy không lọc, chạy lại có lọc, rồi
    khẳng định MỌI dòng trả về đều mang đúng giá trị đó. Nếu tham số bị truyền
    sai kiểu, SAP bỏ qua bộ lọc và ta sẽ thấy nhiều mã công ty khác nhau.
    """
    full = runner.run_report(session, REPORT, max_rows=1)
    assert full["error"] == "", full["error"]
    col = full["columns"].index("BUKRS")     # không giả định BUKRS là cột đầu
    first = full["rows"][0][col]

    filtered = runner.run_report(session, REPORT,
                                 parameters={"S_BUKRS": first}, max_rows=50)
    assert filtered["error"] == "", filtered["error"]
    assert filtered["total"] <= full["total"]
    assert filtered["rows"], "bộ lọc đúng mà không trả dòng nào"
    assert all(row[col] == first for row in filtered["rows"]), (
        f"select-option không lọc: mong mọi dòng có BUKRS={first!r}, "
        f"nhận {sorted({row[col] for row in filtered['rows']})}")


def test_two_reports_in_a_row_do_not_leak_the_old_block(session, debug_system):
    """Class trung gian dùng chung: nếu bước 'nhắm lại' hỏng, lần chạy thứ hai
    trả về dữ liệu của report thứ nhất dưới cái tên thứ hai — sai âm thầm.

    Dùng chính ZPG_DEMO_AI hai lần với hai bộ lọc khác nhau: lần một không
    lọc, lần hai lọc theo một mã công ty. Số dòng phải khác nhau.
    """
    everything = runner.run_report(session, REPORT, max_rows=1)
    assert everything["error"] == "", everything["error"]
    col = everything["columns"].index("BUKRS")
    one = everything["rows"][0][col]

    narrowed = runner.run_report(session, REPORT,
                                 parameters={"S_BUKRS": one}, max_rows=1)
    assert narrowed["error"] == "", narrowed["error"]
    assert narrowed["total"] < everything["total"], (
        "khối lệnh cũ còn dính lại: lần chạy thứ hai trả đúng số dòng của "
        "lần thứ nhất")

    # ...rồi quay lại không lọc: phải trở về số dòng đầy đủ, chứng minh khối
    # lệnh được ghi lại chứ không chỉ được thêm vào.
    again = runner.run_report(session, REPORT, max_rows=1)
    assert again["total"] == everything["total"]


def test_unknown_report_is_reported_clearly(session, debug_system):
    """Report không tồn tại phải NỔ, không được trả về rỗng như thể chạy xong.

    Đo thật trên NW 758: tên hợp lệ về cú pháp nên build_target cho qua, và
    SAP cũng ACTIVATE được class có `SUBMIT zz_khong_ton_tai_xyz AND RETURN.`
    (chỉ cảnh báo, không phải lỗi cú pháp). Lỗi chỉ lộ ra lúc chạy: short dump
    LOAD_PROGRAM_NOT_FOUND → classrun trả HTTP 500 → AdtError. Tức KHÔNG đi
    qua nhánh ValueError của _must_succeed như kế hoạch đoán.

    ValueError vẫn giữ trong tuple vì trên hệ khác (kiểm cú pháp chặt hơn)
    activate có thể hỏng và _must_succeed mới là chỗ ném.
    """
    from sap_mcp.transport.errors import AdtError
    with pytest.raises((AdtError, ValueError)):
        runner.run_report(session, "ZZ_KHONG_TON_TAI_XYZ")


def test_a_failed_run_does_not_poison_the_next_one(session, debug_system):
    """Sau khi class bị nhắm vào một report hỏng, lần chạy kế tiếp phải tự
    khỏi. Nếu không, một lỗi của agent làm hỏng luôn mọi lời gọi về sau."""
    from sap_mcp.transport.errors import AdtError

    with pytest.raises((AdtError, ValueError)):
        runner.run_report(session, "ZZ_KHONG_TON_TAI_XYZ")

    healthy = runner.run_report(session, REPORT, max_rows=2)
    assert healthy["error"] == "", healthy["error"]
    assert healthy["total"] > 0
    assert healthy["report"] == REPORT
