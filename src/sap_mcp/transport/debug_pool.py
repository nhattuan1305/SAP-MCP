# src/sap_mcp/transport/debug_pool.py
"""Các session HTTP phụ cho mỗi hệ, dành riêng cho debugger.

Vì sao không dùng chung SessionPool: SessionPool.use() giữ khoá độc quyền
theo hệ suốt cả lời gọi, mà listener debug chạy nền hàng chục giây — nó sẽ
đóng băng mọi tool khác trên hệ đó. Ngoài ra phiên debug phải giữ stateful
liên tục qua nhiều lời gọi (attach → stack → step), không được lẫn với lock
handle của tool ghi.

CẢNH BÁO THIẾT KẾ: **một lời gọi stateless bất kỳ trên session debug sẽ giết
phiên debug đang chạy**, và SAP không báo lỗi gì cả — lần gọi tiếp theo chỉ
đơn giản nhận 404. Đây vừa là cái bẫy (lỡ tay là mất trắng phiên debug) vừa
là cơ chế thả debuggee duy nhất dùng được (xem debugger.release).
Vì vậy session của kênh mặc định CHỈ được dùng cho lời gọi stateful, trừ đúng
một chỗ là release().

Vì thế pool này chia theo KÊNH, mỗi kênh một AdtSession và một khoá riêng:

* `""` (mặc định) — listener + phiên debug. Stateful, bị giữ hàng chục giây.
* `EXEC` — chạy code (RunClass/RunReport/RunUnitTests). Phải tách hẳn: khi
  code dừng ở breakpoint, SAP giữ luôn request HTTP đang chạy nó, nên kênh
  này có thể bị chặn tới lúc thả debuggee.
* `CONTROL` — đặt/xoá breakpoint. Đây là lời gọi STATELESS; đi nhờ kênh mặc
  định là tự giết phiên debug của mình, đi nhờ kênh EXEC là phải chờ chương
  trình đang dừng ở breakpoint — mà xoá breakpoint chính là việc cần làm
  trong lúc đó.
"""
import threading
from contextlib import contextmanager
from typing import Callable, Iterator

from ..config.registry import System
from .session import AdtSession

EXEC = "exec"
CONTROL = "control"


def key(name: str, channel: str = "") -> str:
    """Khoá tra cứu của một (hệ, kênh)."""
    return f"{name}#{channel}" if channel else name


class DebugSessionPool:
    """Một AdtSession riêng cho mỗi (hệ, kênh), kèm khoá để tuần tự hoá.

    AdtSession không an toàn khi nhiều luồng dùng song song, mà luồng listener
    và các tool debug cùng chạm vào một session — nên mọi lời gọi phải nằm
    trong `with pool.lock(system, channel)`.
    """

    def __init__(self, transport_factory: Callable[[System], object] | None = None):
        self._factory = transport_factory
        self._sessions: dict[str, AdtSession] = {}
        self._locks: dict[str, threading.Lock] = {}
        # _guard bảo vệ CẢ _sessions lẫn _locks. Không có chỗ nào trong class
        # này giữ _guard rồi mới đi xin khoá theo-hệ: session()/invalidate()/
        # close_all() chỉ đụng _guard một mình; lock() xin _guard, nhả ra
        # ngay, rồi mới xin khoá theo-hệ. Vì hai khoá không bao giờ bị GIỮ
        # ĐỒNG THỜI bởi cùng một luồng bên trong class, thứ tự lồng nhau chỉ
        # phát sinh ở phía gọi (with pool.lock(sys): s = pool.session(sys)),
        # và ở đó luôn là khoá theo-hệ trước rồi mới tới _guard — khớp quy
        # ước của SessionPool, không đảo chiều.
        self._guard = threading.Lock()

    def session(self, system: System, channel: str = "") -> AdtSession:
        name = key(system.name, channel)
        with self._guard:
            existing = self._sessions.get(name)
            if existing is not None:
                return existing
            transport = self._factory(system) if self._factory else None
            session = AdtSession(system, transport=transport)
            self._sessions[name] = session
            return session

    @contextmanager
    def lock_by_name(self, name: str) -> Iterator[None]:
        """Như lock() nhưng nhận thẳng khoá tra cứu — lúc tắt server ta chỉ
        còn tên hệ, không còn object System."""
        with self._guard:
            lock = self._locks.setdefault(name, threading.Lock())
        with lock:
            yield

    def lock(self, system: System, channel: str = ""):
        """Xếp hàng truy cập một kênh của một hệ; kênh và hệ khác không bị chặn."""
        return self.lock_by_name(key(system.name, channel))

    def get_existing(self, name: str, channel: str = "") -> AdtSession | None:
        """Session đang có của một (hệ, kênh), hoặc None. KHÔNG tạo mới.

        Dùng lúc tắt server: chỉ muốn dọn phiên đang chạy, không muốn dựng
        thêm kết nối tới một hệ chưa từng debug.
        """
        with self._guard:
            return self._sessions.get(key(name, channel))

    def invalidate(self, name: str, channel: str = "") -> None:
        """Bỏ session của một kênh (gọi khi phiên debug hỏng không gỡ được)."""
        with self._guard:
            session = self._sessions.pop(key(name, channel), None)
        if session:
            session.close()

    def size(self) -> int:
        return len(self._sessions)

    def close_all(self) -> None:
        with self._guard:
            sessions = list(self._sessions.values())
            self._sessions.clear()
        for session in sessions:
            session.close()
