# src/sap_mcp/__main__.py
"""Điểm vào: `python -m sap_mcp` chạy MCP + web admin trên cùng một cổng."""
import hmac
import logging
import os

import uvicorn
from starlette.responses import PlainTextResponse
from uvicorn.config import LOGGING_CONFIG

from .config.registry import SystemRegistry
from .server import build_server
from .transport.pool import SessionPool

DATEFMT = "%Y-%m-%d %H:%M:%S"
LOOPBACK = ("127.0.0.1", "localhost", "::1")


def require_token(app, token: str):
    """Reject requests without `Authorization: Bearer <token>`.

    Requests from this machine to http://127.0.0.1 or localhost pass without
    it, so the web admin still opens in a local browser (browsers cannot add
    the header). The Host check stops a DNS-rebinding page from riding on that.
    """
    expected = f"Bearer {token}".encode()

    async def guarded(scope, receive, send):
        if scope["type"] == "http":
            headers = dict(scope["headers"])
            client = (scope.get("client") or ("",))[0]
            hostname = headers.get(b"host", b"").decode("latin-1")
            hostname = hostname.rsplit(":", 1)[0].strip("[]")
            local = client in LOOPBACK and hostname in LOOPBACK
            got = headers.get(b"authorization", b"")
            if not local and not hmac.compare_digest(got, expected):
                await PlainTextResponse("Unauthorized", status_code=401)(
                    scope, receive, send)
                return
        await app(scope, receive, send)
    return guarded


def configure_logging() -> None:
    """Gắn timestamp vào mọi dòng log, kể cả log truy cập của uvicorn."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt=DATEFMT)
    formatters = LOGGING_CONFIG["formatters"]
    formatters["default"]["fmt"] = "%(asctime)s %(levelprefix)s %(message)s"
    formatters["default"]["datefmt"] = DATEFMT
    formatters["access"]["fmt"] = (
        '%(asctime)s %(levelprefix)s %(client_addr)s - '
        '"%(request_line)s" %(status_code)s')
    formatters["access"]["datefmt"] = DATEFMT


def main() -> None:
    configure_logging()
    root = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
    systems_path = os.environ.get("SAP_MCP_SYSTEMS",
                                  os.path.join(root, "systems.json"))
    port = int(os.environ.get("SAP_MCP_PORT", "8766"))

    registry = SystemRegistry(systems_path)
    pool = SessionPool()
    mcp = build_server(
        registry, pool,
        mode=os.environ.get("SAP_MCP_MODE"),
        disabled=os.environ.get("SAP_MCP_DISABLED_GROUPS"))
    log = logging.getLogger("sap_mcp")
    if os.environ.get("SAP_MCP_TRANSPORT", "http") == "stdio":
        # The MCP client starts this process itself; no port, no web admin.
        # Logs go to stderr, stdout carries the protocol.
        log.info("SAP-MCP on stdio, systems.json: %s", systems_path)
        try:
            mcp.run("stdio")
        finally:
            shutdown(mcp, pool)
        return

    host = os.environ.get("SAP_MCP_HOST", "127.0.0.1")
    token = os.environ.get("SAP_MCP_TOKEN", "")
    if host not in LOOPBACK and not token:
        # Without a token anyone on the LAN acts as the SAP user in systems.json.
        log.error("SAP_MCP_HOST=%s needs SAP_MCP_TOKEN set", host)
        raise SystemExit(1)

    if host not in LOOPBACK:
        # The default Host check only accepts localhost; LAN clients use our IP.
        # The token is the guard instead. Must be set before streamable_http_app().
        mcp.settings.transport_security = None
    app = mcp.streamable_http_app()
    if token:
        app = require_token(app, token)

    log.info("SAP-MCP at http://%s:%s (MCP at /mcp, admin at /)", host, port)
    log.info("systems.json: %s", systems_path)
    try:
        uvicorn.run(app, host=host, port=port)
    except KeyboardInterrupt:
        # Ctrl+C is the normal way to stop; a traceback here looks like a crash.
        log.info("Stopped (Ctrl+C).")
    finally:
        shutdown(mcp, pool)


def shutdown(mcp, pool) -> None:
    # Thả debuggee TRƯỚC khi đóng session: một debuggee bị bỏ treo sẽ giữ
    # một work process của SAP cho tới khi hết hạn.
    manager = getattr(mcp, "debug_manager", None)
    if manager is not None:
        manager.close_all()
    pool.close_all()


if __name__ == "__main__":
    main()
