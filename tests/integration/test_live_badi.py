# tests/integration/test_live_badi.py
"""GetBadi / WriteBadiImplementation trên hệ SAP thật.

Vòng ghi tạo ENHO + class trong $TMP với implementation TẮT (active=False):
BAdI không gọi nó, nên chạy được cả trên hệ dùng chung. Xoá sau cùng.
"""
import pytest

from sap_mcp.adt import crud, enhancements, query

pytestmark = pytest.mark.integration

ENHO = "ZZ_MCP_TEST_BADI_IMPL"
CLASS = "ZCL_ZZ_MCP_TEST_BADI_IMPL"


def _candidate(session) -> dict:
    """A multiple-use, customer-usable BAdI without filters, if the system has one."""
    rows = query.run_query(
        session,
        "SELECT s~badi_name FROM badi_spot AS s WHERE s~badi_name LIKE 'BADI_%' "
        "AND NOT EXISTS ( SELECT badi_name FROM badi_filter "
        "WHERE badi_name = s~badi_name ) ORDER BY s~badi_name", 30)["rows"]
    for (name,) in rows:
        data = enhancements.read(session, name)
        badi = data["badis"][0] if data["badis"] else None
        if badi and badi["interface"] and not badi["internal"] and not badi["single_use"]:
            return {"name": name, "spot": data["name"], "interface": badi["interface"]}
    pytest.skip("no multiple-use BAdI without filters found")


def test_get_badi_reads_definition_and_implementations(session):
    found = _candidate(session)
    data = enhancements.read(session, found["name"])
    assert data["kind"] == "badi"
    assert data["badis"][0]["name"] == found["name"]
    assert "rows" in data["implementations"]


def test_get_badi_points_classic_names_elsewhere(session):
    with pytest.raises(ValueError) as e:
        enhancements.read(session, "ZZ_MCP_NO_SUCH_BADI")
    assert "FindExitRegistrations" in str(e.value)


def test_write_badi_implementation_round_trip(session):
    found = _candidate(session)
    try:
        out = enhancements.write_implementation(
            session, ENHO, found["name"], class_name=CLASS, package="$TMP",
            active=False)
        assert out.startswith("OK"), out
        assert "switched OFF" in out

        impl = enhancements.read(session, ENHO)
        assert impl["kind"] == "implementation"
        row = impl["implementations"][0]
        assert (row["badi"], row["class"], row["active"]) == (found["name"], CLASS, False)

        # Second write updates in place: still one implementation.
        again = enhancements.write_implementation(
            session, ENHO, found["name"], class_name=CLASS, active=False,
            description="SAP-MCP test, updated")
        assert again.startswith("OK"), again
        impls = enhancements.read(session, ENHO)["implementations"]
        assert len(impls) == 1 and impls[0]["text"] == "SAP-MCP test, updated"
    finally:
        for object_type, name in (("ENHO/XHB", ENHO), ("CLAS", CLASS)):
            try:
                if crud.exists(session, object_type, name):
                    crud.delete(session, object_type, name)
            except Exception:  # teardown không được làm hỏng kết quả test
                pass
    assert not crud.exists(session, "ENHO/XHB", ENHO)
