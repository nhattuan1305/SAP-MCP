# tests/unit/test_skills.py
"""Every tool has a skill and an index row; no skill outlives its tool."""
import asyncio
import pathlib
import re

from sap_mcp.config.registry import SystemRegistry
from sap_mcp.server import INSTRUCTIONS, build_server
from sap_mcp.transport.pool import SessionPool

ROOT = pathlib.Path(__file__).parents[2]
SKILLS = ROOT / ".claude" / "skills"
INDEX = ROOT / "docs" / "tools.md"


def _tools(tmp_path) -> list:
    server = build_server(SystemRegistry(str(tmp_path / "systems.json")),
                          SessionPool(), mode="expert")
    return asyncio.run(server.list_tools())


def skill_name(tool: str) -> str:
    """GetSource -> sap-mcp-get-source, GetSQLTraceState -> sap-mcp-get-sql-trace-state."""
    kebab = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", "-", tool)
    return "sap-mcp-" + kebab.lower()


def test_skill_name():
    assert skill_name("GetSource") == "sap-mcp-get-source"
    assert skill_name("RunATC") == "sap-mcp-run-atc"
    assert skill_name("GetSQLTraceState") == "sap-mcp-get-sql-trace-state"


def _frontmatter(path: pathlib.Path) -> dict:
    text = path.read_text(encoding="utf-8")
    m = re.match(r"---\r?\n(.*?)\r?\n---\r?\n", text, re.S)
    assert m, f"{path}: no YAML frontmatter"
    return dict(line.split(": ", 1) for line in m.group(1).splitlines())


def test_every_tool_has_a_skill_and_no_skill_is_orphaned(tmp_path):
    expected = {skill_name(t.name) for t in _tools(tmp_path)}
    present = {p.parent.name for p in SKILLS.glob("sap-mcp-*/SKILL.md")}
    assert sorted(expected - present) == [], "tools without a skill"
    assert sorted(present - expected) == [], "skills without a tool"


def test_skill_frontmatter(tmp_path):
    for t in _tools(tmp_path):
        folder = skill_name(t.name)
        fm = _frontmatter(SKILLS / folder / "SKILL.md")
        assert set(fm) == {"name", "description"}, folder
        assert fm["name"] == folder
        desc = fm["description"]
        assert 0 < len(desc) <= 1024, f"{folder}: description length"
        assert f"`{t.name}`" in desc, f"{folder}: description must name `{t.name}`"
        # Unquoted YAML: ": " or " #" inside the value breaks the parse.
        assert ": " not in desc and " #" not in desc, f"{folder}: invalid YAML"


def test_index_lists_every_tool_and_the_right_count(tmp_path):
    tools = _tools(tmp_path)
    index = INDEX.read_text(encoding="utf-8")
    missing = [t.name for t in tools if f"| `{t.name}` |" not in index]
    assert missing == []
    assert f"**{len(tools)} tool**" in index


# Real-looking identifiers; only the placeholders of TEMPLATE.md may appear.
SENSITIVE = {
    "transport request": (r"\b[A-Z][A-Z0-9]{2}K9\d{5}\b", {"DEVK900123"}),
    "IPv4 address": (r"\b\d{1,3}(?:\.\d{1,3}){3}\b", {"127.0.0.1", "0.0.0.0"}),
    "e-mail address": (r"\b[\w.+-]+@[\w-]+\.[\w.]+\b", set()),
}


def test_docs_expose_no_environment_data(tmp_path):
    texts = {f.relative_to(ROOT): f.read_text(encoding="utf-8") for f in
             [*SKILLS.rglob("*.md"), *(ROOT / "docs").rglob("*.md"),
              ROOT / "README.md", ROOT / "CLAUDE.md"]}
    texts["INSTRUCTIONS"] = INSTRUCTIONS
    texts.update({f"tool {t.name}": t.description or "" for t in _tools(tmp_path)})
    leaks = [f"{where}: {kind} {m}"
             for where, text in texts.items()
             for kind, (pattern, allowed) in SENSITIVE.items()
             for m in re.findall(pattern, text) if m not in allowed]
    assert leaks == []
