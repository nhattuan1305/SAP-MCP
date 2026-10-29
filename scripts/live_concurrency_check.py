# scripts/live_concurrency_check.py
"""Kiểm chứng trên hệ thật, QUA GIAO THỨC MCP, rằng tool không còn khoá server.

Test unit đo lớp bọc, test integration đo tầng adt/. Cả hai đều bỏ qua đúng
đoạn giữa: FastMCP → uvicorn → tool. Script này chạy server thật rồi:

  1. gọi GetSource có cửa sổ, xem có đúng là một đoạn không
  2. gọi hai tool cùng lúc, xem tổng thời gian có nhỏ hơn tổng từng cái
  3. gọi web admin TRONG KHI một tool đang chạy

Chỉ đọc, không ghi gì lên SAP.

    SAP_MCP_SYSTEMS=./systems.json python scripts/live_concurrency_check.py DEV
"""
import asyncio
import os
import socket
import subprocess
import sys
import time

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

SYSTEM = sys.argv[1] if len(sys.argv) > 1 else "DEV"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def text_of(result) -> str:
    return "\n".join(c.text for c in result.content if hasattr(c, "text"))


async def wait_ready(url: str, timeout: float = 40.0) -> None:
    import httpx
    deadline = time.monotonic() + timeout
    async with httpx.AsyncClient() as client:
        while time.monotonic() < deadline:
            try:
                await client.get(url, timeout=2.0)
                return
            except httpx.HTTPError:
                await asyncio.sleep(0.3)
    raise RuntimeError(f"server không lên sau {timeout}s")


async def main() -> int:
    port = free_port()
    env = {**os.environ, "SAP_MCP_PORT": str(port), "SAP_MCP_MODE": "expert",
           "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}
    proc = subprocess.Popen([sys.executable, "-m", "sap_mcp"], env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    failures = []
    try:
        await wait_ready(f"http://127.0.0.1:{port}/")
        async with streamablehttp_client(f"http://127.0.0.1:{port}/mcp") as (r, w, _):
            async with ClientSession(r, w) as mcp:
                await mcp.initialize()
                tools = await mcp.list_tools()
                print(f"server lên, {len(tools.tools)} tool")

                # 1 — cửa sổ source
                whole = text_of(await mcp.call_tool(
                    "GetSource", {"system": SYSTEM, "object_type": "CLAS",
                                  "name": "ZCL_MCP_RUNNER"}))
                win = text_of(await mcp.call_tool(
                    "GetSource", {"system": SYSTEM, "object_type": "CLAS",
                                  "name": "ZCL_MCP_RUNNER",
                                  "around": "cl_salv_bs_runtime_info",
                                  "context": 5}))
                print(f"\n1) GetSource: cả class {len(whole)} ký tự, "
                      f"cửa sổ {len(win)} ký tự")
                print("   " + win.split("\n")[0])
                if len(win) >= len(whole):
                    failures.append("cửa sổ không nhỏ hơn cả class")
                if "cl_salv_bs_runtime_info" not in win.lower():
                    failures.append("cửa sổ không chứa ký hiệu đã hỏi")

                # 2 — hai tool cùng lúc
                async def timed(name, args):
                    t0 = time.monotonic()
                    out = text_of(await mcp.call_tool(name, args))
                    return time.monotonic() - t0, out

                solo, _ = await timed("RunQuery", {
                    "system": SYSTEM, "sql": "SELECT bukrs FROM t001",
                    "max_rows": 5})
                t0 = time.monotonic()
                pair = await asyncio.gather(
                    timed("RunQuery", {"system": SYSTEM,
                                       "sql": "SELECT bukrs FROM t001",
                                       "max_rows": 5}),
                    timed("GetSource", {"system": SYSTEM, "object_type": "CLAS",
                                        "name": "ZCL_MCP_RUNNER",
                                        "from_line": 1, "to_line": 5}))
                together = time.monotonic() - t0
                each = sum(d for d, _ in pair)
                print(f"\n2) một tool: {solo:.2f}s | hai tool song song: "
                      f"{together:.2f}s (cộng riêng lẻ {each:.2f}s)")
                if any(o.startswith("Error") for _, o in pair):
                    failures.append("một trong hai tool trả lỗi")

                # 3 — web admin trong lúc tool đang chạy
                import httpx
                async with httpx.AsyncClient() as client:
                    slow = asyncio.create_task(timed("GetPackage", {
                        "system": SYSTEM, "package": "$TMP"}))
                    await asyncio.sleep(0.05)
                    t0 = time.monotonic()
                    resp = await client.get(
                        f"http://127.0.0.1:{port}/api/systems", timeout=10)
                    admin = time.monotonic() - t0
                    tool_seconds, _ = await slow
                print(f"\n3) GetPackage chạy {tool_seconds:.2f}s; trong lúc đó "
                      f"web admin trả lời sau {admin:.2f}s (HTTP {resp.status_code})")
                if resp.status_code != 200:
                    failures.append(f"web admin trả {resp.status_code}")
                if admin > 1.0:
                    failures.append(
                        f"web admin bị tool chặn {admin:.2f}s — event loop vẫn tắc")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=30)
        except subprocess.TimeoutExpired:
            proc.kill()

    print()
    if failures:
        for f in failures:
            print(f"HỎNG: {f}")
        return 1
    print("Tất cả đều đạt.")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
