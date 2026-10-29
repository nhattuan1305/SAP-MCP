# scripts/live_debug_report.py
"""Chạy tay chuỗi debug report qua ĐÚNG lớp tool mà agent gọi.

    SAP_MCP_SYSTEMS=./systems.json python scripts/live_debug_report.py DEV ZPG_DEMO_AI
"""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from sap_mcp.config.capabilities import Capabilities        # noqa: E402
from sap_mcp.config.registry import SystemRegistry          # noqa: E402
from sap_mcp.tools import debug as debug_tools              # noqa: E402
from sap_mcp.tools._registry import ToolContext             # noqa: E402
from sap_mcp.transport.debug_pool import DebugSessionPool   # noqa: E402
from sap_mcp.transport.pool import SessionPool              # noqa: E402


class FakeMCP:
    def __init__(self):
        self.tools = {}

    def tool(self, name):
        def deco(fn):
            self.tools[name] = fn
            return fn
        return deco


def executable_line(session, name: str) -> int:
    """Dòng lệnh thực thi đầu tiên trong phần thân report."""
    from sap_mcp.adt import source
    text = source.get_source(session, "PROG", name)
    skip = ("*", '"', "report", "data", "types", "tables", "constants",
            "field-symbols", "parameters", "select-options", "selection-screen",
            "include", "class", "endclass", "method", "endmethod", "form",
            "endform", "define", "at ", "initialization")
    for i, line in enumerate(text.split("\n"), 1):
        low = line.strip().lower()
        if not low or low.startswith(skip):
            continue
        if low.startswith(("start-of-selection", "end-of-selection")):
            continue
        return i
    raise SystemExit("không tìm được dòng thực thi nào")


def main():
    system_name = sys.argv[1] if len(sys.argv) > 1 else "DEV"
    report = sys.argv[2] if len(sys.argv) > 2 else "ZPG_DEMO_AI"
    line = int(sys.argv[3]) if len(sys.argv) > 3 else 0

    registry = SystemRegistry(os.environ.get("SAP_MCP_SYSTEMS", "systems.json"))
    pool = SessionPool()
    ctx = ToolContext(registry=registry, pool=pool, caps=Capabilities())
    mcp = FakeMCP()

    def gate(name, group=None, expert=False):
        def deco(fn):
            mcp.tools[name] = fn
            return fn
        return deco

    manager = debug_tools.register(mcp, ctx, gate, DebugSessionPool())
    t = mcp.tools

    system = registry.get(system_name)
    if not line:
        with pool.use(system) as s:
            line = executable_line(s, report)
    print(f"== breakpoint {report} dòng {line}")

    bp_id = ""
    try:
        out = t["SetBreakpoint"](system_name, "PROG", report, line)
        print(out)
        for token in out.split():
            if token.startswith("KIND="):
                bp_id = token
        if out.startswith("Error"):
            return

        print("\n== DebuggerListen")
        print(t["DebuggerListen"](system_name, 120))

        print("\n== RunReport (agent gọi trực tiếp, không tự mở thread)")
        started = time.time()
        print(t["RunReport"](system_name, report))
        print(f"   (trả về sau {time.time() - started:.1f}s)")

        print("\n== DebuggerPoll")
        state = t["DebuggerPoll"](system_name)
        print(state)
        if "caught" not in state:
            print("!! KHÔNG bắt được debuggee")
            return

        print("\n== DebuggerAttach")
        print(t["DebuggerAttach"](system_name))
        print("\n== DebuggerGetStack")
        print(t["DebuggerGetStack"](system_name))
        print("\n== DebuggerGetVariables SY-SUBRC / SY-TABIX")
        print(t["DebuggerGetVariables"](system_name, ["SY-SUBRC", "SY-TABIX"]))
        print("\n== DebuggerStep stepOver")
        print(t["DebuggerStep"](system_name, "stepOver"))
        print("\n== DebuggerDetach")
        print(t["DebuggerDetach"](system_name))
    finally:
        print("\n== dọn breakpoint")
        for ident in {bp_id} | set(sys.argv[4:]):
            if ident:
                print(t["DeleteBreakpoint"](system_name, ident))
        manager.close_all()
        pool.close_all()


if __name__ == "__main__":
    main()
