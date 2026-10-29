# tests/integration/test_live_debug.py
"""Chuỗi debug đầu-cuối trên hệ SAP thật.

Đây là phép thử duy nhất chứng minh phiên debug sống qua nhiều lời gọi HTTP —
không mock nào kiểm được điều đó. Bước khẳng định giá trị biến ĐỔI sau step
chính là bằng chứng.

Chạy:
  SAP_MCP_SYSTEMS=./systems.json SAP_MCP_TEST_SYSTEM=DEV \
      python -m pytest tests/integration/test_live_debug.py -m integration -v
"""
import pytest

from sap_mcp.adt import crud, debugger, edit, execute, source
from sap_mcp.adt.debug_session import DebugManager
from sap_mcp.transport.debug_pool import DebugSessionPool

pytestmark = pytest.mark.integration

CLASS_NAME = "ZZ_MCP_DBG_IT"
CLASS_SOURCE = f"""CLASS {CLASS_NAME.lower()} DEFINITION PUBLIC FINAL CREATE PUBLIC.
  PUBLIC SECTION.
    INTERFACES if_oo_adt_classrun.
ENDCLASS.

CLASS {CLASS_NAME.lower()} IMPLEMENTATION.
  METHOD if_oo_adt_classrun~main.
    DATA lv_total TYPE i.
    DATA lv_i TYPE i.
    lv_total = 0.
    DO 5 TIMES.
      lv_i = sy-index.
      lv_total = lv_total + lv_i.
    ENDDO.
    out->write( lv_total ).
  ENDMETHOD.
ENDCLASS."""


def _breakpoint_line(text: str) -> int:
    for i, line in enumerate(text.split("\n"), 1):
        if "lv_total = lv_total" in line:
            return i
    raise AssertionError("không tìm thấy dòng đặt breakpoint trong source")


@pytest.fixture
def debug_class(session):
    """Class thật trong $TMP, xoá sạch sau khi xong."""
    edit.write_source(session, "CLAS", CLASS_NAME, CLASS_SOURCE, package="$TMP")
    yield CLASS_NAME
    if crud.exists(session, "CLAS", CLASS_NAME):
        crud.delete(session, "CLAS", CLASS_NAME)


def test_full_debug_cycle(session, debug_system, debug_class):
    manager = DebugManager(DebugSessionPool())
    line = _breakpoint_line(source.get_source(session, "CLAS", debug_class))
    uri = f"/sap/bc/adt/oo/classes/{debug_class.lower()}/source/main"
    created = []
    try:
        created = manager.run_control(
            debug_system, lambda s: debugger.set_breakpoints(
                s, [{"kind": "line", "uri": uri, "line": line}]))
        assert created[0]["id"], "SAP không trả id breakpoint"

        assert manager.start_listen(debug_system, seconds=90) is None

        # Đi qua ĐÚNG đường mà tool RunClass đi. Bản trước tự mở thread và tự
        # cầm session của SessionPool — nó vô tình né mất chính đoạn mã hỏng
        # (thực thi dùng chung khoá và session với listener), nên test xanh
        # trong khi tool thật không bao giờ bắt được gì.
        outcome = manager.run_and_wait(
            debug_system, lambda s: execute.run_class(s, debug_class))
        assert outcome["state"] == "caught", (
            f"chạy code xong mà không dừng ở breakpoint: {outcome}")

        state = manager.poll(debug_system)
        assert state["state"] == "caught", f"không bắt được debuggee: {state}"
        assert state["debuggee"]["name"] == debug_class
        assert state["debuggee"]["line"] == line, (
            "số dòng phải lấy từ URI (toạ độ source), không phải LINE_CURR "
            "(toạ độ include)")

        assert manager.attach(debug_system) is None

        frames = manager.run_attached(debug_system, debugger.get_stack)
        assert frames, "call stack rỗng khi đang dừng ở breakpoint"

        before = manager.run_attached(
            debug_system, lambda s: debugger.get_variables(s, ["LV_TOTAL", "LV_I"]))
        values_before = {r["name"]: r["value"] for r in before}
        assert "LV_TOTAL" in values_before

        manager.run_attached(debug_system, lambda s: debugger.step(s, "stepOver"))

        after = manager.run_attached(
            debug_system, lambda s: debugger.get_variables(s, ["LV_TOTAL", "LV_I"]))
        values_after = {r["name"]: r["value"] for r in after}

        # Bằng chứng phiên debug thật sự sống: LV_TOTAL cộng dồn LV_I sau step.
        assert values_after["LV_TOTAL"] != values_before["LV_TOTAL"], (
            f"giá trị không đổi sau stepOver "
            f"({values_before} -> {values_after}) — phiên debug không sống")

        # Bằng chứng thứ hai: đường thả TRẢ WORK PROCESS VỀ CHO HỆ, không chỉ
        # trả HTTP 200. Breakpoint nằm trong DO 5 TIMES nên bị chạm nhiều lần
        # — đúng ca đã đánh lừa spike đầu tiên: một stepContinue là không đủ.
        manager.release(debug_system)
        assert not manager.run_attached(debug_system, debugger.is_attached), (
            "phiên debug vẫn sống sau khi thả — debuggee đang giữ một work "
            "process của hệ")
    finally:
        # Xoá breakpoint TRƯỚC close_all: sau khi thả thì phiên stateful chết,
        # nhưng DELETE breakpoint vẫn cần một session dùng được.
        for bp in created:
            try:
                manager.run_control(
                    debug_system,
                    lambda s: debugger.delete_breakpoint(s, bp["id"]))
            except Exception:
                pass
        manager.close_all()


def test_run_class_returns_console_output(session, debug_class):
    assert execute.run_class(session, debug_class).strip() == "15"


def test_run_class_rejects_class_without_classrun(session):
    from sap_mcp.transport.errors import AdtError
    with pytest.raises(AdtError, match="if_oo_adt_classrun"):
        execute.run_class(session, "CL_ABAP_TYPEDESCR")
