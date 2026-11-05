import os

from sap_mcp import admin


def test_check_imports_everything_and_reports_ready(monkeypatch, capsys):
    for name in ("SAP_MCP_PORT", "SAP_MCP_SYSTEMS", "PYTHONUTF8"):
        monkeypatch.setenv(name, "x")  # records the original so teardown restores it
        monkeypatch.delenv(name)
    admin.main(["--check"])
    assert capsys.readouterr().out.strip() == "OK: ready"
    assert os.environ["SAP_MCP_PORT"] == "8767"
    assert os.environ["SAP_MCP_SYSTEMS"] == "~/.sap-mcp/systems.json"


def test_reuses_an_admin_that_is_already_running(monkeypatch, capsys):
    opened = []
    monkeypatch.setenv("SAP_MCP_PORT", "8767")
    monkeypatch.setattr(admin, "_answers", lambda url: True)
    monkeypatch.setattr(admin.webbrowser, "open", opened.append)
    admin.main([])
    assert "ADMIN ALREADY RUNNING" in capsys.readouterr().out
    assert opened == ["http://127.0.0.1:8767/"]
