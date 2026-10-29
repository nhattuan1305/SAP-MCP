# tests/unit/test_tool_concurrency.py
"""Tool đồng bộ không được phép chiếm event loop.

Đây là khiếm khuyết đã ĐO được, không phải lo xa: FastMCP gọi thẳng hàm đồng
bộ trên event loop, nên một RunReport chặn 180 giây làm agent không gọi nổi
DebuggerPoll để thả debuggee — và web admin đứng hình suốt quãng đó.
"""
import inspect
import threading
import time

import anyio
import pytest

from sap_mcp.config.registry import SystemRegistry
from sap_mcp.server import build_server
from sap_mcp.tools._registry import make_gate, threaded
from sap_mcp.transport.pool import SessionPool


class FakeMCP:
    def __init__(self):
        self.registered = {}

    def tool(self, name=None):
        def deco(fn):
            self.registered[name or fn.__name__] = fn
            return fn
        return deco


def test_registered_sync_tool_becomes_a_coroutine():
    mcp = FakeMCP()
    tool = make_gate(mcp, "focused", set())

    @tool("GetSource")
    def get_source(system: str) -> str:
        return "x"

    assert inspect.iscoroutinefunction(mcp.registered["GetSource"]), (
        "FastMCP chỉ await hàm nào iscoroutinefunction; hàm đồng bộ nó gọi "
        "thẳng trên event loop")


def test_wrapper_keeps_the_signature_fastmcp_builds_the_schema_from():
    def get_source(system: str, name: str, recursive: bool = False) -> str:
        """tài liệu gốc"""
        return "x"

    wrapped = threaded(get_source)
    assert list(inspect.signature(wrapped).parameters) == \
        ["system", "name", "recursive"]
    assert wrapped.__doc__ == "tài liệu gốc"


def test_async_tool_is_left_alone():
    async def already_async(system: str) -> str:
        return "x"

    assert threaded(already_async) is already_async


def test_tool_runs_off_the_event_loop():
    """Bằng chứng chống hồi quy: một tool ngủ 0.5s không được làm event loop
    ngừng nhịp. Đo trực tiếp, không tin vào việc đọc code."""
    mcp = FakeMCP()
    tool = make_gate(mcp, "focused", set())

    @tool("Slow")
    def slow(system: str) -> str:
        time.sleep(0.5)
        return "xong"

    fn = mcp.registered["Slow"]
    gaps = []

    async def main():
        async def ticker():
            last = time.monotonic()
            for _ in range(30):
                await anyio.sleep(0.02)
                now = time.monotonic()
                gaps.append(now - last)
                last = now

        async with anyio.create_task_group() as tg:
            tg.start_soon(ticker)
            tg.start_soon(lambda: fn(system="DEV"))

    anyio.run(main)
    assert max(gaps) < 0.3, f"event loop bị chặn {max(gaps):.2f}s"


def test_two_tools_run_at_the_same_time():
    """Hai hệ khác nhau phải chạy song song. SessionPool đã tách khoá theo
    từng hệ từ lâu; trước khi sửa, event loop lại gộp chúng lại làm một."""
    mcp = FakeMCP()
    tool = make_gate(mcp, "focused", set())
    started = threading.Barrier(2, timeout=5)

    @tool("Slow")
    def slow(system: str) -> str:
        started.wait()          # ném BrokenBarrierError nếu chỉ có một luồng
        return system

    fn = mcp.registered["Slow"]

    async def main():
        async with anyio.create_task_group() as tg:
            tg.start_soon(lambda: fn(system="DEV"))
            tg.start_soon(lambda: fn(system="PRD"))

    anyio.run(main)


def test_every_registered_tool_on_the_real_server_is_async(tmp_path):
    """Không có tool nào lọt lưới — kể cả nhóm D đăng ký qua đường riêng."""
    path = tmp_path / "systems.json"
    path.write_text("{}", encoding="utf-8")
    mcp = build_server(SystemRegistry(str(path)), SessionPool(), mode="expert")
    tools = mcp._tool_manager.list_tools()
    assert len(tools) > 60
    blocking = [t.name for t in tools if not t.is_async]
    assert blocking == []


def test_schema_of_a_real_tool_survives_the_wrapper(tmp_path):
    path = tmp_path / "systems.json"
    path.write_text("{}", encoding="utf-8")
    mcp = build_server(SystemRegistry(str(path)), SessionPool())
    tool = next(t for t in mcp._tool_manager.list_tools()
                if t.name == "GetSource")
    props = tool.parameters["properties"]
    assert {"system", "object_type", "name", "around", "from_line", "uri"} <= set(props)
    # object_type/name are optional since uri= alone is enough
    assert tool.parameters["required"] == ["system"]
    assert "object_type" in tool.description


@pytest.mark.parametrize("mode", ["focused", "expert"])
def test_gated_off_tools_are_not_wrapped(mode, tmp_path):
    """Tool bị tắt trả về hàm gốc — bọc nó thành coroutine sẽ làm module tool
    tự gọi nhau hỏng nếu sau này có ai gọi trực tiếp."""
    mcp = FakeMCP()
    tool = make_gate(mcp, mode, {"C"})

    @tool("CreateTransport", group="C")
    def create_transport(system: str) -> str:
        return "x"

    assert mcp.registered == {}
    assert not inspect.iscoroutinefunction(create_transport)
