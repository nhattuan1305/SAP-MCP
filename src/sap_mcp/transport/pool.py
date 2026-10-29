# src/sap_mcp/transport/pool.py
"""Giữ đúng một AdtSession cho mỗi hệ, và xếp hàng truy cập vào hệ đó."""
import threading
from contextlib import contextmanager
from dataclasses import asdict
from typing import Callable, Iterator

from ..config.registry import System
from .session import AdtSession


class SessionPool:
    def __init__(self, transport_factory: Callable[[System], object] | None = None):
        self._factory = transport_factory
        self._sessions: dict[str, tuple[dict, AdtSession]] = {}
        self._locks: dict[str, threading.Lock] = {}
        # _guard bảo vệ CẢ _sessions lẫn _locks. Thứ tự khoá duy nhất được phép:
        # khoá theo-hệ (trong use) rồi mới tới _guard — không bao giờ ngược lại.
        self._guard = threading.Lock()

    def _lock_for(self, name: str) -> threading.Lock:
        with self._guard:
            return self._locks.setdefault(name, threading.Lock())

    def _session_for(self, system: System) -> AdtSession:
        with self._guard:
            config = asdict(system)
            cached = self._sessions.get(system.name)
            if cached and cached[0] == config:
                return cached[1]
            if cached:
                cached[1].close()
            transport = self._factory(system) if self._factory else None
            session = AdtSession(system, transport=transport)
            self._sessions[system.name] = (config, session)
            return session

    @contextmanager
    def use(self, system: System) -> Iterator[AdtSession]:
        """Mượn session của hệ; các lời gọi khác vào cùng hệ phải chờ."""
        lock = self._lock_for(system.name)
        with lock:
            yield self._session_for(system)

    def invalidate(self, name: str) -> None:
        """Bỏ session đã cache (gọi sau khi web admin sửa/xoá cấu hình hệ).

        Đóng session phải CHỜ lời gọi đang dở kết thúc: httpx.Client.close()
        cắt ngang một request đang bay làm nó nổ 'client has been closed' ngay
        giữa một lần ghi source. Nhưng cũng KHÔNG được chặn người gọi — web
        admin chạy trên event loop — nên hệ đang bận thì đẩy việc đóng sang
        luồng nền. Session đã bị gỡ khỏi _sessions rồi, không ai mượn lại nữa,
        nên chờ bao lâu cũng không giữ chân ai.
        """
        with self._guard:
            entry = self._sessions.pop(name, None)
            lock = self._locks.get(name)
        if entry is None:
            return
        session = entry[1]
        if lock is None or lock.acquire(blocking=False):
            try:
                session.close()
            finally:
                if lock is not None:
                    lock.release()
            return
        threading.Thread(target=self._close_when_idle, args=(lock, session),
                         daemon=True, name=f"sapmcp-close-{name}").start()

    @staticmethod
    def _close_when_idle(lock: threading.Lock, session: AdtSession) -> None:
        with lock:
            session.close()

    def size(self) -> int:
        return len(self._sessions)

    def close_all(self, timeout: float = 5.0) -> None:
        """Đóng mọi session lúc tắt server.

        Chờ có giới hạn cho lời gọi đang dở, cùng lý do với invalidate. Hết
        giờ thì vẫn đóng: treo tiến trình lúc thoát còn tệ hơn một traceback
        trong luồng nền.
        """
        with self._guard:
            entries = [(name, self._locks.get(name), session)
                       for name, (_config, session) in self._sessions.items()]
            self._sessions.clear()
        for _name, lock, session in entries:
            held = lock is not None and lock.acquire(timeout=timeout)
            try:
                session.close()
            finally:
                if held:
                    lock.release()
