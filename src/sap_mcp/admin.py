"""`python -m sap_mcp.admin`: the plugin's web admin (config in ~/.sap-mcp).

`--check` only imports everything the server needs and prints `OK: ready`.
"""
import os
import sys
import threading
import time
import urllib.request
import webbrowser

# 8766 belongs to run.bat and to the adt-mcp admin.
DEFAULT_PORT = "8767"


def _probe(url: str):
    """Response headers of a running admin, or None when nothing answers."""
    try:
        with urllib.request.urlopen(url, timeout=2) as resp:
            return resp.headers
    except OSError:
        return None


def _open_when_up(url: str) -> None:
    for _ in range(60):
        if _probe(url) is not None:
            webbrowser.open(url)
            return
        time.sleep(1)


def main(argv: list[str] | None = None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    os.environ.setdefault("SAP_MCP_SYSTEMS", "~/.sap-mcp/systems.json")
    os.environ.setdefault("SAP_MCP_PORT", DEFAULT_PORT)
    os.environ.setdefault("PYTHONUTF8", "1")
    url = f"http://127.0.0.1:{os.environ['SAP_MCP_PORT']}/"

    if "--check" in argv:
        from . import __main__, server  # noqa: F401  imports every dependency
        print("OK: ready")
        return
    running = _probe(url)
    if running is not None:
        from .server import CODE_ID
        if running.get("X-SAP-MCP-Code") != CODE_ID:
            # Reusing it would show the old web admin after a plugin update.
            pid = running.get("X-SAP-MCP-PID", "unknown")
            print(f"OLD ADMIN RUNNING at {url} (PID {pid}): it runs another copy of "
                  "the code, e.g. from before a plugin update. Stop it, then run this again.")
            sys.exit(2)
        print(f"ADMIN ALREADY RUNNING at {url}")
        webbrowser.open(url)
        return
    print(f"Web admin: {url}  (config: {os.path.expanduser(os.environ['SAP_MCP_SYSTEMS'])})",
          flush=True)
    threading.Thread(target=_open_when_up, args=(url,), daemon=True).start()
    from .__main__ import main as run
    run()


if __name__ == "__main__":
    main()
