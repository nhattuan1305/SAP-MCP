# tests/unit/test_server.py
import json

import httpx
import pytest
from starlette.testclient import TestClient

from sap_mcp.config.registry import System, SystemRegistry
from sap_mcp.server import build_server
from sap_mcp.transport.pool import SessionPool

DISCOVERY = b"""<?xml version="1.0"?>
<app:service xmlns:app="http://www.w3.org/2007/app"><app:workspace>
  <app:collection href="/sap/bc/adt/oo/classes"/>
</app:workspace></app:service>"""


def build(tmp_path, mode="focused", disabled=None, handler=None):
    reg = SystemRegistry(str(tmp_path / "systems.json"))
    reg.upsert(System.from_dict("DEV", {"url": "https://sap:44300",
                                        "username": "U"}))
    pool = SessionPool(transport_factory=lambda s: httpx.MockTransport(
        handler or (lambda r: httpx.Response(200, content=DISCOVERY))))
    return build_server(reg, pool, mode=mode, disabled=disabled)


async def tool_names(mcp) -> set[str]:
    return {t.name for t in await mcp.list_tools()}


@pytest.mark.anyio
async def test_focused_mode_registers_85_tools(tmp_path):
    """64 + WriteTextElements, WriteMessageClass, WriteDomain, WriteDataElement, GetAppLog, GetJobLog + CreateTransport + DeleteObject + WriteTableType, WriteLockObject, PublishServiceBinding = 75, + GetApiReleaseState, GetBadi, WriteBadiImplementation = 78, + QuickFix, GetCdsDependencies, GetAnnotationChain, FindUser, SetSQLTrace, ReadFeed, RunHttp = 85."""
    names = await tool_names(build(tmp_path))
    assert len(names) == 85
    assert {"GetApiReleaseState", "GetBadi", "WriteBadiImplementation"} <= names
    assert {"WriteTextElements", "WriteMessageClass", "WriteDomain",
            "WriteDataElement", "GetAppLog", "GetJobLog"} <= names
    assert "GetSource" in names and "ImportFromFile" in names
    assert "RunReport" in names
    assert "DeleteObject" in names
    assert "GetClass" not in names


@pytest.mark.anyio
async def test_expert_mode_registers_98_tools(tmp_path):
    """85 focused + 13 expert-only = 98."""
    names = await tool_names(build(tmp_path, mode="expert"))
    assert len(names) == 98
    assert "DeleteObject" in names and "GetClass" in names
    assert "GrepPackage" in names and "DeleteTransport" in names


@pytest.mark.anyio
async def test_tool_names_are_pascal_case(tmp_path):
    for name in await tool_names(build(tmp_path, mode="expert")):
        assert name[0].isupper(), name
        assert "_" not in name, name


@pytest.mark.anyio
async def test_disabling_cts_group_drops_five_tools(tmp_path):
    full = await tool_names(build(tmp_path, mode="expert"))
    trimmed = await tool_names(build(tmp_path, mode="expert", disabled="C"))
    assert full - trimmed == {"ListTransports", "GetTransport",
                              "CreateTransport", "ReleaseTransport",
                              "DeleteTransport"}


@pytest.mark.anyio
async def test_core_tools_survive_every_disabled_group(tmp_path):
    names = await tool_names(build(tmp_path, mode="expert",
                                   disabled="C,T,G,GC,R,I,D,H,P,5,U,X,N"))
    assert "GetSource" in names and "WriteSource" in names
    assert len(names) == 59


@pytest.mark.anyio
async def test_debug_tools_are_registered_in_focused_mode(tmp_path):
    names = await tool_names(build(tmp_path))
    assert "DebuggerListen" in names and "RunClass" in names


@pytest.mark.anyio
async def test_disabling_group_d_removes_every_debug_tool(tmp_path):
    names = await tool_names(build(tmp_path, disabled="D"))
    assert not [n for n in names if n.startswith("Debugger")]
    assert "RunClass" not in names and "SetBreakpoint" not in names


@pytest.mark.anyio
async def test_group_d_does_not_disturb_the_core_count(tmp_path):
    """Tắt D phải trả về đúng bộ tool của P1, không thừa không thiếu."""
    assert len(await tool_names(build(tmp_path, disabled="D,P"))) == 51
    assert len(await tool_names(build(tmp_path, mode="expert", disabled="D,P"))) == 64


def test_server_exposes_the_debug_manager_for_shutdown(tmp_path):
    """Không dọn được phiên debug lúc tắt là bỏ treo work process của SAP."""
    mcp = build(tmp_path)
    assert hasattr(mcp, "debug_manager")
    assert callable(mcp.debug_manager.close_all)


def test_api_systems_lists_without_password(tmp_path):
    with TestClient(build(tmp_path).streamable_http_app()) as client:
        body = client.get("/api/systems").json()
    assert body["systems"][0]["name"] == "DEV"
    assert "password" not in body["systems"][0]


def test_api_systems_upsert_and_delete(tmp_path):
    mcp = build(tmp_path)
    with TestClient(mcp.streamable_http_app()) as client:
        client.post("/api/systems", json={"name": "QAS",
                                          "url": "https://qas:44300",
                                          "client": "200"})
        names = [s["name"] for s in client.get("/api/systems").json()["systems"]]
        assert "QAS" in names
        client.delete("/api/systems/QAS")
        names = [s["name"] for s in client.get("/api/systems").json()["systems"]]
        assert "QAS" not in names
    assert "QAS" not in json.loads(
        (tmp_path / "systems.json").read_text(encoding="utf-8"))


def test_api_upsert_rejects_missing_url(tmp_path):
    with TestClient(build(tmp_path).streamable_http_app()) as client:
        assert client.post("/api/systems", json={"name": "BAD"}).status_code == 400


def test_api_systems_lists_whether_a_password_is_saved(tmp_path):
    with TestClient(build(tmp_path).streamable_http_app()) as client:
        assert client.get("/api/systems").json()["systems"][0]["has_password"] is False


def test_api_exposes_and_saves_allow_delete(tmp_path):
    with TestClient(build(tmp_path).streamable_http_app()) as client:
        first = client.get("/api/systems").json()["systems"][0]
        assert first["allow_delete"] is False
        assert client.post("/api/systems", json={
            "name": first["name"], "url": first["url"],
            "allow_delete": True}).status_code == 200
        again = client.get("/api/systems").json()["systems"][0]
        assert again["allow_delete"] is True


def test_api_upsert_refuses_non_json_body(tmp_path):
    """text/plain đi qua không cần preflight CORS — trang lạ sẽ tự thêm hệ được."""
    with TestClient(build(tmp_path).streamable_http_app()) as client:
        r = client.post("/api/systems", content=json.dumps(
            {"name": "EVIL", "url": "https://x", "allow_write": True}),
            headers={"Content-Type": "text/plain"})
        assert r.status_code == 415
        names = [s["name"] for s in client.get("/api/systems").json()["systems"]]
    assert "EVIL" not in names


def test_api_upsert_rejects_non_numeric_timeout(tmp_path):
    with TestClient(build(tmp_path).streamable_http_app()) as client:
        r = client.post("/api/systems", json={"name": "QAS", "url": "https://q",
                                              "timeout": "abc"})
    assert r.status_code == 400


def test_api_test_connection_returns_report(tmp_path):
    with TestClient(build(tmp_path).streamable_http_app()) as client:
        assert "DEV" in client.post("/api/systems/DEV/test").json()["result"]


def test_api_test_unknown_system(tmp_path):
    with TestClient(build(tmp_path).streamable_http_app()) as client:
        assert client.post("/api/systems/NOPE/test").status_code == 404


def test_index_serves_admin_page(tmp_path):
    with TestClient(build(tmp_path).streamable_http_app()) as client:
        resp = client.get("/")
    assert resp.status_code == 200 and "SAP-MCP" in resp.text


def test_editing_a_system_keeps_fields_the_form_does_not_send(tmp_path):
    """Form web không có đủ mọi trường, mà System.from_dict lấp chỗ thiếu bằng
    MẶC ĐỊNH. Không gộp lên cấu hình cũ thì sửa mỗi cái URL cũng âm thầm tắt
    allow_debug và kéo timeout về 30 — người dùng không hề được báo."""
    import json

    from starlette.testclient import TestClient

    path = tmp_path / "systems.json"
    path.write_text(json.dumps({"DEV": {
        "url": "https://sap:44300", "username": "U", "password": "bimat",
        "allow_debug": True, "allow_write": True, "timeout": 90,
        "debug_timeout": 7200}}), encoding="utf-8")
    registry = SystemRegistry(str(path))
    app = build_server(registry, SessionPool()).streamable_http_app()

    with TestClient(app) as client:
        r = client.post("/api/systems", json={"name": "DEV",
                                              "url": "https://sap:44301"})
        assert r.status_code == 200, r.text

    after = SystemRegistry(str(path)).get("DEV")
    assert after.url == "https://sap:44301"
    assert after.allow_debug is True, "sửa URL không được tắt allow_debug"
    assert after.allow_write is True
    assert after.timeout == 90
    assert after.debug_timeout == 7200
    assert after.password == "bimat", "password trống = giữ nguyên"


@pytest.mark.anyio
async def test_server_instructions_only_name_real_tools(tmp_path):
    """Instructions go to every agent session; a renamed tool left in them
    sends the agent after something that does not exist."""
    import re

    from sap_mcp.server import INSTRUCTIONS

    mcp = build(tmp_path, mode="expert")
    assert mcp.instructions == INSTRUCTIONS
    named = set(re.findall(r"\b[A-Z][a-z]+(?:[A-Z][a-z]+)+\b", INSTRUCTIONS))
    assert named and named <= await tool_names(mcp), named - await tool_names(mcp)
