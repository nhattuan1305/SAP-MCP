# tests/unit/test_tool_registry.py
import httpx

from sap_mcp.config.capabilities import Capabilities
from sap_mcp.config.registry import System, SystemRegistry
from sap_mcp.tools._registry import (ToolContext, call, make_gate,
                                     parse_disabled, resolve_mode)
from sap_mcp.transport.errors import AdtError
from sap_mcp.transport.pool import SessionPool


class FakeMCP:
    def __init__(self):
        self.registered = []

    def tool(self, name=None):
        def deco(fn):
            self.registered.append(name or fn.__name__)
            return fn
        return deco


def test_resolve_mode_defaults_to_focused():
    assert resolve_mode(None) == "focused"
    assert resolve_mode("EXPERT") == "expert"
    assert resolve_mode("nonsense") == "focused"


def test_hyperfocused_falls_back_to_focused_for_now():
    assert resolve_mode("hyperfocused") == "focused"


def test_parse_disabled_accepts_comma_and_concatenated_forms():
    assert parse_disabled("C") == {"C"}
    assert parse_disabled("C,T") == {"C", "T"}
    assert parse_disabled("CT") == {"C", "T"}
    assert parse_disabled("gc,c") == {"GC", "C"}
    assert parse_disabled(None) == set()


def test_core_tool_registers_regardless_of_disabled_groups():
    mcp = FakeMCP()
    tool = make_gate(mcp, "focused", {"C", "T"})

    @tool("GetSource")
    def get_source():
        return "x"

    assert mcp.registered == ["GetSource"]


def test_tool_name_is_independent_of_function_name():
    mcp = FakeMCP()
    tool = make_gate(mcp, "focused", set())

    @tool("GetPackage")
    def list_package():
        return "x"

    assert mcp.registered == ["GetPackage"]


def test_expert_tool_hidden_in_focused_mode():
    mcp = FakeMCP()
    tool = make_gate(mcp, "focused", set())

    @tool("DeleteObject", expert=True)
    def delete_object():
        return "x"

    assert mcp.registered == []


def test_expert_tool_visible_in_expert_mode():
    mcp = FakeMCP()
    tool = make_gate(mcp, "expert", set())

    @tool("DeleteObject", expert=True)
    def delete_object():
        return "x"

    assert mcp.registered == ["DeleteObject"]


def test_grouped_tool_dropped_when_group_disabled():
    mcp = FakeMCP()
    tool = make_gate(mcp, "expert", {"C"})

    @tool("ListTransports", group="C")
    def list_transports():
        return "x"

    assert mcp.registered == []


def test_grouped_tool_kept_when_group_enabled():
    mcp = FakeMCP()
    tool = make_gate(mcp, "expert", {"T"})

    @tool("ListTransports", group="C")
    def list_transports():
        return "x"

    assert mcp.registered == ["ListTransports"]


def context(tmp_path) -> ToolContext:
    reg = SystemRegistry(str(tmp_path / "s.json"))
    reg.upsert(System.from_dict("DEV", {"url": "https://sap:44300",
                                        "username": "U"}))
    pool = SessionPool(
        transport_factory=lambda s: httpx.MockTransport(
            lambda r: httpx.Response(200, text="ok")))
    return ToolContext(registry=reg, pool=pool, caps=Capabilities())


def test_call_reports_unknown_system(tmp_path):
    out = call(context(tmp_path), "QAS", lambda s: "never")
    assert out.startswith("Error:") and "QAS" in out and "DEV" in out


def test_call_passes_session_to_callback(tmp_path):
    assert call(context(tmp_path), "DEV", lambda s: s.system.name) == "DEV"


def test_call_converts_adt_error_to_text(tmp_path):
    def boom(session):
        raise AdtError(404, "", "không có", "DEV", "đọc ZCL_A")

    out = call(context(tmp_path), "DEV", boom)
    assert out.startswith("Error:") and "404" in out


def test_call_converts_value_error_to_text(tmp_path):
    def boom(session):
        raise ValueError("object_type 'ZZZ' không hợp lệ")

    assert call(context(tmp_path), "DEV", boom) == \
        "Error: object_type 'ZZZ' không hợp lệ"


def test_call_requires_capability_when_asked(tmp_path):
    out = call(context(tmp_path), "DEV", lambda s: "ok", feature="atc")
    assert out.startswith("Error:") and "atc" in out


def test_require_write_helper(tmp_path):
    from sap_mcp.tools._registry import require_write
    ctx = context(tmp_path)
    system = ctx.registry.get("DEV")
    assert require_write(system) is not None and "allow_write" in require_write(system)
    system.allow_write = True
    assert require_write(system) is None


def test_call_converts_unexpected_error_to_text(tmp_path):
    def boom(session):
        raise KeyError("thiếu khoá")

    out = call(context(tmp_path), "DEV", boom)
    assert out.startswith("Error:")
    assert "KeyError" in out
    assert "DEV" in out


def test_call_still_prefers_specific_handlers(tmp_path):
    def boom(session):
        raise ValueError("xyz")

    assert call(context(tmp_path), "DEV", boom) == "Error: xyz"


def test_resolve_system_returns_error_string_for_unknown_name(tmp_path):
    from sap_mcp.tools._registry import ToolContext, resolve_system
    from sap_mcp.config.capabilities import Capabilities
    from sap_mcp.config.registry import SystemRegistry
    from sap_mcp.transport.pool import SessionPool

    path = tmp_path / "systems.json"
    path.write_text('{"DEV": {"url": "https://sap:44300"}}', encoding="utf-8")
    ctx = ToolContext(registry=SystemRegistry(str(path)), pool=SessionPool(),
                      caps=Capabilities())
    assert resolve_system(ctx, "DEV").name == "DEV"
    out = resolve_system(ctx, "KHONGCO")
    assert isinstance(out, str) and "KHONGCO" in out and "DEV" in out


def test_guard_turns_every_exception_into_a_string():
    from sap_mcp.tools._registry import guard
    from sap_mcp.transport.errors import AdtError

    assert guard("DEV", lambda: "OK") == "OK"
    assert guard("DEV", lambda: (_ for _ in ()).throw(ValueError("hong"))) == "Error: hong"
    out = guard("DEV", lambda: (_ for _ in ()).throw(KeyError("x")))
    assert out.startswith("Error: internal error") and "KeyError" in out
    bad = guard("DEV", lambda: (_ for _ in ()).throw(
        AdtError(500, "", "vo", "DEV", "thu")))
    assert bad.startswith("Error:")


def test_require_debug_blocks_when_flag_is_off():
    from sap_mcp.tools._registry import require_debug
    from sap_mcp.config.registry import System

    off = System.from_dict("DEV", {"url": "https://sap:44300"})
    assert "allow_debug" in require_debug(off)
    on = System.from_dict("DEV", {"url": "https://sap:44300", "allow_debug": True})
    assert require_debug(on) is None


def test_resolve_system_ignores_case(tmp_path):
    from sap_mcp.tools._registry import resolve_system

    path = tmp_path / "systems.json"
    path.write_text('{"DEV": {"url": "https://sap:44300"}}', encoding="utf-8")
    ctx = ToolContext(registry=SystemRegistry(str(path)), pool=SessionPool(),
                      caps=Capabilities())
    assert resolve_system(ctx, "dev").name == "DEV"
    s = resolve_system(ctx, "dev:999:en")
    assert (s.name, s.client, s.language) == ("DEV:999:EN", "999", "EN")
