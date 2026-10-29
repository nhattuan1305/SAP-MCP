# tests/unit/test_pool.py
import random
import threading
import time

import httpx

from sap_mcp.config.registry import System
from sap_mcp.transport.pool import SessionPool

SYS = System.from_dict("DEV", {"url": "https://sap:44300", "username": "U"})


def ok(request):
    return httpx.Response(200, text="")


def pool() -> SessionPool:
    return SessionPool(transport_factory=lambda system: httpx.MockTransport(ok))


def wait_until(cond, timeout: float = 5.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if cond():
            return True
        time.sleep(0.01)
    return cond()


def test_same_system_reuses_one_session():
    p = pool()
    with p.use(SYS) as a:
        first = a
    with p.use(SYS) as b:
        assert b is first
    p.close_all()


def test_different_systems_get_different_sessions():
    p = pool()
    other = System.from_dict("QAS", {"url": "https://qas:44300"})
    with p.use(SYS) as a, p.use(other) as b:
        assert a is not b
    p.close_all()


def test_config_change_rebuilds_session():
    p = pool()
    with p.use(SYS) as a:
        first = a
    changed = System.from_dict("DEV", {"url": "https://sap:44300",
                                       "username": "OTHER"})
    with p.use(changed) as b:
        assert b is not first
    p.close_all()


def test_invalidate_drops_cached_session():
    p = pool()
    with p.use(SYS) as a:
        first = a
    p.invalidate("DEV")
    with p.use(SYS) as b:
        assert b is not first
    p.close_all()


def test_use_serialises_concurrent_access_to_one_system():
    p = pool()
    overlap = []
    active = []

    def worker():
        with p.use(SYS):
            active.append(1)
            overlap.append(len(active))
            time.sleep(0.02)
            active.pop()

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert max(overlap) == 1
    p.close_all()


def test_close_all_clears_cache():
    p = pool()
    with p.use(SYS):
        pass
    p.close_all()
    assert p.size() == 0


# --- Regression tests: _sessions/_locks must be safe under real races ---
# Trước khi sửa, _sessions được bảo vệ bởi hai khoá khác nhau tuỳ đường vào
# (khoá theo-hệ qua use()/_session_for, _guard qua invalidate()/close_all()),
# nên hai đường đó không loại trừ lẫn nhau và một session có thể "sống lại"
# trong _sessions ngay sau khi close_all() vừa dọn xong, không bao giờ được
# đóng. Các test dưới đây ép race đó xảy ra lặp lại và kiểm tra tính nhất
# quán, thay vì canh thời gian chính xác (trừ test overlap, vốn cần vậy).

def test_close_all_races_with_use():
    p = pool()
    recorded = []
    recorded_lock = threading.Lock()
    stop = threading.Event()

    def worker():
        while not stop.is_set():
            with p.use(SYS) as s:
                with recorded_lock:
                    recorded.append(s)

    t = threading.Thread(target=worker)
    t.start()
    deadline = time.time() + 0.3
    while time.time() < deadline:
        p.close_all()
    stop.set()
    t.join(timeout=5)

    assert not t.is_alive()
    assert p.size() in (0, 1)

    # Dọn nốt session còn sống (nếu có) rồi xác nhận KHÔNG session nào rò.
    p.close_all()
    assert p.size() == 0
    assert recorded
    for s in recorded:
        assert s._client.is_closed


def test_invalidate_during_use_does_not_leak():
    p = pool()
    ready = threading.Event()
    proceed = threading.Event()
    holder: dict = {}

    def worker():
        with p.use(SYS) as s:
            holder["session"] = s
            ready.set()
            proceed.wait(timeout=5)

    t = threading.Thread(target=worker)
    t.start()
    assert ready.wait(timeout=5)
    p.invalidate("DEV")
    proceed.set()
    t.join(timeout=5)

    assert not t.is_alive()
    first = holder["session"]
    # Hệ đang bận thì invalidate hoãn việc đóng sang luồng nền — chờ nó xong
    # thay vì đoán thời điểm.
    assert wait_until(lambda: first._client.is_closed), "session cũ bị rò"

    with p.use(SYS) as second:
        assert second is not first
    p.close_all()


def test_invalidate_waits_for_the_request_in_flight():
    """httpx.Client.close() cắt ngang một request đang bay làm nó nổ 'client
    has been closed' — giữa một lần ghi source thì đó là object bị bỏ dở và
    còn nguyên khoá trên hệ. Web admin sửa cấu hình không được phép gây ra
    chuyện đó."""
    p = pool()
    inside = threading.Event()
    result: dict = {}

    def worker():
        with p.use(SYS) as s:
            inside.set()
            time.sleep(0.15)     # giả lập một request đang bay
            result["closed_midway"] = s._client.is_closed

    t = threading.Thread(target=worker)
    t.start()
    assert inside.wait(timeout=5)
    p.invalidate("DEV")          # phải trả về NGAY, không chặn web admin
    assert not result, "invalidate chặn người gọi cho tới khi hệ rảnh"
    t.join(timeout=5)

    assert result["closed_midway"] is False, \
        "session bị đóng khi lời gọi còn đang dùng nó"
    p.close_all()


def test_different_systems_do_not_block_each_other():
    p = pool()
    other = System.from_dict("QAS", {"url": "https://qas:44300"})
    hold_seconds = 0.08

    def hold(system):
        with p.use(system):
            time.sleep(hold_seconds)

    start = time.perf_counter()
    threads = [threading.Thread(target=hold, args=(SYS,)),
               threading.Thread(target=hold, args=(other,))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    elapsed = time.perf_counter() - start

    # Tuần tự hoá sai sẽ mất ~2x hold_seconds; chồng lấn đúng sẽ mất ~1x.
    # Ngưỡng rộng (1.6x) để không flaky trên máy tải nặng.
    assert elapsed < hold_seconds * 1.6
    p.close_all()


def test_lock_ordering_has_no_deadlock():
    p = pool()
    systems = [
        SYS,
        System.from_dict("QAS", {"url": "https://qas:44300"}),
        System.from_dict("PRD", {"url": "https://prd:44300"}),
    ]
    stop = threading.Event()

    def hammer(seed):
        rnd = random.Random(seed)
        while not stop.is_set():
            system = rnd.choice(systems)
            action = rnd.choice(("use", "invalidate", "close_all"))
            if action == "use":
                with p.use(system):
                    pass
            elif action == "invalidate":
                p.invalidate(system.name)
            else:
                p.close_all()

    threads = [threading.Thread(target=hammer, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    time.sleep(0.5)
    stop.set()
    for t in threads:
        t.join(timeout=5)

    assert all(not t.is_alive() for t in threads)
    p.close_all()
