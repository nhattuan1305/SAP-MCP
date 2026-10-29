# tests/unit/test_format.py
from sap_mcp.config.registry import System
from sap_mcp.tools import format as fmt


def test_systems_lists_url_client_and_write_flag():
    systems = [System.from_dict("DEV", {"url": "https://sap:44300",
                                        "client": "100", "allow_write": True}),
               System.from_dict("PRD", {"url": "https://prd:44300"})]
    out = fmt.systems(systems)
    assert "DEV" in out and "client 100" in out
    assert "write: on" in out and "write: off" in out


def test_systems_empty():
    assert "No systems configured" in fmt.systems([])


def test_connections_marks_status():
    rows = [{"name": "DEV", "connected": True, "user": "DEVUSER",
             "url": "https://sap:44300", "client": "100",
             "release": "757", "missing": ["atc"], "detail": ""},
            {"name": "PRD", "connected": False, "user": "", "url": "u",
             "client": "100", "release": "", "missing": [], "detail": "HTTP 401"}]
    out = fmt.connections(rows)
    assert "✅" in out and "❌" in out
    assert "DEVUSER" in out and "757" in out
    assert "atc" in out and "HTTP 401" in out


def test_objects_one_line_each():
    out = fmt.objects([{"type": "CLAS/OC", "name": "ZCL_A",
                        "description": "Lớp A",
                        "uri": "/sap/bc/adt/oo/classes/zcl_a"}])
    assert "CLAS/OC" in out and "ZCL_A" in out and "Lớp A" in out
    assert "/sap/bc/adt/oo/classes/zcl_a" in out


def test_objects_empty():
    assert fmt.objects([]) == "(no objects)"


def grep(hits=(), scanned=0, failed=(), capped=()):
    return {"hits": list(hits), "scanned": scanned, "failed": list(failed),
            "capped": list(capped)}


def test_grep_result_lists_hits_and_scanned_count():
    out = fmt.grep_result(grep(
        [{"name": "ZCL_A", "line": 3, "text": "WRITE x."},
         {"name": "ZCL_B", "line": 1, "text": "WRITE z."}], scanned=5))
    assert "ZCL_A:3: WRITE x." in out
    assert "ZCL_B:1: WRITE z." in out
    assert "2 matches in 5 objects scanned" in out
    assert "⚠" not in out


def test_grep_result_never_hides_unread_objects():
    """Rỗng vì URI sai không được trông giống rỗng vì code không dùng."""
    out = fmt.grep_result(grep(failed=[{"uri": "/sap/bc/adt/x",
                                        "error": "HTTP 404 not found"}]))
    assert "(no matching lines)" in out
    assert "0 objects scanned" in out
    assert "could NOT be read" in out and "/sap/bc/adt/x" in out


def test_grep_result_reports_caps():
    out = fmt.grep_result(grep(scanned=100, capped=["ZDEV"]))
    assert "package ZDEV has unscanned objects" in out and "max_objects" in out


def test_check_messages_separates_errors_and_warnings():
    out = fmt.check_messages([{"type": "E", "line": "12", "text": "Sai"},
                              {"type": "W", "line": "", "text": "Cũ"}])
    assert "1 error(s), 1 warning(s)" in out
    assert "line 12" in out and "Sai" in out and "Cũ" in out


def test_check_messages_clean():
    assert fmt.check_messages([]) == "OK: no syntax errors"


def test_transports_table():
    out = fmt.transports([{"number": "DEVK900123", "description": "Sửa FI",
                           "type": "K", "status": "D", "target": "QAS",
                           "owner": "DEVUSER"}])
    assert "DEVK900123" in out and "Sửa FI" in out and "DEVUSER" in out


def test_transports_empty():
    assert "no open transport" in fmt.transports([])


def test_transport_detail_lists_objects():
    out = fmt.transport_detail({
        "number": "DEVK900123", "description": "Sửa FI", "type": "K",
        "status": "D", "target": "QAS", "owner": "DEVUSER",
        "objects": [{"name": "ZCL_A", "type": "CLAS", "description": "Lớp A"}]})
    assert "DEVK900123" in out and "ZCL_A" in out and "CLAS" in out


def test_members_groups_by_visibility():
    out = fmt.members([{"name": "GET_DATA", "type": "CLAS/OM",
                        "visibility": "public"},
                       {"name": "MV_ID", "type": "CLAS/OA",
                        "visibility": "private"}])
    assert "public" in out and "GET_DATA" in out
    assert "private" in out and "MV_ID" in out


def test_class_info_renders_hierarchy():
    out = fmt.class_info({
        "name": "ZCL_ORDER", "description": "Đơn hàng", "package": "ZSD",
        "final": True, "abstract": False, "visibility": "public",
        "superclass": "ZCL_BASE", "interfaces": ["ZIF_ORDER"],
        "includes": ["definitions", "testclasses"],
        "members": [{"name": "GET_ITEMS", "type": "CLAS/OM",
                     "visibility": "public"}]})
    assert "ZCL_ORDER" in out and "ZCL_BASE" in out
    assert "ZIF_ORDER" in out and "testclasses" in out
    assert "GET_ITEMS" in out
    assert "final" in out


def test_activation_result_reports_counts():
    out = fmt.activation_result({"activated": ["ZCL_A", "ZCL_B"], "errors": []})
    assert "2" in out and "ZCL_A" in out
    assert fmt.activation_result({"activated": [], "errors": []}).startswith("OK")


def test_activation_result_reports_errors():
    out = fmt.activation_result({
        "activated": ["ZCL_A"],
        "errors": [{"text": "Chưa cài đặt method", "line": "7",
                    "object": "ZCL_A"}]})
    assert out.startswith("Error:") and "Chưa cài đặt method" in out


def test_debug_state_idle_tells_the_agent_what_to_do_next():
    out = fmt.debug_state({"state": "idle", "message": "", "debuggee": None})
    assert "idle" in out and "DebuggerListen" in out


def test_debug_state_caught_shows_where_it_stopped():
    out = fmt.debug_state({"state": "caught", "message": "", "debuggee": {
        "id": "D1", "name": "ZZ_A", "type": "CLAS/OC", "line": 13,
        "uri": "/sap/bc/adt/oo/classes/zz_a/source/main#start=13",
        "user": "NHATPD", "attachable": True}})
    assert "ZZ_A" in out and "13" in out and "DebuggerAttach" in out


def test_debug_variables_aligns_name_and_value():
    out = fmt.debug_variables([{"name": "LV_TOTAL", "value": "1", "type": "I",
                                "meta": "simple"}])
    assert "LV_TOTAL" in out and "1" in out and "I" in out


def test_debug_variables_empty():
    assert "no variables" in fmt.debug_variables([]).lower()


def test_debug_stack_numbers_frames_from_the_top():
    out = fmt.debug_stack([
        {"program": "ZZ_A", "include": "ZZ_A==CM001", "line": 13,
         "event": "MAIN", "event_type": "METHOD", "uri": "/x#start=13"},
        {"program": "ZZ_B", "include": "ZZ_B==CM002", "line": 4,
         "event": "RUN", "event_type": "METHOD", "uri": "/y#start=4"}])
    assert out.splitlines()[0].startswith("1.")
    assert "ZZ_A" in out and ":13" in out


def test_breakpoints_lists_id_and_position():
    out = fmt.breakpoints([{"id": "KIND=0.LINE_NR=7", "kind": "line",
                            "uri": "/sap/bc/adt/oo/classes/zz_a/source/main#start=13",
                            "error": ""}])
    assert "KIND=0.LINE_NR=7" in out and "13" in out


def test_report_result_shows_columns_and_truncation():
    out = fmt.report_result({"report": "ZPG_DEMO_AI", "total": 69,
                             "columns": ["BUKRS", "BUTXT"],
                             "rows": [["1000", "Cong ty A"]],
                             "truncated": True, "error": ""})
    assert "ZPG_DEMO_AI" in out and "69" in out
    assert "BUKRS" in out and "1000" in out
    assert "cắt bớt" in out.lower() or "truncated" in out.lower()


def test_report_result_shows_the_abap_error():
    out = fmt.report_result({"report": "Z1", "total": 0, "columns": [],
                             "rows": [], "truncated": False,
                             "error": "Division by zero"})
    assert out.startswith("Error:") and "Division by zero" in out


def test_report_result_says_when_there_was_no_alv():
    """Không có bảng ALV khác hẳn với lỗi: report vẫn chạy xong. Trộn hai
    trường hợp làm agent đi sửa một cái không hỏng."""
    out = fmt.report_result({"report": "Z1", "total": 0, "columns": [],
                             "rows": [], "truncated": False, "error": ""})
    assert not out.startswith("Error:")
    assert "ALV" in out
