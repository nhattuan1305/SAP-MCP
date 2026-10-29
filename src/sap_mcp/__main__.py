# src/sap_mcp/__main__.py
"""Điểm vào: `python -m sap_mcp` chạy MCP + web admin trên cùng một cổng."""
import logging
import os

from uvicorn.config import LOGGING_CONFIG

from .config.registry import SystemRegistry
from .server import build_server
from .transport.pool import SessionPool

DATEFMT = "%Y-%m-%d %H:%M:%S"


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
    mcp.settings.port = port
    mcp.settings.host = "127.0.0.1"

    log = logging.getLogger("sap_mcp")
    log.info("SAP-MCP tại http://127.0.0.1:%s (MCP ở /mcp, admin ở /)", port)
    log.info("systems.json: %s", systems_path)
    try:
        mcp.run(transport="streamable-http")
    finally:
        # Thả debuggee TRƯỚC khi đóng session: một debuggee bị bỏ treo sẽ giữ
        # một work process của SAP cho tới khi hết hạn.
        manager = getattr(mcp, "debug_manager", None)
        if manager is not None:
            manager.close_all()
        pool.close_all()


if __name__ == "__main__":
    main()
