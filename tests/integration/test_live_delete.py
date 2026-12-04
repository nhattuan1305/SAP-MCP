# tests/integration/test_live_delete.py
"""DeleteObject on a real system: which object types the ADT deletion API
can delete. Every probe is a ZMCP_DEL_* object in $TMP (or the empty local
package $ZMCP_DEL_PKG) created by the test itself; standard objects are only
ever passed to the read-only deletion check."""
import dataclasses
from types import SimpleNamespace

import pytest

from sap_mcp.adt import crud, ddicwrite, edit, msgclass
from sap_mcp.config.capabilities import Capabilities
from sap_mcp.config.safety import DEFAULT_WRITE_PACKAGES
from sap_mcp.tools import write
from sap_mcp.tools._registry import ToolContext, make_gate
from sap_mcp.transport.pool import SessionPool

pytestmark = pytest.mark.integration

PKG = "$TMP"
LOCAL_PKG = "$ZMCP_DEL_PKG"
FUGR = "ZMCP_DEL_FUGR"

TABLE_SRC = """@EndUserText.label : 'MCP delete probe'
@AbapCatalog.enhancement.category : #NOT_EXTENSIBLE
@AbapCatalog.tableCategory : #TRANSPARENT
@AbapCatalog.deliveryClass : #A
@AbapCatalog.dataMaintenance : #ALLOWED
define table {name} {{
  key client : abap.clnt not null;
  key id     : abap.numc(10) not null;
  {field}
}}
"""

STRUCT_SRC = """@EndUserText.label : 'MCP delete probe'
@AbapCatalog.enhancement.category : #NOT_EXTENSIBLE
define structure zmcp_del_stru {
  id : abap.numc(10);
}
"""

CLASS_SRC = """CLASS zmcp_del_clas DEFINITION PUBLIC FINAL CREATE PUBLIC.
  PUBLIC SECTION.
    METHODS run RETURNING VALUE(r) TYPE i.
ENDCLASS.
CLASS zmcp_del_clas IMPLEMENTATION.
  METHOD run.
    r = 1.
  ENDMETHOD.
ENDCLASS.
"""

TEST_SRC = """CLASS ltc_probe DEFINITION FINAL FOR TESTING
  DURATION SHORT RISK LEVEL HARMLESS.
  PRIVATE SECTION.
    METHODS run FOR TESTING.
ENDCLASS.
CLASS ltc_probe IMPLEMENTATION.
  METHOD run.
    cl_abap_unit_assert=>assert_equals( act = NEW zmcp_del_clas( )->run( ) exp = 1 ).
  ENDMETHOD.
ENDCLASS.
"""

DDLS_SRC = """@AccessControl.authorizationCheck: #NOT_REQUIRED
@EndUserText.label: 'MCP delete probe'
@Metadata.allowExtensions: true
define view entity ZMCP_DEL_DDLS as select from t000 {
  key mandt,
      mtext
}
"""

DDLX_SRC = """@Metadata.layer: #CUSTOMER
annotate entity ZMCP_DEL_DDLS with
{
  @UI.lineItem: [{ position: 10 }]
  mtext;
}
"""

SRVD_SRC = """@EndUserText.label: 'MCP delete probe'
define service ZMCP_DEL_SRVD {
  expose ZMCP_DEL_DDLS;
}
"""


def ok(text):
    assert text.startswith("OK"), text


def src(code, name, text, **kw):
    return lambda s: ok(edit.write_source(s, code, name, text, package=PKG,
                                          **kw))


def make_class(s):
    src("CLAS", "ZMCP_DEL_CLAS", CLASS_SRC)(s)
    ok(edit.write_source(s, "CLAS", "ZMCP_DEL_CLAS", TEST_SRC,
                         include="testclasses"))


def make_group(s):
    if not crud.exists(s, "FUGR", FUGR):
        crud.create(s, "FUGR", FUGR, PKG, "MCP delete probe")


def make_func(name):
    def run(s):
        make_group(s)
        ok(edit.write_source(s, "FUNC", name,
                             f"FUNCTION {name.lower()}.\nENDFUNCTION.\n",
                             package=PKG, parent=FUGR))
    return run


def make_ddls(s):
    if not crud.exists(s, "DDLS", "ZMCP_DEL_DDLS"):
        src("DDLS", "ZMCP_DEL_DDLS", DDLS_SRC)(s)


def make_on_ddls(code, name, text):
    def run(s):
        make_ddls(s)
        src(code, name, text)(s)
    return run


def make_dtel(name):
    return lambda s: ok(ddicwrite.write_data_element(
        s, name, "MCP delete probe", data_type="CHAR", length=10,
        labels={"short": "Probe", "medium": "Probe", "long": "Probe",
                "heading": "Probe"}, package=PKG))


# (type, name, parent, creator) in the order they are deleted.
MATRIX = [
    ("PROG", "ZMCP_DEL_PROG", None,
     src("PROG", "ZMCP_DEL_PROG", "REPORT zmcp_del_prog.\nWRITE 'x'.\n")),
    ("INCL", "ZMCP_DEL_INCL", None,
     src("INCL", "ZMCP_DEL_INCL", "DATA gv_probe TYPE i.\n")),
    ("CLAS", "ZMCP_DEL_CLAS", None, make_class),
    ("INTF", "ZMCP_DEL_INTF", None,
     src("INTF", "ZMCP_DEL_INTF",
         "INTERFACE zmcp_del_intf PUBLIC.\n  METHODS run.\nENDINTERFACE.\n")),
    ("FUNC", "ZMCP_DEL_FUNC2", FUGR, make_func("ZMCP_DEL_FUNC2")),
    ("FUGR", FUGR, None, make_func("ZMCP_DEL_FUNC")),
    ("TABL", "ZMCP_DEL_TABL", None,
     src("TABL", "ZMCP_DEL_TABL",
         TABLE_SRC.format(name="zmcp_del_tabl", field="text : abap.char(20);"))),
    ("STRU", "ZMCP_DEL_STRU", None, src("STRU", "ZMCP_DEL_STRU", STRUCT_SRC)),
    ("DTEL", "ZMCP_DEL_DTEL", None, make_dtel("ZMCP_DEL_DTEL")),
    ("DOMA", "ZMCP_DEL_DOMA", None,
     lambda s: ok(ddicwrite.write_domain(s, "ZMCP_DEL_DOMA", "MCP delete probe",
                                         "CHAR", 10, package=PKG))),
    ("MSAG", "ZMCP_DEL_MSAG", None,
     lambda s: ok(msgclass.write(s, "ZMCP_DEL_MSAG", {"001": "Probe"},
                                 "MCP delete probe", PKG))),
    ("SRVD", "ZMCP_DEL_SRVD", None,
     make_on_ddls("SRVD", "ZMCP_DEL_SRVD", SRVD_SRC)),
    ("DDLX", "ZMCP_DEL_DDLX", None,
     make_on_ddls("DDLX", "ZMCP_DEL_DDLX", DDLX_SRC)),
    ("DDLS", "ZMCP_DEL_DDLS", None, make_ddls),
    ("DEVC", LOCAL_PKG, None,
     lambda s: crud.create_package(s, LOCAL_PKG, "MCP delete probe", PKG)),
]

DEPENDENT = [("TABL", "ZMCP_DEL_TABL2", None), ("DTEL", "ZMCP_DEL_DTEL2", None)]
SHELLS = [("PROG", "ZMCP_DEL_SHELL"), ("TABL", "ZMCP_DEL_SHELLT")]
ALL = ([(c, n, p) for c, n, p, _ in MATRIX] + DEPENDENT
       + [(c, n, None) for c, n in SHELLS] + [("FUNC", "ZMCP_DEL_FUNC", FUGR)])
# Children before their parents, the package last.
CLEANUP = sorted(ALL, key=lambda o: (o[0] == "DEVC", o[0] == "DDLS",
                                     o[0] == "FUGR", o[0] in ("DTEL", "DOMA")))


def drop_probes(session):
    for code, name, parent in CLEANUP:
        try:
            if crud.exists(session, code, name, parent):
                crud.delete(session, code, name, parent=parent)
        except Exception:  # cleanup must not hide the test result
            pass


@pytest.fixture(scope="module", autouse=True)
def clean(pool, system):
    with pool.use(system) as s:
        drop_probes(s)
    yield
    with pool.use(system) as s:
        drop_probes(s)


def tool_for(system, **over):
    target = dataclasses.replace(
        system, **{"allow_delete": True,
                   # None = DEFAULT_WRITE_PACKAGES; spelling that out keeps $TMP.
                   "write_packages": [*(system.write_packages
                                        or DEFAULT_WRITE_PACKAGES), "$ZMCP_DEL*"],
                   **over})
    mcp = SimpleNamespace(fns={})

    def capture(name=None):
        def deco(fn):
            mcp.fns[name] = fn
            return fn
        return deco

    mcp.tool = capture
    ctx = ToolContext(registry=SimpleNamespace(list=lambda: [target]),
                      pool=SessionPool(), caps=Capabilities())
    write.register(mcp, ctx, make_gate(mcp, "focused", set()))
    fn = getattr(mcp.fns["DeleteObject"], "__wrapped__", mcp.fns["DeleteObject"])
    return lambda *a, **kw: fn(target.name, *a, **kw)


@pytest.fixture(scope="module")
def delete_tool(system):
    return tool_for(system)


@pytest.mark.parametrize("code,name,parent,create", MATRIX,
                         ids=[m[0] for m in MATRIX])
def test_delete_matrix(session, delete_tool, code, name, parent, create):
    create(session)
    assert crud.exists(session, code, name, parent)
    verdict = crud.check_deletion(session, code, name, parent)
    assert verdict["ok"], verdict

    out = delete_tool(code, name, parent=parent)
    assert out.startswith(f"OK: deleted {code} {name}"), out
    assert not crud.exists(session, code, name, parent)
    if code == "FUNC":
        assert crud.exists(session, "FUGR", FUGR)


def test_used_data_element_is_refused_until_table_is_gone(session, delete_tool):
    make_dtel("ZMCP_DEL_DTEL2")(session)
    src("TABL", "ZMCP_DEL_TABL2",
        TABLE_SRC.format(name="zmcp_del_tabl2", field="f : zmcp_del_dtel2;"))(session)

    out = delete_tool("DTEL", "ZMCP_DEL_DTEL2")
    assert out.startswith("Error: SAP refuses to delete DTEL ZMCP_DEL_DTEL2"), out
    assert crud.exists(session, "DTEL", "ZMCP_DEL_DTEL2")

    ok(delete_tool("TABL", "ZMCP_DEL_TABL2"))
    ok(delete_tool("DTEL", "ZMCP_DEL_DTEL2"))
    assert not crud.exists(session, "DTEL", "ZMCP_DEL_DTEL2")


def test_non_empty_package_is_refused(session, delete_tool):
    crud.create_package(session, LOCAL_PKG, "MCP delete probe", PKG)
    crud.create(session, "PROG", "ZMCP_DEL_PROG", LOCAL_PKG, "MCP delete probe")
    out = delete_tool("DEVC", LOCAL_PKG)
    assert out.startswith(f"Error: SAP refuses to delete DEVC {LOCAL_PKG}"), out
    ok(delete_tool("PROG", "ZMCP_DEL_PROG"))
    ok(delete_tool("DEVC", LOCAL_PKG))


@pytest.mark.parametrize("code,name", SHELLS)
def test_rollback_deletes_an_inactive_shell(session, code, name):
    crud.create(session, code, name, PKG, "MCP delete probe")
    crud.delete(session, code, name)
    assert not crud.exists(session, code, name)


def test_check_reports_why_a_standard_object_cannot_go(session):
    verdict = crud.check_deletion(session, "PROG", "RSPARAM")
    assert not verdict["ok"]
    assert any(kind == "E" for kind, _ in verdict["messages"]), verdict


def test_tran_uri_is_understood_by_the_check(session):
    verdict = crud.check_deletion(session, "TRAN", "SE38")
    assert not any("URI-Mapping" in t for _, t in verdict["messages"]), verdict


def test_tool_blocks_standard_objects_sap_would_allow(session, delete_tool):
    # SAP's own check calls standard transaction SE38 deletable.
    assert crud.check_deletion(session, "TRAN", "SE38")["ok"]
    assert "SAP standard namespace" in delete_tool("TRAN", "SE38")


def test_tool_needs_allow_delete(session, system):
    MATRIX[0][3](session)
    out = tool_for(system, allow_delete=False)("PROG", "ZMCP_DEL_PROG")
    assert "allow_delete" in out, out
    assert crud.exists(session, "PROG", "ZMCP_DEL_PROG")
    crud.delete(session, "PROG", "ZMCP_DEL_PROG")
