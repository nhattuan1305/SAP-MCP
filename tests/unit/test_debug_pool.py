import threading
import time

import httpx

from sap_mcp.config.registry import System
from sap_mcp.transport.debug_pool import DebugSessionPool

SYS = System.from_dict("DEV", {"url": "https://sap:44300", "username": "U"})


def transport_factory(_system):
    def handler(request):
        return httpx.Response(200, content=b"<ok/>")
    return httpx.MockTransport(handler)


def test_same_system_gets_the_same_session():
    pool = DebugSessionPool(transport_factory)
    assert pool.session(SYS) is pool.session(SYS)


def test_debug_session_is_not_the_pooled_session():
    """Session debug phải TÁCH khỏi SessionPool, nếu không listener nền sẽ
    giữ khoá độc quyền và đóng băng 41 tool còn lại."""
    from sap_mcp.transport.pool import SessionPool
    work = SessionPool(transport_factory)
    debug = DebugSessionPool(transport_factory)
    with work.use(SYS) as work_session:
        assert debug.session(SYS) is not work_session


def test_lock_serialises_but_does_not_block_other_systems():
    other = System.from_dict("QAS", {"url": "https://qas:44300", "username": "U"})
    pool = DebugSessionPool(transport_factory)
    order = []

    def hold():
        with pool.lock(SYS):
            order.append("dev-vao")
            time.sleep(0.3)
            order.append("dev-ra")

    t = threading.Thread(target=hold)
    t.start()
    time.sleep(0.05)
    with pool.lock(other):          # hệ khác không phải chờ
        order.append("qas")
    t.join()
    assert order == ["dev-vao", "qas", "dev-ra"]


def test_close_all_closes_every_session():
    pool = DebugSessionPool(transport_factory)
    s = pool.session(SYS)
    pool.close_all()
    assert pool.size() == 0
    assert s._client.is_closed


def test_invalidate_drops_and_closes_one_system():
    pool = DebugSessionPool(transport_factory)
    s = pool.session(SYS)
    pool.invalidate(SYS.name)
    assert pool.size() == 0
    assert s._client.is_closed
    assert pool.session(SYS) is not s     # dựng lại được session mới


def test_get_existing_never_creates_a_session():
    """Lúc tắt server phải dọn session ĐANG CÓ, không được dựng session mới
    cho một hệ chưa từng debug — session() sẽ tạo mới, get_existing thì không."""
    pool = DebugSessionPool(transport_factory)
    assert pool.get_existing(SYS.name) is None
    s = pool.session(SYS)
    assert pool.get_existing(SYS.name) is s
    assert pool.size() == 1
