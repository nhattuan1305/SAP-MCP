# src/sap_mcp/tools/cts.py
"""Nhóm C — transport request. Tắt bằng SAP_MCP_DISABLED_GROUPS=C."""
from ..adt import cts as cts_mod
from . import format as fmt
from ._registry import ToolContext, call, require_write

GROUP = "C"


def register(mcp, ctx: ToolContext, tool) -> None:
    @tool("ListTransports", group=GROUP)
    def list_transports(system: str) -> str:
        """Liệt kê transport request đang mở của user — lấy số TR cho tool ghi."""
        return call(ctx, system,
                    lambda s: fmt.transports(cts_mod.list_transports(s)),
                    feature="cts")

    @tool("GetTransport", group=GROUP, expert=True)
    def get_transport(system: str, number: str) -> str:
        """Chi tiết một transport request kèm danh sách object bên trong."""
        return call(ctx, system,
                    lambda s: fmt.transport_detail(
                        cts_mod.get_transport(s, number)),
                    feature="cts")

    @tool("CreateTransport", group=GROUP, expert=True)
    def create_transport(system: str, description: str) -> str:
        """Tạo workbench transport request mới, trả số TR."""
        def run(session):
            blocked = require_write(session.system)
            if blocked:
                return blocked
            number = cts_mod.create_transport(session, description)
            return f"OK: đã tạo transport {number}"

        return call(ctx, system, run, feature="cts")

    @tool("ReleaseTransport", group=GROUP, expert=True)
    def release_transport(system: str, number: str) -> str:
        """Release một transport request. Không hoàn tác được."""
        def run(session):
            blocked = require_write(session.system)
            if blocked:
                return blocked
            cts_mod.release_transport(session, number)
            return f"OK: đã release transport {number.upper()}"

        return call(ctx, system, run, feature="cts")

    @tool("DeleteTransport", group=GROUP, expert=True)
    def delete_transport(system: str, number: str) -> str:
        """Xoá một transport request còn modifiable."""
        def run(session):
            blocked = require_write(session.system)
            if blocked:
                return blocked
            cts_mod.delete_transport(session, number)
            return f"OK: đã xoá transport {number.upper()}"

        return call(ctx, system, run, feature="cts")
