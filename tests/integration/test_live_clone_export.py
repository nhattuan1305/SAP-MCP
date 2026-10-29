# tests/integration/test_live_clone_export.py
"""Clone/export/import of a class keeps every include (test classes too).

Needs ZCL_MCP_TOOLTEST in $TMP with a testclasses include (read-only here).
"""
import pytest

from sap_mcp.adt import clone, crud, edit, execute, fileio, source

pytestmark = pytest.mark.integration

ORIGINAL = "ZCL_MCP_TOOLTEST"
PROBE = "ZCL_MCP_CLONE_PROBE"


@pytest.fixture
def probe(session):
    if not crud.exists(session, "CLAS", ORIGINAL):
        pytest.skip(f"{ORIGINAL} not on this system")
    yield PROBE
    try:
        if crud.exists(session, "CLAS", PROBE):
            crud.delete(session, "CLAS", PROBE)
    except Exception:  # teardown must not mask the test result
        pass


def test_clone_export_import_keeps_test_classes(session, probe, tmp_path):
    out = clone.clone_object(session, "CLAS", ORIGINAL, probe, package="$TMP")
    assert out.startswith("OK"), out
    assert "testclasses" in out

    tests = source.get_source(session, "CLAS", probe, include="testclasses")
    assert probe.lower() in tests.lower()
    assert ORIGINAL.lower() + "(" not in tests.lower()

    results = execute.run_unit_tests(session, "CLAS", probe)
    assert results, "clone has no unit tests"
    assert all(r["ok"] for r in results), results

    # Give the probe real local code so every include kind goes to disk.
    locals_ = {
        "definitions": "TYPES ty_probe TYPE i.",
        "macros": "DEFINE probe_noop.\nEND-OF-DEFINITION.",
        "implementations": ("CLASS lcl_probe DEFINITION.\n  PUBLIC SECTION.\n"
                            "    CLASS-METHODS one RETURNING VALUE(r) TYPE i.\n"
                            "ENDCLASS.\nCLASS lcl_probe IMPLEMENTATION.\n"
                            "  METHOD one.\n    r = 1.\n  ENDMETHOD.\nENDCLASS."),
    }
    for include, text in locals_.items():
        out = edit.write_source(session, "CLAS", probe, text, include=include)
        assert out.startswith("OK"), out

    out = fileio.export_to_file(session, "CLAS", probe, str(tmp_path))
    assert out.startswith("OK"), out
    main = tmp_path / f"{probe.lower()}.clas.abap"
    for part in ("", ".testclasses", ".locals_def", ".locals_imp", ".macros"):
        assert str(tmp_path / f"{probe.lower()}.clas{part}.abap") in out, out
        assert (tmp_path / f"{probe.lower()}.clas{part}.abap").is_file()

    # Round trip: drop the class, import from disk, compare every include.
    before = source.class_sources(session, probe)
    crud.delete(session, "CLAS", probe)
    out = fileio.import_from_file(session, str(main), package="$TMP")
    assert out.startswith("OK"), out
    after = source.class_sources(session, probe)
    norm = lambda d: {k: v.replace("\r\n", "\n").rstrip() for k, v in d.items()}
    assert set(after) == {"main", "definitions", "macros", "implementations",
                          "testclasses"}
    assert norm(after) == norm(before)
    results = execute.run_unit_tests(session, "CLAS", probe)
    assert results and all(r["ok"] for r in results), results
