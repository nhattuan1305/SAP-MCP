# tests/unit/test_debug_manager.py
import time

import httpx

from sap_mcp.adt.debug_session import DebugManager
from sap_mcp.config.registry import System
from sap_mcp.transport.debug_pool import DebugSessionPool

SYS = System.from_dict("DEV", {"url": "https://sap:44300",
                               "username": "NHATPD", "allow_debug": True})

DEBUGGEE = ('<?xml version="1.0" encoding="utf-8"?>'
            '<asx:abap xmlns:asx="http://www.sap.com/abapxml"><asx:values><DATA>'
            '<STPDA_DEBUGGEE><DEBUGGEE_ID>D1</DEBUGGEE_ID><NAME>ZZ_A</NAME>'
            '<TYPE>CLAS/OC</TYPE><IS_ATTACH_IMPOSSIBLE>false</IS_ATTACH_IMPOSSIBLE>'
            '<URI>/sap/bc/adt/oo/classes/zz_a/source/main#start=13</URI>'
            '</STPDA_DEBUGGEE></DATA></asx:values></asx:abap>').encode("utf-8")


def factory(payload, delay=0.0):
    def make(_system):
        def handler(request):
            if request.headers.get("x-csrf-token") == "fetch":
                return httpx.Response(200, headers={"x-csrf-token": "T"})
            if delay:
                time.sleep(delay)
            return httpx.Response(200, content=payload)
        return httpx.MockTransport(handler)
    return make


def manager(payload, delay=0.0) -> DebugManager:
    return DebugManager(DebugSessionPool(factory(payload, delay)))


def wait_until(fn, seconds=5.0):
    deadline = time.time() + seconds
    while time.time() < deadline:
        if fn():
            return True
        time.sleep(0.02)
    return False


def test_listen_returns_immediately_and_catches_in_background():
    """Không được chặn: agent phải gọi RunClass được TRONG KHI đang chờ.
    Listener kiểu chặn của vsp khiến agent tự khoá chính mình."""
    m = manager(DEBUGGEE)
    started = time.time()
    m.start_listen(SYS, seconds=30)
    assert time.time() - started < 1.0
    assert wait_until(lambda: m.poll(SYS)["state"] == "caught")
    assert m.poll(SYS)["debuggee"]["id"] == "D1"
    m.release(SYS)


def test_second_listen_is_refused_not_silently_taken_over():
    m = manager(b"", delay=0.5)
    m.start_listen(SYS, seconds=30)
    try:
        assert "already running" in (m.start_listen(SYS, seconds=30) or "")
    finally:
        m.stop(SYS)


def test_poll_reports_idle_before_any_listen():
    assert manager(b"").poll(SYS)["state"] == "idle"


def test_timeout_is_reported_not_treated_as_caught():
    m = manager(b"")
    m.start_listen(SYS, seconds=1)
    assert wait_until(lambda: m.poll(SYS)["state"] == "timeout")


def test_stop_ends_the_listener():
    m = manager(b"", delay=0.2)
    m.start_listen(SYS, seconds=1)
    m.stop(SYS)
    assert wait_until(lambda: m.poll(SYS)["state"] in ("idle", "timeout"))


def test_attach_requires_a_caught_debuggee():
    m = manager(b"")
    assert "no debuggee has been caught" in m.attach(SYS)


def test_release_resets_state_so_a_new_session_can_start():
    m = manager(DEBUGGEE)
    m.start_listen(SYS, seconds=30)
    assert wait_until(lambda: m.poll(SYS)["state"] == "caught")
    m.attach(SYS)
    m.release(SYS)
    assert m.poll(SYS)["state"] == "idle"
    assert m.start_listen(SYS, seconds=30) is None
    m.stop(SYS)


def test_close_all_releases_every_debuggee():
    """Tắt server mà bỏ treo debuggee là giữ luôn work process của SAP."""
    m = manager(DEBUGGEE)
    m.start_listen(SYS, seconds=30)
    assert wait_until(lambda: m.poll(SYS)["state"] == "caught")
    m.attach(SYS)
    m.close_all()
    assert m.poll(SYS)["state"] == "idle"


def test_close_all_clears_error_state():
    """close_all phải xoá cả st.error, giống release. Không xoá thì poll báo
    'error' vĩnh viễn sau khi đã dọn xong."""
    m = manager(b"")
    m._state(SYS).error = "loi cu"
    m.close_all()
    assert m.poll(SYS)["state"] == "idle"


def test_close_all_waits_long_enough_for_a_poll_chunk():
    """join phải rộng hơn một vòng long-poll. Ngắn hơn thì lúc tắt server
    luồng nền vẫn đang giữ AdtSession, mà close_all lại dùng chính session đó
    — hai luồng, một session, đúng thứ DebugSessionPool cấm."""
    from sap_mcp.adt import debug_session
    assert debug_session._CLOSE_JOIN >= debug_session._POLL_CHUNK


def test_concurrent_start_listen_starts_only_one_thread():
    """Hai lời gọi song song không được cùng lọt qua rồi tạo hai luồng, luồng
    trước thành zombie ghi đè trạng thái của luồng sau."""
    import threading as _t
    m = manager(b"", delay=0.3)
    results = []
    barrier = _t.Barrier(2)

    def go():
        barrier.wait()
        results.append(m.start_listen(SYS, seconds=5))

    ts = [_t.Thread(target=go) for _ in range(2)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sorted(r is None for r in results) == [False, True], results
    m.stop(SYS)


def _recording_manager():
    """Manager ghi lại sessiontype của từng request, để biết release có thật
    sự được gọi hay không — kiểm trạng thái thôi là chưa đủ."""
    seen = []

    def make(_system):
        def handler(request):
            if request.headers.get("x-csrf-token") == "fetch":
                return httpx.Response(200, headers={"x-csrf-token": "T"})
            seen.append(request.headers.get("x-sap-adt-sessiontype"))
            return httpx.Response(200, content=DEBUGGEE)
        return httpx.MockTransport(handler)

    return DebugManager(DebugSessionPool(make)), seen


def test_run_does_not_queue_behind_the_listener_long_poll():
    """Bug đã gặp trên hệ thật: thực thi dùng chung KHOÁ với listener nên nó
    chỉ chen được vào khe giữa hai vòng long-poll — tức đúng lúc SAP không có
    listener nào đăng ký. Report chạy xong rồi listener mới poll vòng kế, hai
    bên không bao giờ trùng nhau và breakpoint không bao giờ nổ."""
    m = manager(b"", delay=3.0)          # mỗi vòng long-poll giữ khoá 3s
    m.start_listen(SYS, seconds=30)
    started = time.time()
    out = m.run_and_wait(SYS, lambda _s: "xong")
    elapsed = time.time() - started
    m.stop(SYS)
    assert out == {"state": "done", "text": "xong"}
    assert elapsed < 1.0, f"thực thi phải chờ listener nhả khoá: {elapsed:.1f}s"


def test_execution_never_borrows_the_listener_session():
    """Chạy code trên chính session của listener là bất khả: luồng nền đang
    treo trong long-poll trên đó, và một lời gọi stateless ở đó giết luôn
    phiên debug."""
    pool = DebugSessionPool(factory(b""))
    m = DebugManager(pool)
    seen = []
    m.run_and_wait(SYS, lambda s: seen.append(s) or "")
    assert seen and seen[0] is not pool.session(SYS)


def test_breakpoints_never_touch_the_listener_session():
    """Đặt breakpoint là lời gọi STATELESS. Cho nó đi nhờ phiên debug thì
    đang attach mà đặt thêm breakpoint là tự thả debuggee của chính mình."""
    pool = DebugSessionPool(factory(b""))
    m = DebugManager(pool)
    seen = []
    m.run_control(SYS, lambda s: seen.append(s))
    assert seen and seen[0] is not pool.session(SYS)


def parked_at_breakpoint(m, text="xong"):
    """Khởi động một lần chạy rồi để nó dừng ở breakpoint như trên hệ thật.

    Trả (outcome, gate); gọi gate.set() để cho "chương trình" chạy nốt.
    """
    import threading as _t
    gate = _t.Event()
    m.start_listen(SYS, seconds=30)
    out = m.run_and_wait(SYS, lambda _s: text if gate.wait(10) else "quá giờ")
    return out, gate


def test_control_channel_is_free_while_execution_is_parked():
    """Chương trình dừng ở breakpoint giữ luôn request HTTP đang chạy nó. Nếu
    breakpoint đi chung kênh đó thì DeleteBreakpoint phải xếp hàng sau đúng
    cái nó cần gỡ."""
    m = manager(DEBUGGEE, delay=1.0)
    out, gate = parked_at_breakpoint(m)
    assert out["state"] == "caught"
    started = time.time()
    m.run_control(SYS, lambda _s: None)
    elapsed = time.time() - started
    gate.set()
    assert elapsed < 1.0, f"kênh điều khiển bị chặn theo kênh thực thi: {elapsed:.1f}s"


def test_run_reports_caught_while_the_code_is_still_blocked():
    """Khi dừng ở breakpoint, SAP giữ luôn request chạy code — nó chỉ trả về
    sau khi thả. Tool phải trả lời agent NGAY lúc bắt được, nếu không agent
    kẹt trong chính lời gọi mà nó cần thoát ra để gọi DebuggerAttach."""
    m = manager(DEBUGGEE, delay=1.0)
    out, gate = parked_at_breakpoint(m)
    gate.set()
    assert out["state"] == "caught"
    assert out["debuggee"]["id"] == "D1"


def test_output_of_a_parked_run_is_readable_after_release():
    """Sau DebuggerDetach code chạy nốt rồi mới có output. Không lấy được nó
    thì RunReport dừng ở breakpoint là mất trắng dữ liệu."""
    m = manager(DEBUGGEE, delay=1.0)
    out, gate = parked_at_breakpoint(m, "69 dòng")
    assert out["state"] == "caught"
    m.release(SYS)
    gate.set()
    assert m.take_run_output(SYS, wait=5.0) == "69 dòng"


def test_a_second_run_is_refused_while_one_is_still_parked():
    """Chỉ có MỘT kênh thực thi cho mỗi hệ. Chạy chồng lên lần đang dừng ở
    breakpoint là lặng lẽ xếp hàng sau nó — agent tưởng treo."""
    m = manager(DEBUGGEE, delay=1.0)
    _out, gate = parked_at_breakpoint(m)
    m.release(SYS)                     # hết 'blocked', chỉ còn luồng chạy dở
    try:
        assert m.run_and_wait(SYS, lambda _s: "")["state"] == "busy"
    finally:
        gate.set()


def test_run_is_refused_while_a_debuggee_is_still_stopped():
    m = manager(DEBUGGEE)
    m.start_listen(SYS, seconds=30)
    assert wait_until(lambda: m.poll(SYS)["state"] == "caught")
    assert m.run_and_wait(SYS, lambda _s: "")["state"] == "blocked"
    m.release(SYS)


def test_listen_returns_only_after_the_listener_is_really_registered():
    """Trả về sớm hơn thì agent chạy code trong khi SAP chưa có listener nào
    để bẫy — chương trình chạy thẳng một mạch, breakpoint im lặng."""
    m = manager(b"", delay=2.0)
    m.start_listen(SYS, seconds=30)
    assert m._state(SYS).polling.is_set()
    m.stop(SYS)


def test_release_frees_a_debuggee_that_was_caught_but_never_attached():
    """Debuggee bị bắt rồi bỏ dở (agent lỗi giữa chừng) vẫn phải được thả.

    Nó đang dừng và giữ một work process của SAP; chỉ thả khi st.attached là
    bỏ sót đúng ca hay xảy ra nhất — hỏng ở khoảng giữa 'caught' và 'attach'.
    Đường thả là một request STATELESS, nên đó là thứ phải kiểm.
    """
    m, seen = _recording_manager()
    m.start_listen(SYS, seconds=30)
    assert wait_until(lambda: m.poll(SYS)["state"] == "caught")
    seen.clear()
    m.release(SYS)                       # KHÔNG attach
    assert "stateless" in seen, f"debuggee bị bỏ treo, không có lời gọi thả: {seen}"
    assert m.poll(SYS)["state"] == "idle"


def test_close_all_frees_a_debuggee_that_was_caught_but_never_attached():
    m, seen = _recording_manager()
    m.start_listen(SYS, seconds=30)
    assert wait_until(lambda: m.poll(SYS)["state"] == "caught")
    seen.clear()
    m.close_all()
    assert "stateless" in seen, f"debuggee bị bỏ treo lúc tắt server: {seen}"


def test_exec_timeout_widens_only_while_debugging():
    """Code dừng ở breakpoint giữ luôn request HTTP đã chạy nó. Trần thường
    (30s) cắt ngang giữa lúc xem biến — luồng chạy nền chết và kết quả report
    mất trắng. Nhưng nới cho MỌI lần chạy thì một report treo sẽ ôm work
    process của SAP hàng chục phút mà agent đã bỏ đi từ lâu."""
    m = manager(b"", delay=2.0)
    assert m.exec_timeout(SYS) == SYS.timeout          # chưa debug: trần thường
    m.start_listen(SYS, seconds=30)
    assert m.exec_timeout(SYS) == SYS.debug_timeout    # đang chờ: nới ra
    m.stop(SYS)


def test_debug_timeout_is_much_larger_than_the_plain_one():
    """Hai giá trị bằng nhau nghĩa là cấu hình debug không có tác dụng gì."""
    from sap_mcp.config.registry import System as S
    default = S.from_dict("X", {"url": "https://x"})
    assert default.debug_timeout >= default.timeout * 10


# --- đường đua mở ra khi tool chạy song song trên worker thread ---

def test_poll_does_not_steal_the_output_run_and_wait_is_waiting_for():
    """Từ khi tool chạy trên worker thread, agent gọi được DebuggerPoll ngay
    giữa lúc RunReport đang chờ — đó chính là điều ta muốn. Nhưng cả hai đều
    LẤY-RỒI-XOÁ cùng một ô kết quả: poll nhặt trước thì RunReport báo 'vẫn
    đang chạy' cho một lần chạy đã xong, và agent chờ tiếp vô ích."""
    import threading
    from sap_mcp.adt.debug_session import _RUN_POLL
    m = manager(b"")
    release = threading.Event()
    stolen = []
    # timeout nhỏ để trần chờ của run_and_wait ngắn: khi bị nhặt mất, nó ngồi
    # tới hết trần rồi mới trả lời "running" — với timeout mặc định là 180
    # giây, đúng cái treo mà người dùng sẽ thấy, nhưng test thì không chờ nổi.
    quick = System.from_dict("DEV", {"url": "https://sap:44300",
                                     "username": "NHATPD",
                                     "allow_debug": True, "timeout": 0.2})

    def poller():
        while not release.is_set():
            stolen.append(m.poll(quick)["output"])
            time.sleep(_RUN_POLL / 10)

    # Lệch pha với nhịp chờ của run_and_wait. Cho công việc xong đúng vào một
    # nhịp của nó thì nó luôn nhặt trước và test xanh giả — đã đo đúng như vậy.
    duration = _RUN_POLL * 2.5
    t = threading.Thread(target=poller, daemon=True)
    t.start()
    out = m.run_and_wait(quick, lambda _s: time.sleep(duration) or "KẾT QUẢ THẬT")
    release.set()
    t.join(timeout=5)

    assert out["state"] == "done"
    assert out["text"] == "KẾT QUẢ THẬT"
    assert all(o == "" for o in stolen), \
        f"poll nhặt mất kết quả của RunReport: {[o for o in stolen if o]}"


def test_poll_still_collects_output_once_nobody_is_waiting():
    """Nhường không được biến thành giữ luôn: sau khi run_and_wait bỏ cuộc
    (state=running), DebuggerPoll là đường DUY NHẤT còn lại để lấy kết quả."""
    import threading
    m = manager(b"")
    gate = threading.Event()
    slow = System.from_dict("DEV", {"url": "https://sap:44300",
                                    "username": "NHATPD",
                                    "allow_debug": True, "timeout": 0.2})
    out = m.run_and_wait(slow, lambda _s: "muộn" if gate.wait(5) else "quá giờ")
    assert out["state"] == "running"
    gate.set()
    assert wait_until(lambda: not m.is_running(slow))
    assert m.poll(slow)["output"] == "muộn"


def test_concurrent_set_breakpoint_keeps_every_id_for_cleanup():
    """Bỏ sót một id là bỏ lại một breakpoint external trên hệ — cái bẫy bật
    debugger lên bất ngờ cho người dùng thật."""
    import threading
    m = manager(b"")
    ids = [f"KIND=0.LINE_NR={i}" for i in range(200)]
    barrier = threading.Barrier(4, timeout=5)

    def add(chunk):
        barrier.wait()
        for ident in chunk:
            m.remember_breakpoints(SYS, [ident])

    threads = [threading.Thread(target=add, args=(ids[i::4],)) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=5)

    kept = m._states[SYS.name].breakpoints
    assert sorted(kept) == sorted(ids)
