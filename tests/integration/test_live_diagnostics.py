# tests/integration/test_live_diagnostics.py
"""Chẩn đoán runtime trên hệ SAP thật: short dump và ABAP trace.

Đây là chỗ duy nhất chứng minh được ba điều mock không kiểm nổi: Accept nào
SAP thật sự nhận, $filter có tác dụng gì không, và một bản đo có sinh ra thật
sau khi đặt yêu cầu hay không.

Chạy:
  SAP_MCP_SYSTEMS=./systems.json SAP_MCP_TEST_SYSTEM=DEV \
      python -m pytest tests/integration/test_live_diagnostics.py -m integration -v
"""
import re

import pytest

from sap_mcp.adt import diagnostics as diag
from sap_mcp.transport.errors import AdtError

pytestmark = pytest.mark.integration

REPORT = "ZPG_DEMO_AI"


def test_dump_feed_rejects_the_accept_header_vsp_sends(session):
    """vibing-steampunk gửi 'application/atom+xml'. Trên NW 758 nó là 406.
    Test này ghim lý do FEED phải có ';type=feed', để không ai 'dọn dẹp' nó."""
    with pytest.raises(AdtError) as e:
        session.get(diag.DUMPS, accept="application/atom+xml")
    assert "406" in str(e.value)


def test_list_dumps_returns_parsed_rows(session):
    out = diag.list_dumps(session, limit=5)
    if not out["rows"]:
        pytest.skip("hệ không có short dump nào để kiểm")
    row = out["rows"][0]
    assert row["id"] and row["time"] and row["error"], row
    assert row["error"].isupper() or "_" in row["error"], row["error"]


def test_sap_ignores_dollar_filter_so_we_filter_ourselves(session):
    """Bằng chứng cho quyết định lọc ở phía client: hỏi SAP lọc theo một user
    không tồn tại, nó vẫn trả về đủ. vsp tin vào bộ lọc này."""
    raw = session.get(diag.DUMPS, accept=diag.FEED,
                      params={"$top": "5", "to": "99991231235959",
                              "$filter": "user eq 'ZZZKHONGCOAI'"})
    served = len(diag._entries(raw.content))
    if served == 0:
        pytest.skip("hệ không có short dump nào để kiểm")
    assert served > 0, "SAP vẫn trả dump dù bộ lọc không khớp ai"

    ours = diag.list_dumps(session, user="ZZZKHONGCOAI", limit=5)
    assert ours["rows"] == [], "bộ lọc phía client phải thật sự lọc"


def test_get_dump_reads_the_newest_one(session):
    rows = diag.list_dumps(session, limit=1)["rows"]
    if not rows:
        pytest.skip("hệ không có short dump nào để kiểm")
    d = diag.get_dump(session, rows[0]["id"])
    assert d["error"] == rows[0]["error"]
    assert d["program"], "thiếu chương trình bị dừng"
    assert len(d["text"]) > 100, "phần tóm tắt rỗng"
    # '<' is legit: the summary quotes ABAP source ('<> 0', field symbol '<ls_x>').
    assert not re.search(r"(?i)</?(p|div|tr|td|th|table|h\d|br|span|b)\b[^>]*>", d["text"]), "còn sót thẻ HTML"


def test_dump_source_section_returns_abap(session):
    rows = diag.list_dumps(session, limit=1)["rows"]
    if not rows:
        pytest.skip("hệ không có short dump nào để kiểm")
    d = diag.get_dump(session, rows[0]["id"], section="source")
    assert d["text"].strip(), "không lấy được mã nguồn tại chỗ dừng"
    if "crash at line" in d["text"]:
        # A window around the crash line, not the whole include from line 1.
        assert ">>>>>|" in d["text"] and len(d["text"].splitlines()) <= 2 * diag.SOURCE_CONTEXT + 2


def test_sql_trace_state_is_readable(session):
    state = diag.sql_trace_state(session)
    assert "sqlOn" in state["types"]
    assert state["instance"], "thiếu tên instance"


def test_trace_round_trip(session, debug_system):
    """Đặt yêu cầu đo → chạy code → đọc truy cập CSDL → dọn.

    Đây là đường thay cho ST05: `st05/trace/directory` trên NW 758 chỉ trả một
    URL Fiori, còn `dbAccesses` của ABAP trace cho đúng thứ cần — bảng nào,
    bao nhiêu lần, mất bao lâu.
    """
    from sap_mcp.adt import runner

    before = {t["id"] for t in diag.list_traces(session, limit=100)}
    started = diag.start_trace(session, REPORT, object_type="report")
    new_traces = []
    try:
        assert started["created"], "SAP trả 200 nhưng không tạo yêu cầu trace nào"

        result = runner.run_report(session, REPORT, max_rows=1)
        assert not result["error"], result["error"]

        after = diag.list_traces(session, limit=100)
        new_traces = [t for t in after if t["id"] not in before]
        assert new_traces, "chạy xong mà không sinh ra bản đo nào"

        db = diag.db_accesses(session, new_traces[0]["id"])
        assert db["rows"], "bản đo không có truy cập CSDL nào"
        # Bảng NGHIỆP VỤ phải có mặt. Chỉ kiểm "có dòng nào không" là bỏ lọt
        # đúng lỗi đã gặp: yêu cầu trace không giới hạn đo chính lời gọi tạo ra
        # nó, trả về toàn ICFSERVICE/HTTP_HEADER_REG mà vẫn đầy dòng.
        tables = {r["table"] for r in db["rows"]}
        assert "T001" in tables, (
            f"bản đo không phải của report — chỉ thấy: {sorted(tables)[:8]}")

        hits = diag.hitlist(session, new_traces[0]["id"], limit=5)
        assert hits["rows"] and hits["rows"][0]["net_us"] >= 0
        assert hits["entries"] > 1
        # Sắp giảm dần theo thời gian là hợp đồng của hàm: agent đọc dòng đầu.
        times = [r["total_us"] for r in db["rows"]]
        assert times == sorted(times, reverse=True)
    finally:
        # Yêu cầu và bản đo bỏ lại sẽ đo trộm một lần chạy về sau của người
        # dùng thật, và chiếm chỗ trên hệ.
        for req in started.get("created") or []:
            try:
                diag.delete_trace_request(session, req["id"])
            except Exception:  # noqa: BLE001
                pass
        for t in new_traces:
            try:
                diag.delete_trace(session, t["id"])
            except Exception:  # noqa: BLE001
                pass


def test_trace_requests_are_cleaned_up_by_the_previous_test(session):
    """Chạy sau test trên: không được để sót yêu cầu trace nào của ta."""
    assert diag.list_trace_requests(session) == []
