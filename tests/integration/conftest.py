# tests/integration/conftest.py
"""Fixture cho integration test — cần hệ SAP thật.

Chạy:
    SAP_MCP_SYSTEMS=./systems.json SAP_MCP_TEST_SYSTEM=DEV \
        pytest tests/integration -m integration -v
"""
import os

import pytest

from sap_mcp.config.registry import SystemRegistry
from sap_mcp.transport.pool import SessionPool

PREFIX = "ZZ_MCP_TEST_"


@pytest.fixture(scope="session")
def system():
    name = os.environ.get("SAP_MCP_TEST_SYSTEM")
    if not name:
        pytest.skip("thiếu SAP_MCP_TEST_SYSTEM")
    path = os.environ.get("SAP_MCP_SYSTEMS", "systems.json")
    if not os.path.exists(path):
        pytest.skip(f"không thấy {path}")
    registry = SystemRegistry(path)
    try:
        found = registry.get(name)
    except KeyError:
        pytest.skip(f"hệ {name!r} không có trong {path}")
    if not found.allow_write:
        pytest.skip(f"hệ {name!r} chưa bật allow_write")
    return found


@pytest.fixture(scope="session")
def pool():
    p = SessionPool()
    yield p
    p.close_all()


@pytest.fixture
def session(pool, system):
    with pool.use(system) as s:
        yield s


@pytest.fixture
def scratch_program(session):
    """Tên một program tạm; tự xoá sau test kể cả khi test fail."""
    from sap_mcp.adt import crud

    name = f"{PREFIX}PROG"
    yield name
    try:
        if crud.exists(session, "PROG", name):
            crud.delete(session, "PROG", name)
    except Exception:  # teardown không được làm hỏng kết quả test
        pass


@pytest.fixture
def debug_system(system):
    """Như `system` nhưng đòi thêm allow_debug — nhóm D thực thi ABAP."""
    if not system.allow_debug:
        pytest.skip(f"hệ {system.name!r} chưa bật allow_debug")
    return system
