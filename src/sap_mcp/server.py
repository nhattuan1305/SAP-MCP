# src/sap_mcp/server.py
"""Lắp ráp FastMCP: đăng ký tool theo mode/group + REST route cho web admin."""
import os

import anyio
from mcp.server.fastmcp import FastMCP
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, PlainTextResponse

from .config.capabilities import Capabilities
from .config.registry import System, SystemRegistry
from .tools import (admin, cts, debug, diagnostics, insight, read,
                    search, workflow, write)
from .tools._registry import (ToolContext, make_gate, parse_disabled,
                              resolve_mode)
from .transport.debug_pool import DebugSessionPool
from .transport.pool import SessionPool

WEB_DIR = os.path.join(os.path.dirname(__file__), "web")

# Mọi module tool phải có mặt ở đây, nếu không tool của nó không được đăng ký.
# `debug` đứng ngoài vì register() của nó cần DebugSessionPool và trả về
# DebugManager để server dọn lúc tắt.
MODULES = (admin, read, search, write, workflow, cts, diagnostics,
           insight)

PUBLIC_FIELDS = ("name", "url", "client", "language", "username",
                 "verify_ssl", "allow_write", "write_packages",
                 "write_objects", "require_transport", "allow_debug",
                 "timeout", "debug_timeout", "debug_listen_seconds")


# Sent to the client once per session (MCP server instructions): the workflow
# an agent would otherwise rediscover by trial and error, one failed call at a time.
INSTRUCTIONS = """\
SAP-MCP: đọc/ghi hệ SAP on-premise qua ADT.

Bắt đầu: ListSystems → biết tên hệ, client, ngôn ngữ.

Tham số `system` nhận hậu tố cho riêng lời gọi đó: 'NDK:410' (client 410),
'NDK:EN' (thông báo lỗi tiếng Anh), 'NDK:410:EN'. Chứng từ, BTE, customizing
đi theo client — người dùng nói "NDK-410" thì dùng 'NDK:410'.

Quy trình hay dùng:
- Không biết loại object: SearchObject('TÊN*') → lấy uri → GetSource(uri=...).
- Trước khi viết SQL: GetTableStructure(bảng) để có tên cột đúng → RunQuery.
- Ai gọi object này: FindReferences. Không thấy ai gọi mà code vẫn chạy
  → có thể gọi động: FindExitRegistrations (BTE, BAdI, customer exit).
- Lỗi chương trình: ListDumps → GetDump.

Khi gặp lỗi:
- 'Unknown column' / bảng không có → GetTableStructure, SearchObject.
- Lỗi bằng tiếng Nhật/Đức → gọi lại với 'HỆ:EN'.
- RunQuery tối đa 500 dòng → thu hẹp WHERE hoặc COUNT( * ) / GROUP BY.
- Kết quả rỗng nhưng lẽ ra phải có → kiểm tra client trước khi kết luận.
"""


def _public(system: System) -> dict:
    """Cấu hình hệ để hiển thị — không bao giờ trả password."""
    return {f: getattr(system, f) for f in PUBLIC_FIELDS}


def build_server(registry: SystemRegistry, pool: SessionPool,
                 mode: str | None = None,
                 disabled: str | None = None) -> FastMCP:
    mcp = FastMCP("sap-mcp", host="127.0.0.1", instructions=INSTRUCTIONS)
    ctx = ToolContext(registry=registry, pool=pool, caps=Capabilities())
    mcp.context = ctx  # type: ignore[attr-defined]

    tool = make_gate(mcp, resolve_mode(mode), parse_disabled(disabled))
    for module in MODULES:
        module.register(mcp, ctx, tool)

    # Debugger giữ phiên HTTP thứ hai cho mỗi hệ và một luồng listener nền —
    # server phải giữ tham chiếu để thả debuggee lúc tắt.
    mcp.debug_manager = debug.register(  # type: ignore[attr-defined]
        mcp, ctx, tool, DebugSessionPool())

    @mcp.custom_route("/", methods=["GET"])
    async def index(request: Request):
        path = os.path.join(WEB_DIR, "index.html")
        if not os.path.exists(path):
            return PlainTextResponse("thiếu web/index.html", status_code=500)
        with open(path, encoding="utf-8") as f:
            return HTMLResponse(f.read())

    @mcp.custom_route("/api/systems", methods=["GET"])
    async def api_list(request: Request):
        return JSONResponse({"systems": [_public(s) for s in registry.list()]})

    @mcp.custom_route("/api/systems", methods=["POST"])
    async def api_upsert(request: Request):
        body = await request.json()
        name = (body.get("name") or "").strip()
        if not name or not (body.get("url") or "").strip():
            return JSONResponse({"error": "name và url là bắt buộc"},
                                status_code=400)
        try:
            existing = registry.get(name)
        except KeyError:
            existing = None
        # Bỏ trống password khi sửa hệ đã có = giữ nguyên mật khẩu cũ.
        if not body.get("password"):
            body["password"] = existing.password if existing else ""
        # Gộp lên cấu hình đang có thay vì dựng lại từ đầu: form không có đủ
        # mọi trường, mà from_dict lấp chỗ thiếu bằng MẶC ĐỊNH. Không gộp thì
        # sửa mỗi cái URL cũng âm thầm tắt allow_debug và kéo timeout về 30.
        merged = {**existing.to_dict(), **body} if existing else body
        registry.upsert(System.from_dict(name, merged))
        pool.invalidate(name)
        ctx.caps.invalidate(name)
        return JSONResponse({"ok": True})

    @mcp.custom_route("/api/systems/{name}", methods=["DELETE"])
    async def api_delete(request: Request):
        name = request.path_params["name"]
        registry.delete(name)
        pool.invalidate(name)
        ctx.caps.invalidate(name)
        return JSONResponse({"ok": True})

    @mcp.custom_route("/api/systems/{name}/test", methods=["POST"])
    async def api_test(request: Request):
        try:
            system = registry.get(request.path_params["name"])
        except KeyError:
            return JSONResponse({"error": "không biết hệ này"}, status_code=404)
        # probe() dùng httpx đồng bộ — đẩy sang worker thread.
        row = await anyio.to_thread.run_sync(admin.probe, ctx, system)
        from .tools import format as fmt
        return JSONResponse({"result": fmt.connections([row]), "row": row})

    return mcp
