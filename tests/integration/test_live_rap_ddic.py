# tests/integration/test_live_rap_ddic.py
"""Table type, lock object, CDS access control and service binding publish on
a real system. Probe objects live in $TMP; the last test deletes them through
the DeleteObject path, so it also proves those types can be deleted."""
import pytest

from sap_mcp.adt import (crud, ddicwrite, deletion, devtools, edit, query,
                         servicebinding, source)

pytestmark = pytest.mark.integration

PKG = "$TMP"
TAB, CDS, TT, ENQU = "ZMCP_RAP_TAB", "ZMCP_RAP_CDS", "ZMCP_RAP_TT", "EZMCP_RAP"
SD, SB = "ZMCP_RAP_SD", "ZMCP_RAP_SB_O4"
# Dependents first.
PROBES = [("SRVB", SB), ("SRVD", SD), ("DCLS", CDS), ("DDLS", CDS),
          ("ENQU", ENQU), ("TTYP", TT), ("TABL", TAB)]

TABLE_SRC = """@EndUserText.label : 'MCP RAP probe'
@AbapCatalog.enhancement.category : #NOT_EXTENSIBLE
@AbapCatalog.tableCategory : #TRANSPARENT
@AbapCatalog.deliveryClass : #A
@AbapCatalog.dataMaintenance : #RESTRICTED
define table zmcp_rap_tab {
  key client : abap.clnt not null;
  key id     : abap.char(10) not null;
  bukrs      : abap.char(4);
}
"""
CDS_SRC = """@AccessControl.authorizationCheck: #CHECK
@EndUserText.label: 'MCP RAP probe'
define view entity ZMCP_RAP_CDS as select from zmcp_rap_tab {
  key id,
  bukrs
}
"""
DCL_SRC = """@EndUserText.label: 'MCP RAP probe'
@MappingRole: true
define role ZMCP_RAP_CDS {
  grant select on ZMCP_RAP_CDS
    where ( bukrs ) = aspect pfcg_auth( F_BKPF_BUK, BUKRS, ACTVT = '03' );
}
"""
SD_SRC = ("@EndUserText.label: 'MCP RAP probe'\n"
          "define service ZMCP_RAP_SD {\n  expose ZMCP_RAP_CDS;\n}\n")


def _drop(session):
    for code, name in PROBES:
        try:
            if code == "SRVB" and crud.exists(session, code, name):
                servicebinding.publish(session, name, unpublish=True)
            if crud.exists(session, code, name):
                crud.delete(session, code, name)
        except Exception:  # cleanup must not hide the test result
            pass


@pytest.fixture(scope="module", autouse=True)
def clean(pool, system):
    with pool.use(system) as s:
        _drop(s)
    yield
    with pool.use(system) as s:
        _drop(s)


def write(session, code, name, src):
    out = edit.write_source(session, code, name, src, PKG, None, True, None,
                            None, "MCP RAP probe")
    assert out.startswith("OK"), out


def test_table_view_and_access_control(session):
    write(session, "TABL", TAB, TABLE_SRC)
    write(session, "DDLS", CDS, CDS_SRC)
    write(session, "DCLS", CDS, DCL_SRC)
    assert "define role ZMCP_RAP_CDS" in source.get_source(session, "DCLS", CDS)


def test_table_type_sorted_unique_key(session):
    out = ddicwrite.write_table_type(session, TT, "MCP RAP probe",
                                     row_type=TAB, access="sorted",
                                     key_fields=["ID"], unique=True,
                                     package=PKG)
    assert out == f"OK: created TTYP {TT} and activated it", out
    row = query.run_query(session, "SELECT accessmode, keydef, keykind "
                          f"FROM dd40l WHERE typename = '{TT}' "
                          "AND as4local = 'A'", 1)["rows"]
    assert row == [["S", "K", "U"]]


def test_table_type_bad_key_is_rolled_back(session):
    out = ddicwrite.write_table_type(session, TT + "X", "bad", row_type=TAB,
                                     access="sorted", key_fields=["NOPE"],
                                     unique=True, package=PKG)
    assert out.startswith("Error:") and "Rolled back" in out
    assert not crud.exists(session, "TTYP", TT + "X")


def test_lock_object_generates_lock_modules(session):
    out = ddicwrite.write_lock_object(session, ENQU, "MCP RAP probe", TAB,
                                      package=PKG)
    assert out.startswith(f"OK: created ENQU {ENQU}"), out
    fms = query.run_query(session, "SELECT funcname FROM tfdir WHERE funcname "
                          f"IN ( 'ENQUEUE_{ENQU}', 'DEQUEUE_{ENQU}' )", 5)
    assert len(fms["rows"]) == 2
    out = ddicwrite.write_lock_object(session, ENQU, "MCP RAP probe", TAB,
                                      parameters=["CLIENT"], lock_mode="X")
    assert out.startswith(f"OK: updated ENQU {ENQU}"), out


def test_v4_binding_create_publish_unpublish(session):
    write(session, "SRVD", SD, SD_SRC)
    crud.create(session, "SRVB", SB, PKG, "MCP RAP probe", None, SD, "V4")
    assert devtools.activate(session, [("SRVB", SB, None)]) == []
    out = servicebinding.publish(session, SB)
    assert out.startswith("OK") and "Service URL: /sap/opu/odata4/" in out, out
    assert servicebinding.service_url(
        session, servicebinding.read_binding(session, SB))[0] is True
    out = servicebinding.publish(session, SB, unpublish=True)
    assert out.startswith("OK") and "Note:" not in out, out


def test_delete_object_handles_every_new_type(session):
    for code, name in PROBES:
        out = deletion.delete_object(session, code, name)
        assert out.startswith("OK"), (code, out)
        assert not crud.exists(session, code, name), code
