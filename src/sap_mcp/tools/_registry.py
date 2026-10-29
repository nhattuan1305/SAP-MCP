import dataclasses
import functools
import inspect
import re
from dataclasses import dataclass
from typing import Callable

import anyio

from ..config.capabilities import Capabilities
from ..config.registry import System, SystemRegistry
from ..config.safety import (debug_disabled_message, delete_disabled_message,
                             write_disabled_message)
from ..transport.errors import AdtError
from ..transport.pool import SessionPool
from ..transport.session import AdtSession

GROUPS = {
    "C": "CTS / transport requests",
    "T": "testing (unit tests, ATC)",
    "N": "i18n / translations",
    "G": "abapGit", "GC": "gCTS",
    "R": "report execution", "I": "installation",
    "D": "ABAP debugger", "H": "AMDP debugger",
    "P": "runtime diagnostics (dumps, traces)",
    "5": "UI5/BSP", "U": "UI5/BSP", "X": "experimental",
}

MODES = ("focused", "expert")


@dataclass(frozen=True)
class ToolContext:
    registry: SystemRegistry
    pool: SessionPool
    caps: Capabilities


def resolve_mode(value: str | None) -> str:
    wanted = (value or "").strip().lower()
    return "expert" if wanted == "expert" else "focused"


def parse_disabled(value: str | None) -> set[str]:
    raw = (value or "").strip().upper()
    if not raw:
        return set()
    if "," in raw:
        codes = {c.strip() for c in raw.split(",") if c.strip()}
    else:
        codes, index = set(), 0
        while index < len(raw):
            if raw[index:index + 2] == "GC":
                codes.add("GC")
                index += 2
            else:
                codes.add(raw[index])
                index += 1
    return {c for c in codes if c in GROUPS}


def threaded(fn: Callable) -> Callable:
    if inspect.iscoroutinefunction(fn):
        return fn

    @functools.wraps(fn)
    async def run_in_thread(**kwargs):
        return await anyio.to_thread.run_sync(functools.partial(fn, **kwargs))

    return run_in_thread


def make_gate(mcp, mode: str, disabled: set[str]) -> Callable:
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
    if system.allow_write:
        return None
    return write_disabled_message(system)


def require_delete(system: System) -> str | None:
    if not system.allow_write:
        return write_disabled_message(system)
    if system.allow_delete:
        return None
    return delete_disabled_message(system)


def require_debug(system: System) -> str | None:
    if system.allow_debug:
        return None
    return debug_disabled_message(system)


def resolve_system(ctx: ToolContext, name: str) -> System | str:
    base, *suffix = (name or "").strip().split(":")
    systems = ctx.registry.list()
    system = next((s for s in systems if s.name == base), None) or next(
        (s for s in systems if s.name.upper() == base.upper()), None)
    if system is None:
        known = ", ".join(s.name for s in systems) or "(none configured)"
        return f"Error: unknown system {base!r}. Configured systems: {known}"
    if not suffix:
        return system
    changes = {"name": ":".join([system.name, *(p.upper() for p in suffix)])}
    for part in suffix:
        if re.fullmatch(r"\d{3}", part):
            changes["client"] = part
        elif re.fullmatch(r"[A-Za-z]{2}", part):
            changes["language"] = part.upper()
        else:
            return (f"Error: invalid suffix {part!r} in {name!r}. "
                    f"Valid forms: SYS:CLIENT, SYS:LANGUAGE or SYS:CLIENT:LANGUAGE "
                    f"(e.g. {base}:410, {base}:EN, {base}:410:EN)")
    return dataclasses.replace(system, **changes)


def guard(system_name: str, fn: Callable[[], str]) -> str:
    try:
        return fn()
    except AdtError as e:
        return str(e)
    except ValueError as e:
        return f"Error: {e}"
    except Exception as e:  # noqa: BLE001
        return (f"Error: internal error while working with system {system_name!r}: "
                f"{type(e).__name__}: {e}")


def call(ctx: ToolContext, system_name: str,
         fn: Callable[[AdtSession], str], feature: str | None = None) -> str:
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
