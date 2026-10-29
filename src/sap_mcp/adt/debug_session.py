# src/sap_mcp/adt/debug_session.py
"""Một phiên debug cho mỗi hệ: luồng listener nền + debuggee đang gắn.

Vì sao listener phải chạy nền: debuggee chỉ bị bắt khi listener đã hoạt động
TRƯỚC lúc code chạy. Nếu tool listen chặn (như vibing-steampunk), agent kẹt
trong lời gọi đó và không bao giờ gọi được RunClass — nó tự khoá chính mình.
"""
import threading
import time

from ..config.registry import System
from ..transport.debug_pool import CONTROL, EXEC, DebugSessionPool, key
from . import debugger

# Mỗi vòng long-poll dài tối đa ngần này; stop() chỉ có hiệu lực sau khi vòng
# hiện tại kết thúc, nên đừng đặt quá lớn.
_POLL_CHUNK = 30

# Luc tat server phai cho het VONG long-poll hien tai, neu khong luong nen
# van dang giu AdtSession trong khi close_all dung chinh session do —
# hai luong mot session, dung thu DebugSessionPool cam.
_CLOSE_JOIN = _POLL_CHUNK + 5

# start_listen chỉ trả về sau khi luồng nền THỰC SỰ phát request đăng ký
# listener. Trả về sớm hơn thì agent chạy code ngay sau đó trong khi SAP chưa
# có listener nào để bẫy — breakpoint im lặng không nổ, đúng triệu chứng
# "đặt breakpoint xong mà không bắt được gì".
_LISTEN_ARMED = 5.0

# run_report gọi tuần tự chừng năm request (đọc, ghi, kích hoạt, chạy), mỗi
# request bị chặn tối đa system.timeout — nên trần chờ phải rộng gấp chừng ấy
# lần, nếu không tool báo "đang chạy nền" trong khi chỉ còn vài giây là xong.
_RUN_WAIT_FACTOR = 6

# Nhịp kiểm tra trong lúc chờ lần chạy nền. Đủ nhỏ để agent không thấy độ trễ,
# đủ lớn để không đốt CPU suốt mấy phút.
_RUN_POLL = 0.1


class _State:
    def __init__(self, system: System | None = None):
        # Giữ lại System để lúc tắt server còn dựng được session mà xoá
        # breakpoint — _states chỉ khoá theo tên hệ.
        self.system = system
        self.thread: threading.Thread | None = None
        self.stop = threading.Event()
        # Bật ngay trước mỗi lời gọi long-poll: mốc "listener đã lên sóng".
        self.polling = threading.Event()
        self.debuggee: dict | None = None
        self.attached = False
        self.error = ""
        self.timed_out = False
        # True tu luc nhan lenh listen toi luc luong thuc su chay.
        self.starting = False
        self.run_thread: threading.Thread | None = None
        self.run_text: str | None = None
        # Kết quả lần chạy nền là thứ LẤY-RỒI-XOÁ, và từ khi tool chạy trên
        # worker thread thì DebuggerPoll gọi được ngay giữa lúc RunReport đang
        # chờ — hai bên cùng lấy thì một bên mất trắng.
        self.run_lock = threading.Lock()
        # True trong lúc run_and_wait đang chờ chính lần chạy của nó. Khoá chỉ
        # chống hỏng dữ liệu, không chống việc bị NHẶT MẤT: poll() lấy trước
        # thì RunReport báo "vẫn đang chạy" trong khi nó đã xong từ lâu.
        self.run_waiting = False
        # Id breakpoint do server này tạo. Bắt buộc phải nhớ: không có tool
        # liệt kê (GetBreakpoints không khả dụng qua REST), nên đây là đường
        # duy nhất để dọn lúc tắt. Breakpoint bỏ sót sẽ bật debugger lên bất
        # ngờ khi người dùng thật chạy code chạm vào nó.
        self.breakpoints: list[str] = []
        # Nội dung của từng breakpoint còn sống, theo id: SAP THAY CẢ BỘ mỗi
        # lần POST, nên lần đặt sau phải gửi lại mọi cái trước đó.
        self.breakpoint_specs: dict[str, dict] = {}


class DebugManager:
    """Mỗi hệ tối đa MỘT phiên debug. Xin phiên thứ hai là lỗi, không phải
    âm thầm chiếm quyền của phiên đang chạy."""

    def __init__(self, pool: DebugSessionPool):
        self._pool = pool
        self._states: dict[str, _State] = {}
        self._guard = threading.Lock()

    def _state(self, system: System) -> _State:
        with self._guard:
            st = self._states.get(system.name)
            if st is None:
                st = self._states[system.name] = _State(system)
            elif st.system is None:
                st.system = system
            return st

    def _listening(self, st: _State) -> bool:
        if st.starting:                   # đã nhận lệnh nhưng luồng chưa chạy
            return True
        return st.thread is not None and st.thread.is_alive()

    # --- listener ---

    def start_listen(self, system: System, seconds: int = 120) -> str | None:
        """None nếu đã khởi động, ngược lại câu lỗi."""
        st = self._state(system)
        # Kiểm-tra-rồi-tạo phải nằm trong cùng một khoá: hai lời gọi song song
        # đều lọt qua sẽ tạo hai luồng, luồng trước thành zombie ghi đè trạng
        # thái của luồng sau.
        with self._guard:
            if self._listening(st):
                return (f"Error: a listener is already running on system {system.name!r} — "
                        f"call DebuggerPoll to see the result, or DebuggerStopListener")
            if st.attached:
                return (f"Error: system {system.name!r} is attached to a debuggee — "
                        f"call DebuggerDetach first")
            st.stop.clear()
            st.polling.clear()
            st.debuggee = None
            st.error = ""
            st.timed_out = False
            st.starting = True            # chặn lời gọi thứ hai ngay lập tức
        session = self._pool.session(system)

        def loop():
            st.starting = False
            remaining = max(1, int(seconds))
            try:
                while remaining > 0 and not st.stop.is_set():
                    chunk = min(_POLL_CHUNK, remaining)
                    with self._pool.lock(system):
                        st.polling.set()
                        caught = debugger.listen(session, seconds=chunk)
                    if caught:
                        st.debuggee = caught
                        return
                    remaining -= chunk
                if not st.stop.is_set():
                    st.timed_out = True
            except Exception as e:  # noqa: BLE001
                st.error = f"{type(e).__name__}: {e}"
            finally:
                # Cởi trói cho start_listen nếu luồng chết trước cả lời gọi
                # đăng ký đầu tiên — bằng không nó chờ đủ _LISTEN_ARMED giây
                # rồi mới báo thành công cho một listener đã chết.
                st.polling.set()

        st.thread = threading.Thread(target=loop, daemon=True,
                                     name=f"sapmcp-debug-{system.name}")
        st.thread.start()
        # Chờ tới lúc request đăng ký thực sự được phát đi. Đây là điều kiện
        # đúng đắn, không phải tối ưu: breakpoint external chỉ nổ khi SAP đã
        # có listener của đúng (user, terminalId, ideId) — chạy code trước
        # thời điểm đó thì chương trình chạy thẳng một mạch.
        st.polling.wait(timeout=_LISTEN_ARMED)
        return None

    def poll(self, system: System) -> dict:
        """Trạng thái phiên: idle | listening | caught | attached | timeout | error.

        Kèm 'running' (còn lần chạy nền chưa xong) và 'output' (kết quả lần
        chạy đã xong mà chưa ai lấy) — sau DebuggerDetach, output chỉ có ở đây.
        """
        st = self._state(system)
        extra = {"running": self.is_running(system),
                 "output": self.take_run_output(system)}
        if st.error:
            return {"state": "error", "message": st.error, "debuggee": None,
                    **extra}
        if st.attached:
            return {"state": "attached", "message": "", "debuggee": st.debuggee,
                    **extra}
        if self._listening(st):
            return {"state": "listening", "message": "", "debuggee": None,
                    **extra}
        if st.debuggee:
            return {"state": "caught", "message": "", "debuggee": st.debuggee,
                    **extra}
        if st.timed_out:
            return {"state": "timeout", "message": "", "debuggee": None, **extra}
        return {"state": "idle", "message": "", "debuggee": None, **extra}

    def stop(self, system: System) -> None:
        """Dừng listener. Có hiệu lực sau khi vòng long-poll hiện tại kết thúc."""
        st = self._state(system)
        st.stop.set()
        if st.thread is not None:
            st.thread.join(timeout=_POLL_CHUNK + 5)
        st.thread = None
        st.timed_out = False

    # --- phiên đã gắn ---

    def attach(self, system: System) -> str | None:
        """Gắn vào debuggee đã bắt. None nếu thành công."""
        st = self._state(system)
        if self._listening(st):
            return (f"Error: the listener on system {system.name!r} is still waiting — "
                    f"call DebuggerPoll until state='caught'")
        if not st.debuggee:
            return (f"Error: no debuggee has been caught on system {system.name!r} — "
                    f"call DebuggerListen and run the code first")
        if not st.debuggee.get("attachable", True):
            return "Error: SAP reports that this debuggee cannot be attached"
        with self._pool.lock(system):
            debugger.attach(self._pool.session(system), st.debuggee["id"])
        st.attached = True
        return None

    def require_attached(self, system: System) -> str | None:
        st = self._state(system)
        if not st.attached:
            return (f"Error: system {system.name!r} is not attached to any debuggee — "
                    f"call DebuggerAttach first")
        return None

    def run_attached(self, system: System, fn):
        """Chạy fn(session) trên chính phiên debug (stack/biến/step).

        CHỈ dùng cho lời gọi stateful. Mọi thứ khác phải đi kênh riêng — xem
        run_control và run_and_wait.
        """
        with self._pool.lock(system):
            return fn(self._pool.session(system))

    def run_control(self, system: System, fn):
        """Chạy fn(session) trên kênh điều khiển (đặt/xoá breakpoint).

        Đặt breakpoint là lời gọi STATELESS. Cho nó đi nhờ phiên debug là tự
        giết phiên debug của mình: đang attach mà đặt thêm breakpoint thì
        debuggee được thả ngay lập tức. Cho đi nhờ kênh thực thi thì phải xếp
        hàng sau chương trình đang dừng ở breakpoint — mà xoá breakpoint đúng
        là việc cần làm trong lúc đó.
        """
        with self._pool.lock(system, CONTROL):
            return fn(self._pool.session(system, CONTROL))

    # --- thực thi ---

    def exec_timeout(self, system: System) -> float:
        """Trần HTTP cho lời gọi chạy code, tuỳ theo có đang debug hay không.

        Đang debug thì nới ra `debug_timeout`: code dừng ở breakpoint giữ luôn
        request HTTP đã chạy nó, nên trần thường (30s) cắt ngang giữa lúc bạn
        đang xem biến — luồng chạy nền chết và kết quả report mất trắng.

        KHÔNG debug thì giữ trần thường. Nới cho mọi lần chạy nghĩa là một
        report treo sẽ ôm một work process của SAP hàng chục phút mà không ai
        nhìn, còn agent thì đã bỏ đi từ lâu.
        """
        st = self._state(system)
        if self._listening(st) or st.debuggee or st.attached:
            return float(system.debug_timeout)
        return float(system.timeout)

    def run_and_wait(self, system: System, fn) -> dict:
        """Chạy fn(session) ở NỀN trên kênh thực thi, rồi chờ kết quả.

        Trả về {"state": …} với state là một trong:
          done     — chạy xong, kèm "text"
          caught   — code đang dừng ở breakpoint, kèm "debuggee"
          running  — quá trần chờ mà chưa xong (gọi DebuggerPoll tiếp)
          busy     — hệ đang có một lần chạy khác chưa xong
          blocked  — đang dừng ở debuggee cũ, kèm "message"

        Vì sao phải chạy nền: khi code dừng ở breakpoint, SAP giữ luôn request
        HTTP đang chạy nó — lời gọi chỉ trả về SAU KHI debuggee được thả. Chạy
        đồng bộ thì chính tool này treo, agent không bao giờ gọi được
        DebuggerAttach để thả nó: tự khoá chính mình, đúng cái bẫy mà
        DebuggerListen đã tránh.

        Vì sao KÊNH RIÊNG: session của listener bị luồng nền giữ suốt vòng
        long-poll, nên chạy code ở đó chỉ chen được vào đúng khe giữa hai
        vòng — tức đúng lúc SAP không có listener nào đăng ký, và breakpoint
        không bao giờ nổ.

        fn(session) phải TRẢ VỀ CHUỖI và không được ném (bọc guard ở lớp
        tools) — nó chạy ở luồng khác, exception ở đó không tới được agent.
        """
        st = self._state(system)
        with self._guard:
            if st.run_thread is not None and st.run_thread.is_alive():
                return {"state": "busy"}
            if st.attached or st.debuggee:
                return {"state": "blocked", "debuggee": st.debuggee}
            st.run_text = None
            st.run_waiting = True
            st.run_thread = thread = threading.Thread(
                target=lambda: self._run_body(system, st, fn), daemon=True,
                name=f"sapmcp-run-{system.name}")
        thread.start()

        deadline = time.monotonic() + max(1.0, system.timeout * _RUN_WAIT_FACTOR)
        try:
            while True:
                with st.run_lock:
                    text, st.run_text = st.run_text, None
                if text is not None:
                    return {"state": "done", "text": text}
                if st.debuggee:
                    return {"state": "caught", "debuggee": st.debuggee}
                if time.monotonic() >= deadline:
                    return {"state": "running"}
                time.sleep(_RUN_POLL)
        finally:
            st.run_waiting = False

    def _run_body(self, system: System, st: _State, fn) -> None:
        try:
            with self._pool.lock(system, EXEC):
                text = fn(self._pool.session(system, EXEC))
        except Exception as e:  # noqa: BLE001
            text = (f"Error: internal error while running on system {system.name!r}: "
                    f"{type(e).__name__}: {e}")
        with st.run_lock:
            st.run_text = text if isinstance(text, str) else str(text)

    def take_run_output(self, system: System, wait: float = 0.0) -> str:
        """Kết quả lần chạy nền gần nhất, và xoá nó đi. "" nếu chưa có.

        Chờ tối đa `wait` giây: gọi ngay sau khi thả debuggee thì code còn
        phải chạy nốt phần sau breakpoint mới có output.

        Nhường khi run_and_wait đang chờ chính lần chạy đó: nếu không,
        DebuggerPoll gọi đúng lúc sẽ nhặt mất kết quả, và RunReport tường
        thuật "vẫn đang chạy" cho một lần chạy đã xong. Không phải mất dữ
        liệu, nhưng là báo cáo sai — và agent sẽ chờ tiếp một cách vô ích.
        """
        st = self._state(system)
        # Join NGOÀI khoá: _run_body cần chính khoá này để đặt kết quả, giữ nó
        # trong lúc chờ luồng kết thúc là tự khoá chết.
        thread = st.run_thread
        if wait > 0 and thread is not None:
            thread.join(timeout=wait)
        with st.run_lock:
            if st.run_waiting:
                return ""
            if st.run_thread is not None and not st.run_thread.is_alive():
                st.run_thread = None
            text, st.run_text = st.run_text or "", None
        return text

    def is_running(self, system: System) -> bool:
        st = self._state(system)
        return st.run_thread is not None and st.run_thread.is_alive()

    # --- breakpoint đã tạo ---

    def remember_breakpoints(self, system: System, ids: list[str],
                             specs: list[dict] | None = None) -> None:
        """Ghi nhớ id để dọn lúc tắt server.

        Dưới khoá: hai SetBreakpoint song song (chuyện thường từ khi tool chạy
        trên worker thread) mà kiểm-rồi-thêm không nguyên tử thì danh sách dọn
        dẹp bị trùng hoặc thiếu. Thiếu một id nghĩa là bỏ lại một breakpoint
        external — cái bẫy bật debugger lên bất ngờ cho người dùng thật.
        """
        st = self._state(system)
        with st.run_lock:
            for ident in ids:
                if ident and ident not in st.breakpoints:
                    st.breakpoints.append(ident)
            if specs is not None:
                # ids[i] belongs to specs[i]: the caller paired them by the
                # clientId SAP echoes back.
                st.breakpoint_specs = {i: sp for i, sp in zip(ids, specs) if i}

    def breakpoint_specs(self, system: System) -> list[dict]:
        st = self._state(system)
        with st.run_lock:
            return list(st.breakpoint_specs.values())

    def breakpoint_ids(self, system: System) -> list[str]:
        st = self._state(system)
        with st.run_lock:
            return list(st.breakpoints)

    def forget_breakpoint(self, system: System, ident: str) -> None:
        st = self._state(system)
        with st.run_lock:
            if ident in st.breakpoints:
                st.breakpoints.remove(ident)
            st.breakpoint_specs.pop(ident, None)

    def release(self, system: System) -> bool:
        """Thả debuggee và xoá trạng thái. Không bao giờ ném lỗi.

        Xác nhận bằng is_attached chứ không tin status code: đường thả trả về
        gì cũng không nói lên phiên debug đã chết hay chưa.
        Returns False when there was no debuggee (caught or attached) to release.
        """
        st = self._state(system)
        had = bool(st.attached or st.debuggee)
        st.stop.set()
        if st.thread is not None:
            st.thread.join(timeout=_POLL_CHUNK + 5)
        # Thả cả khi mới BẮT được mà chưa attach: nó vẫn đang dừng và giữ
        # một work process của SAP. Đây đúng là ca hay xảy ra nhất — agent
        # hỏng ở khoảng giữa 'caught' và 'attach'.
        if st.attached or st.debuggee:
            try:
                with self._pool.lock(system):
                    session = self._pool.session(system)
                    debugger.release(session)
                    if debugger.is_attached(session):
                        # Không thả được: phiên debug vẫn sống. Bỏ hẳn session
                        # để lần sau dựng lại từ đầu, còn hơn dùng tiếp một
                        # session đang giữ debuggee của người khác.
                        self._pool.invalidate(system.name)
            except Exception:  # noqa: BLE001
                pass
        st.thread = None
        st.debuggee = None
        st.attached = False
        st.error = ""
        st.timed_out = False
        return had

    def close_all(self) -> None:
        """Thả mọi debuggee và xoá mọi breakpoint đã tạo, khi tắt server.

        Thứ tự quan trọng: xoá breakpoint TRƯỚC khi thả debuggee. Thả xong là
        phiên stateful chết, mà DELETE breakpoint cần một phiên còn dùng được.
        """
        with self._guard:
            items = list(self._states.items())
        for name, st in items:
            st.stop.set()
            if st.thread is not None:
                # Phải chờ hết vòng long-poll hiện tại. Join ngắn hơn thì luồng
                # nền vẫn đang giữ AdtSession trong khi ta dùng chính session
                # đó ngay dưới đây — hai luồng một session.
                st.thread.join(timeout=_CLOSE_JOIN)
            # Breakpoint đi kênh điều khiển; dựng session ở đây nếu cần, vì bỏ
            # sót một breakpoint external là để lại cái bẫy bật debugger lên
            # bất ngờ cho người dùng thật.
            control = self._pool.get_existing(name, CONTROL)
            if control is None and st.breakpoints and st.system is not None:
                try:
                    control = self._pool.session(st.system, CONTROL)
                except Exception:  # noqa: BLE001
                    control = None
            if control is not None:
                with self._pool.lock_by_name(key(name, CONTROL)):
                    for ident in list(st.breakpoints):
                        try:
                            debugger.delete_breakpoint(control, ident)
                        except Exception:  # noqa: BLE001
                            pass
            session = self._pool.get_existing(name)
            if session is not None:
                with self._pool.lock_by_name(name):
                    if st.attached or st.debuggee:
                        try:
                            debugger.release(session)
                        except Exception:  # noqa: BLE001
                            pass
            # Thả debuggee xong thì chương trình chạy nốt và luồng chạy nền
            # mới thoát được; join SAU khi thả, không phải trước.
            if st.run_thread is not None:
                st.run_thread.join(timeout=_CLOSE_JOIN)
                st.run_thread = None
            st.thread = None
            st.starting = False
            st.debuggee = None
            st.attached = False
            st.run_text = None
            # Xoá luôn error: bỏ sót thì poll() báo 'error' vĩnh viễn sau khi
            # đã dọn xong, giống hệt release().
            st.error = ""
            st.timed_out = False
            st.breakpoints.clear()
            st.breakpoint_specs.clear()
        self._pool.close_all()
