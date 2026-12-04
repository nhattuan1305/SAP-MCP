# src/sap_mcp/server.py
"""Lắp ráp FastMCP: đăng ký tool theo mode/group + REST route cho web admin."""
import hashlib
import os

import anyio
from mcp.server.fastmcp import FastMCP
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, PlainTextResponse

from .config.capabilities import Capabilities
from .config.registry import System, SystemRegistry
from .tools import (admin, cts, ddic, debug, diagnostics, insight, read,
                    search, texts, workflow, write)
from .tools._registry import (ToolContext, make_gate, parse_disabled,
                              resolve_mode)
from .transport.debug_pool import DebugSessionPool
from .transport.pool import SessionPool

WEB_DIR = os.path.join(os.path.dirname(__file__), "web")
# Each plugin version is installed in its own folder, so the folder identifies the code.
CODE_ID = hashlib.sha1(os.path.abspath(os.path.dirname(__file__)).encode()).hexdigest()[:12]

# Mọi module tool phải có mặt ở đây, nếu không tool của nó không được đăng ký.
# `debug` đứng ngoài vì register() của nó cần DebugSessionPool và trả về
# DebugManager để server dọn lúc tắt.
MODULES = (admin, read, search, write, workflow, cts, diagnostics,
           insight, texts, ddic)

PUBLIC_FIELDS = ("name", "url", "saprouter", "rfc_sysnr", "rfc_library",
                 "client", "language", "username",
                 "verify_ssl", "allow_write", "write_packages",
                 "write_objects", "require_transport", "allow_delete", "allow_debug",
                 "timeout", "debug_timeout", "debug_listen_seconds")


# Sent to the client once per session (MCP server instructions): the workflow
# an agent would otherwise rediscover by trial and error, one failed call at a time.
INSTRUCTIONS = """\
SAP-MCP: read/write on-premise SAP systems via ADT.

Start with ListSystems to learn the system names, clients and languages.

The `system` parameter accepts a per-call suffix: 'DEV:200' (client 200),
'DEV:EN' (English error messages), 'DEV:200:EN'. Documents, BTEs and
customizing are client-dependent: if the user says "DEV-200", use 'DEV:200'.

Common workflows:
- Unknown object type: SearchObject('NAME*') → take the uri → GetSource(uri=...).
- Before writing SQL: GetTableStructure(table) to get the correct column names → RunQuery.
- Who calls this object: FindReferences. If nothing calls it but the code still
  runs → it may be called dynamically: FindExitRegistrations (BTE, BAdI, customer exit).
- Program errors: ListDumps → GetDump.
- Syntax error SAP can fix itself (undeclared variable, unimplemented method,
  missing RAP handler): QuickFix lists SAP's fixes, QuickFix(apply=N) writes one.
- RAP service: WriteSource the DDLS, BDEF, SRVD (DCLS for access control) →
  CreateObject SRVB (expert mode) → Activate → PublishServiceBinding →
  RunHttp to call it; on an OData error read ReadFeed('gateway_log').
- CDS: GetCdsDependencies for the tables behind a view, GetAnnotationChain for
  where a field's label or UI annotation comes from.
- Clean core (S/4HANA Private Cloud, ABAP Cloud): GetApiReleaseState says whether
  a table, CDS view, class or function module is released (C1) and names its
  successor. Extend standard code through a BAdI, not a modification:
  GetBadi (interface, filters, existing implementations) →
  WriteBadiImplementation → EditSource on the implementing class.
- RunReport dumps on reports that need SAP GUI controls: read the dump it
  names with GetDump.

When an error occurs:
- 'Unknown column' / table not found → GetTableStructure, SearchObject.
- Error in Japanese/German → call again with 'SYS:EN'.
- RunQuery returns at most 500 rows → narrow the WHERE clause or use COUNT( * ) / GROUP BY.
- Empty result where data is expected → check the client before concluding.
"""


def _public(system: System) -> dict:
    """Cấu hình hệ để hiển thị — không bao giờ trả password."""
    return {**{f: getattr(system, f) for f in PUBLIC_FIELDS},
            "has_password": bool(system.password)}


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
            return PlainTextResponse("web/index.html is missing", status_code=500)
        with open(path, encoding="utf-8") as f:
            # Lets `python -m sap_mcp.admin` tell an admin left over from an
            # older plugin version apart from one running this code.
            return HTMLResponse(f.read(), headers={
                "X-SAP-MCP-Code": CODE_ID, "X-SAP-MCP-PID": str(os.getpid())})

    @mcp.custom_route("/api/systems", methods=["GET"])
    async def api_list(request: Request):
        return JSONResponse({"systems": [_public(s) for s in registry.list()]})

    @mcp.custom_route("/api/systems", methods=["POST"])
    async def api_upsert(request: Request):
        # Một trang web lạ có thể POST text/plain tới 127.0.0.1 mà không cần
        # preflight CORS; bắt buộc JSON thì trình duyệt phải hỏi trước, và ta
        # không bao giờ đồng ý — nên trang đó không tự bật allow_write được.
        content_type = request.headers.get("content-type", "")
        if content_type.split(";")[0].strip() != "application/json":
            return JSONResponse({"error": "Content-Type must be application/json"},
                                status_code=415)
        body = await request.json()
        name = (body.get("name") or "").strip()
        if not name or not (body.get("url") or "").strip():
            return JSONResponse({"error": "name and url are required"},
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
        try:
            system = System.from_dict(name, merged)
        except (TypeError, ValueError) as e:  # vd timeout không phải số
            return JSONResponse({"error": str(e)}, status_code=400)
        registry.upsert(system)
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
            return JSONResponse({"error": "unknown system"}, status_code=404)
        # probe() dùng httpx đồng bộ — đẩy sang worker thread.
        row = await anyio.to_thread.run_sync(admin.probe, ctx, system)
        from .tools import format as fmt
        return JSONResponse({"result": fmt.connections([row]), "row": row})

    return mcp
