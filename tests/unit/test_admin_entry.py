import os

import pytest

from sap_mcp import admin


def test_check_imports_everything_and_reports_ready(monkeypatch, capsys):
    for name in ("SAP_MCP_PORT", "SAP_MCP_SYSTEMS", "PYTHONUTF8"):
        monkeypatch.setenv(name, "x")  # records the original so teardown restores it
        monkeypatch.delenv(name)
    admin.main(["--check"])
    assert capsys.readouterr().out.strip() == "OK: ready"
    assert os.environ["SAP_MCP_PORT"] == "8767"
    assert os.environ["SAP_MCP_SYSTEMS"] == "~/.sap-mcp/systems.json"


def test_reuses_an_admin_running_this_code(monkeypatch, capsys):
    from sap_mcp.server import CODE_ID
    opened = []
    monkeypatch.setenv("SAP_MCP_PORT", "8767")
    monkeypatch.setattr(admin, "_probe", lambda url: {"X-SAP-MCP-Code": CODE_ID})
    monkeypatch.setattr(admin.webbrowser, "open", opened.append)
    admin.main([])
    assert "ADMIN ALREADY RUNNING" in capsys.readouterr().out
    assert opened == ["http://127.0.0.1:8767/"]


def test_reports_an_admin_left_over_from_an_older_version(monkeypatch, capsys):
    monkeypatch.setattr(admin, "_probe", lambda url: {"X-SAP-MCP-PID": "4242"})
    monkeypatch.setattr(admin.webbrowser, "open", lambda url: pytest.fail("opened"))
    with pytest.raises(SystemExit) as e:
        admin.main([])
    assert e.value.code == 2
    out = capsys.readouterr().out
    assert "OLD ADMIN RUNNING" in out and "PID 4242" in out


def test_index_says_which_code_serves_it(tmp_path):
    from starlette.testclient import TestClient
    from sap_mcp.config.registry import SystemRegistry
    from sap_mcp.server import CODE_ID, build_server
    from sap_mcp.transport.pool import SessionPool
    mcp = build_server(SystemRegistry(str(tmp_path / "s.json")), SessionPool())
    resp = TestClient(mcp.streamable_http_app()).get("/")
    assert resp.headers["X-SAP-MCP-Code"] == CODE_ID
    assert resp.headers["X-SAP-MCP-PID"] == str(os.getpid())
