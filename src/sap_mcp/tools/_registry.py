# src/sap_mcp/tools/_registry.py
"""Ngữ cảnh dùng chung cho tool + cổng lọc theo mode/group (mô hình vsp)."""
import dataclasses
import functools
import inspect
import re
from dataclasses import dataclass
from typing import Callable

import anyio

from ..config.capabilities import Capabilities
from ..config.registry import System, SystemRegistry
from ..config.safety import debug_disabled_message, write_disabled_message
from ..transport.errors import AdtError
from ..transport.pool import SessionPool
from ..transport.session import AdtSession

# Tool lõi không có group — luôn đăng ký. Chỉ vùng tính năng tuỳ chọn mới có mã.
# P1 hiện thực nhóm C; phần còn lại là chỗ trống cho P2–P5.
GROUPS = {
    "C": "CTS / transport request",       # P1
    "T": "test (unit test, ATC)",         # P2
    "N": "i18n / bản dịch",               # P3
    "G": "abapGit", "GC": "gCTS",         # P4
    "R": "chạy report", "I": "cài đặt",   # P4
    "D": "ABAP debugger", "H": "AMDP debugger",   # P5
    "P": "chẩn đoán runtime (dump, trace)",
    "5": "UI5/BSP", "U": "UI5/BSP", "X": "thử nghiệm",
}

MODES = ("focused", "expert")


@dataclass(frozen=True)
class ToolContext:
    registry: SystemRegistry
    pool: SessionPool
    caps: Capabilities


def resolve_mode(value: str | None) -> str:
    """'expert' nếu được yêu cầu rõ ràng, ngược lại 'focused'.

    'hyperfocused' của vsp (một tool SAP vạn năng) chưa hiện thực ở P1 — tạm
    quy về 'focused' thay vì báo lỗi, để cấu hình sẵn có vẫn chạy được.
    """
    wanted = (value or "").strip().lower()
    return "expert" if wanted == "expert" else "focused"


def parse_disabled(value: str | None) -> set[str]:
    """Nhận cả 'C,T' lẫn dạng nối liền 'CT' như vsp."""
    raw = (value or "").strip().upper()
    if not raw:
        return set()
    if "," in raw:
        codes = {c.strip() for c in raw.split(",") if c.strip()}
    else:
        codes, index = set(), 0
        while index < len(raw):          # 'GC' là mã hai ký tự, phải ưu tiên
            if raw[index:index + 2] == "GC":
                codes.add("GC")
                index += 2
            else:
                codes.add(raw[index])
                index += 1
    return {c for c in codes if c in GROUPS}


def threaded(fn: Callable) -> Callable:
    """Đưa một tool đồng bộ sang worker thread trước khi đăng ký.

    FastMCP gọi THẲNG hàm đồng bộ trên event loop::

        if fn_is_async: return await fn(**kw)
        else:           return fn(**kw)

    Mọi tool ở đây đều gọi HTTP tới SAP và chặn hàng chục giây. Để nguyên thì
    một lời gọi khoá cả server, và hậu quả nặng nhất rơi đúng vào nhóm D:
    RunReport chặn tới `timeout × 6`, mà trong quãng đó agent không gọi nổi
    DebuggerPoll để thả debuggee — đúng cái bẫy tự-khoá mà DebuggerListen đã
    tránh ở tầng dưới. Ngoài ra hai hệ khác nhau chặn lẫn nhau dù SessionPool
    đã tách khoá theo từng hệ, và web admin đứng hình.

    Không dùng abandon_on_cancel: client bỏ ngang thì vẫn phải chờ lời gọi SAP
    chạy hết. Bỏ luồng giữa chừng là bỏ lại một object đang khoá trên hệ.
    """
    if inspect.iscoroutinefunction(fn):
        return fn

    # functools.wraps giữ nguyên __doc__ và __annotations__ nên FastMCP vẫn
    # dựng đúng schema tham số; inspect.iscoroutinefunction KHÔNG lần theo
    # __wrapped__ nên nó thấy đây là coroutine và chịu await.
    @functools.wraps(fn)
    async def run_in_thread(**kwargs):
        return await anyio.to_thread.run_sync(functools.partial(fn, **kwargs))

    return run_in_thread


def make_gate(mcp, mode: str, disabled: set[str]) -> Callable:
    """Trả decorator @tool(name, group=None, expert=False) đăng ký có điều kiện."""
    def tool(name: str, group: str | None = None, expert: bool = False):
        def deco(fn):
            if group and group in disabled:
                return fn
            if expert and mode != "expert":
                return fn
            return mcp.tool(name=name)(threaded(fn))
        return deco
    return tool


def require_write(system: System) -> str | None:
    """None nếu hệ cho phép ghi, ngược lại câu lỗi giải thích."""
    if system.allow_write:
        return None
    return write_disabled_message(system)


def require_debug(system: System) -> str | None:
    """None nếu hệ cho phép debug, ngược lại câu lỗi giải thích."""
    if system.allow_debug:
        return None
    return debug_disabled_message(system)


def resolve_system(ctx: ToolContext, name: str) -> System | str:
    """System đã cấu hình, hoặc câu lỗi liệt kê các tên hợp lệ.

    Nhận thêm hậu tố đổi client/ngôn ngữ cho riêng lời gọi đó:
    'NDK:410', 'NDK:EN', 'NDK:410:EN'. Hệ dẫn xuất mang tên đầy đủ
    ('NDK:410') nên có session, lock handle và cache feature riêng —
    không lẫn với hệ gốc.
    """
    base, *suffix = (name or "").split(":")
    try:
        system = ctx.registry.get(base)
    except KeyError:
        known = ", ".join(s.name for s in ctx.registry.list()) or "(chưa có hệ nào)"
        return f"Error: không biết hệ {base!r}. Đã cấu hình: {known}"
    if not suffix:
        return system
    changes = {"name": name}
    for part in suffix:
        if re.fullmatch(r"\d{3}", part):
            changes["client"] = part
        elif re.fullmatch(r"[A-Za-z]{2}", part):
            changes["language"] = part.upper()
        else:
            return (f"Error: hậu tố {part!r} trong {name!r} không hợp lệ. "
                    f"Dạng đúng: HỆ:CLIENT, HỆ:NGÔN_NGỮ hoặc HỆ:CLIENT:NGÔN_NGỮ "
                    f"(vd. {base}:410, {base}:EN, {base}:410:EN)")
    return dataclasses.replace(system, **changes)


def guard(system_name: str, fn: Callable[[], str]) -> str:
    """Chạy fn, biến mọi lỗi thành chuỗi 'Error: …'.

    Bất biến của lớp tools: KHÔNG bao giờ ném ra giao thức MCP. Một lỗi lập
    trình (KeyError trong formatter, TypeError...) phải thành câu lỗi đọc được,
    kèm loại exception để còn lần ra được, chứ không được làm đứt phiên agent.
    """
    try:
        return fn()
    except AdtError as e:
        return str(e)
    except ValueError as e:
        return f"Error: {e}"
    except Exception as e:  # noqa: BLE001
        return (f"Error: lỗi nội bộ khi làm việc với hệ {system_name!r}: "
                f"{type(e).__name__}: {e}")


def call(ctx: ToolContext, system_name: str,
         fn: Callable[[AdtSession], str], feature: str | None = None) -> str:
    """Giải tên hệ → mượn session → chạy fn, mọi lỗi thành chuỗi 'Error: …'."""
    system = resolve_system(ctx, system_name)
    if isinstance(system, str):
        return system

    def run() -> str:
        with ctx.pool.use(system) as session:
            if feature:
                missing = ctx.caps.require(session, feature)
                if missing:
                    return missing
            return fn(session)

    return guard(system_name, run)
