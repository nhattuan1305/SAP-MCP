import pytest
from sap_mcp.adt import uri


def test_root_path_program():
    assert uri.root_path("PROG", "ztest") == "/sap/bc/adt/programs/programs/ZTEST"


def test_source_path_program():
    assert uri.source_path("PROG", "ztest") == \
        "/sap/bc/adt/programs/programs/ZTEST/source/main"


def test_source_path_class():
    assert uri.source_path("CLAS", "zcl_a") == \
        "/sap/bc/adt/oo/classes/ZCL_A/source/main"


def test_function_module_needs_parent():
    with pytest.raises(ValueError, match="function_group"):
        uri.source_path("FUNC", "Z_FM")


def test_function_module_with_parent():
    assert uri.source_path("FUNC", "z_fm", parent="zfg") == \
        "/sap/bc/adt/functions/groups/ZFG/fmodules/Z_FM/source/main"


def test_function_group_root():
    assert uri.root_path("FUGR", "zfg") == "/sap/bc/adt/functions/groups/ZFG"


def test_function_group_main_program_has_source():
    assert uri.source_path("FUGR", "zfg") == \
        "/sap/bc/adt/functions/groups/ZFG/source/main"


@pytest.mark.parametrize("code,name,parent,path", [
    # SAP refuses L.../SAPL... under programs/: route them to the group.
    ("INCL", "lzfg_demof01", None,
     "/sap/bc/adt/functions/groups/ZFG_DEMO/includes/LZFG_DEMOF01"),
    ("FUGR/I", "LZFGTOP", "ZFG",
     "/sap/bc/adt/functions/groups/ZFG/includes/LZFGTOP"),
    ("INCL", "SAPLZFG", None, "/sap/bc/adt/functions/groups/ZFG"),
    ("PROG", "SAPLZFG", None, "/sap/bc/adt/functions/groups/ZFG"),
    ("INCL", "ZDEMO_INCL", None, "/sap/bc/adt/programs/includes/ZDEMO_INCL"),
    ("PROG", "LZFGTOP", None, "/sap/bc/adt/programs/programs/LZFGTOP"),
])
def test_function_group_programs_use_group_paths(code, name, parent, path):
    assert uri.root_path(code, name, parent) == path


def test_class_include_path():
    assert uri.class_include_path("zcl_a", "testclasses") == \
        "/sap/bc/adt/oo/classes/ZCL_A/includes/testclasses"


def test_invalid_include_rejected():
    with pytest.raises(ValueError, match="include"):
        uri.class_include_path("zcl_a", "bogus")


def test_alias_resolution():
    assert uri.kind("class").code == "CLAS"
    assert uri.kind("STRUCT").code == "STRU"


def test_unknown_type_lists_valid_ones():
    with pytest.raises(ValueError, match="ZZZZ"):
        uri.kind("ZZZZ")


def test_kind_carries_adt_type_and_content_type():
    k = uri.kind("BDEF")
    assert k.adt_type == "BDEF/BDO"
    assert k.content_type == "application/vnd.sap.adt.blues.v1+xml"


def test_types_without_source_have_empty_source_path():
    assert uri.kind("DEVC").source_path == ""
    with pytest.raises(ValueError, match="has no directly readable source"):
        uri.source_path("DEVC", "$TMP")


@pytest.mark.parametrize("code", [
    "PROG", "CLAS", "INTF", "INCL", "FUGR", "FUNC", "DDLS", "DDLX",
    "BDEF", "SRVD", "SRVB", "DEVC", "TABL", "STRU", "VIEW", "MSAG",
    "TRAN", "DTEL", "DOMA", "DCLS", "TTYP", "ENQU",
])
def test_all_p1_types_present(code):
    assert uri.kind(code).code == code


@pytest.mark.parametrize("bad", [
    "foo?x=1", "foo#frag", "foo/bar", "foo bar", "foo\nbar", "..", "ZCL-A",
])
def test_rejects_url_unsafe_names(bad):
    with pytest.raises(ValueError):
        uri.root_path("PROG", bad)


def test_rejects_url_unsafe_parent():
    with pytest.raises(ValueError):
        uri.root_path("FUNC", "z_fm", parent="../evil")


@pytest.mark.parametrize("good", [
    "ZCL_A", "$TMP", "/VNX/CL_A", "Z_LONG_NAME_WITH_UNDERSCORES",
])
def test_accepts_valid_names(good):
    uri.root_path("PROG", good)


def test_function_module_path_uses_child_segment():
    assert uri.kind("FUNC").child_segment == "fmodules"
    assert uri.source_path("FUNC", "z_fm", parent="zfg") == \
        "/sap/bc/adt/functions/groups/ZFG/fmodules/Z_FM/source/main"


def test_cds_alias_removed():
    with pytest.raises(ValueError):
        uri.kind("CDS")


def test_creatable_flags():
    not_creatable = {"VIEW", "MSAG", "TRAN", "ENHO", "ENHO/XHB", "ENQU"}
    for code, k in uri.KINDS.items():
        expected = code not in not_creatable
        assert k.creatable is expected, (code, k.creatable)
    for code in ("TABL", "STRU", "DTEL", "DOMA"):
        assert uri.KINDS[code].creatable is True


def test_every_kind_builds_a_path():
    for code, k in uri.KINDS.items():
        if k.parent_param:
            path = uri.root_path(code, "ZFOO", parent="ZFG")
        else:
            path = uri.root_path(code, "ZFOO")
        assert path.startswith("/sap/bc/adt/")
        assert k.collection in path
        if k.source_path:
            if k.parent_param:
                src = uri.source_path(code, "ZFOO", parent="ZFG")
            else:
                src = uri.source_path(code, "ZFOO")
            assert src.endswith("/source/main")
