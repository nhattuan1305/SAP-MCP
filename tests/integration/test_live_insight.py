# tests/integration/test_live_insight.py
"""Đọc dữ liệu và điều hướng mã nguồn trên hệ SAP thật.

Ba thứ mock không kiểm nổi: SAP có thật sự chặn lệnh ghi ở Data Preview không,
content type nào usageReferences chấp nhận, và elementinfo có giải được một ký
hiệu thật hay chỉ trả lại chỗ ta vừa hỏi.

Chạy:
  SAP_MCP_SYSTEMS=./systems.json SAP_MCP_TEST_SYSTEM=DEV \
      python -m pytest tests/integration/test_live_insight.py -m integration -v
"""
import pytest

from sap_mcp.adt import navigate, query, runner
from sap_mcp.transport.errors import AdtError

pytestmark = pytest.mark.integration


def test_select_returns_real_rows(session):
    out = query.run_query(session, "SELECT bukrs, butxt FROM t001", max_rows=3)
    assert out["columns"] == ["BUKRS", "BUTXT"]
    assert len(out["rows"]) == 3
    assert all(len(r) == 2 for r in out["rows"])
    assert out["total"] > 3 and out["truncated"] is True


def test_sap_itself_refuses_writes(session):
    """Nền tảng của quyết định để RunQuery làm tool lõi, không cần allow_write:
    hàng rào nằm ở SAP chứ không ở regex của ta. Nếu ngày nào đó SAP mở lệnh
    ghi ở đây, test này đỏ và ta phải đổi mô hình an toàn."""
    for bad in ("DELETE FROM t001 WHERE bukrs = 'ZZZZ'",
                "UPDATE t001 SET butxt = 'x'"):
        with pytest.raises(AdtError) as e:
            session.request("POST", query.FREESTYLE, params={"rowNumber": "1"},
                            body=bad, content_type="text/plain")
        assert "SELECT" in str(e.value), str(e.value)


def test_table_contents_filters(session):
    everything = query.table_contents(session, "T001", max_rows=100)
    filtered = query.table_contents(session, "T001", max_rows=100,
                                    where="land1 = 'DE'")
    assert filtered["total"] < everything["total"], "WHERE không lọc gì cả"
    assert filtered["total"] > 0


def test_column_pick_narrows_the_result(session):
    out = query.table_contents(session, "T001", max_rows=2, columns="bukrs")
    assert out["columns"] == ["BUKRS"]


def test_find_definition_resolves_a_real_symbol(session):
    """Ký hiệu ở giữa câu lệnh phải giải ra ĐÚNG class của nó. Endpoint
    navigation/target hiển nhiên hơn thì trả lại chính uri đầu vào — thành
    công giả — nên đây là đường duy nhất dùng được."""
    out = navigate.find_definition(session, "CLAS", runner.CLASS_NAME,
                                   symbol="cl_salv_bs_runtime_info")
    assert out["found"], out
    assert out["name"] == "CL_SALV_BS_RUNTIME_INFO"
    assert out["type"].startswith("CLAS")
    assert any(m["name"] == "GET_DATA_REF" for m in out["members"]), \
        "thiếu danh sách thành phần"


def test_find_definition_reports_a_missing_symbol(session):
    with pytest.raises(ValueError, match="not found in source"):
        navigate.find_definition(session, "CLAS", runner.CLASS_NAME,
                                 symbol="khong_bao_gio_co_ky_hieu_nay")


def test_find_references_of_a_widely_used_class(session):
    out = navigate.find_references(session, "CLAS", "CL_SALV_BS_RUNTIME_INFO")
    assert out["total"] > 0
    assert out["usages"], "không tách được chỗ dùng thật khỏi nút gom nhóm"
    assert len(out["usages"]) < out["nodes"], (
        "SAP luôn trả kèm nút cha; không có nút nào nghĩa là đang đếm sai")
    assert all(u["name"] for u in out["usages"])
    assert all(u["container"] for u in out["usages"]), (
        "mỗi chỗ dùng phải ghép được với object chứa nó")


def test_find_references_of_our_own_class(session):
    """Class trung gian không ai gọi — phải ra RỖNG.

    SAP vẫn trả về mấy nút gradeComponent (public section, từng method của
    chính nó). Đếm chúng là biến một class không ai gọi thành 7 chỗ dùng.
    """
    out = navigate.find_references(session, "CLAS", runner.CLASS_NAME)
    assert out["usages"] == []
    assert out["own_components"] > 0, (
        "hệ này phải trả về thành phần của chính class — nếu không, test đang "
        "kiểm một ca không tồn tại")


def test_table_structure_reads_real_ddic(session):
    """Tên cột DD03L/DD0xT và cú pháp IN ( … ) chỉ kiểm được trên hệ thật."""
    from sap_mcp.adt import ddic

    t = ddic.table_structure(session, "T001")
    names = [r[0] for r in t["rows"]]
    assert names[:2] == ["MANDT", "BUKRS"], names[:5]
    assert t["client_dependent"] is True
    assert t["description"], "không đọc được mô tả bảng (DD02T)"
    bukrs = next(r for r in t["rows"] if r[0] == "BUKRS")
    assert bukrs[1] == "X" and bukrs[2] == "CHAR" and bukrs[3] == "4"
    assert bukrs[7], "không đọc được mô tả cột (DD04T)"
    assert ddic.table_structure(session, "TRDIR")["client_dependent"] is False


def test_exit_registrations_reads_every_table(session):
    """Mỗi bảng trong exits.SOURCES phải tồn tại và có đúng tên cột — lỗi
    ở đây nghĩa là sửa SOURCES, không phải bỏ qua."""
    from sap_mcp.adt import exits

    hits = exits.registrations(session, "ZZ_MCP_KHONG_CO_*")
    failed = {h["table"]: h["error"] for h in hits if "error" in h}
    assert not failed, failed


def test_function_group_lookup(session):
    from sap_mcp.adt import source

    assert source.function_group_of(session, "RFC_READ_TABLE") == "SDTX"


def test_count_reports_one_row(session):
    from sap_mcp.adt import query
    r = query.run_query(session, "SELECT COUNT( * ) AS cnt FROM t000")
    assert (len(r["rows"]), r["total"], r["truncated"]) == (1, 1, False)


def test_jpy_amounts_are_shown_without_decimals(session):
    """Stored value 1230.00 for JPY is 123,000 JPY (TCURX: 0 decimals)."""
    from sap_mcp.adt import query
    r = query.run_query(session, "SELECT rwcur, wsl FROM acdoca "
                                 "WHERE rwcur = 'JPY' AND wsl <> 0", 3)
    if not r["rows"]:
        pytest.skip("không có dòng JPY trong ACDOCA")
    stored = [row[1] for row in r["rows"]]
    shown = query.display_amounts(session, r)
    for raw, row in zip(stored, shown["rows"]):
        assert "." not in row[1]
        # SAP writes the sign behind the number (100.00-), the display in
        # front (-10000): compare magnitudes.
        assert abs(abs(float(row[1].strip("-"))) - float(raw.strip("-")) * 100) < 1
    assert any("RWCUR" in n for n in shown["notes"])


def test_object_info_of_a_function_module(session):
    from sap_mcp.adt import objectinfo
    assert objectinfo.versions(session, "FUNC", "RFC_READ_TABLE", "SDTX")
    assert isinstance(objectinfo.transports(session, "FUNC", "RFC_READ_TABLE",
                                            "SDTX"), list)


def test_type_hierarchy_both_ways(session):
    from sap_mcp.adt import objectinfo
    sub = objectinfo.type_hierarchy(session, "CL_ABAP_COMPLEXDESCR")
    assert "CL_ABAP_TABLEDESCR" in {e["name"] for e in sub["entries"]}
    sup = objectinfo.type_hierarchy(session, "CL_ABAP_STRUCTDESCR",
                                    direction="super")
    assert "CL_ABAP_TYPEDESCR" in {e["name"] for e in sup["entries"]}


def test_where_used_snippets_carry_the_code_line(session):
    r = navigate.find_references(session, "FUNC", "RFC_READ_TABLE")
    idents = [u["ident"] for u in r["usages"][:3]]
    assert all(idents), "SAP trả usage mà không có objectIdentifier"
    code = navigate.usage_snippets(session, idents)
    assert any("RFC_READ_TABLE" in line.upper()
               for rows in code.values() for _, line in rows)


def test_atc_reports_findings_with_locations(session):
    from sap_mcp.adt import atc
    r = atc.run(session, ["/sap/bc/adt/functions/groups/sdtx"], max_findings=20)
    assert r["variant"]
    for f in r["findings"]:
        assert f["priority"] and ":" in f["where"]


def test_table_structure_of_a_cds_view(session):
    """DD03L has no rows for CDS entities; RunQuery reads I_PRODUCT fine, so
    GetTableStructure must too."""
    from sap_mcp.adt import ddic
    t = ddic.table_structure(session, "I_PRODUCT")
    assert t.get("cds") and t["description"]
    product = next(r for r in t["rows"] if r[0] == "PRODUCT")
    assert product[1] == "X" and product[5] and product[7]


def test_object_info_of_data_elements(session):
    """DTEL has no source: versions used to fail on source/main. Released
    requests come from E071 because the ADT endpoint lists only open ones."""
    from sap_mcp.adt import objectinfo
    assert objectinfo.versions(session, "DTEL", "MATNR")
    assert objectinfo.versions(session, "DOMA", "MATNR")
    rows = query.run_query(
        session, "SELECT e071~trkorr, e071~obj_name FROM e071 INNER JOIN e070 "
                 "ON e070~trkorr = e071~trkorr WHERE e071~pgmid = 'R3TR' AND "
                 "e071~object = 'DTEL' AND e071~obj_name LIKE 'Z%' AND "
                 "e070~trstatus = 'R' AND e070~strkorr = ' '", 1)["rows"]
    if not rows:
        pytest.skip("no Z data element in a released request")
    number, name = rows[0]
    assert number in {t["number"] for t in objectinfo.transports(session, "DTEL", name)}


def test_interface_info_and_structure(session):
    from sap_mcp.adt import objectinfo
    info = objectinfo.interface_info(session, "IF_OO_ADT_CLASSRUN")
    assert info["package"] and info["description"]
    assert "MAIN" in {m["name"] for m in info["members"]}


def test_missing_package_and_function_group_are_reported(session):
    from sap_mcp.adt import search
    with pytest.raises(ValueError, match="not found"):
        search.list_package(session, "ZZ_NOPE_X")
    with pytest.raises(ValueError, match="not found"):
        search.function_group(session, "ZZ_NOPE_X")
    assert search.list_package(session, "$TMP", max_objects=1)
    r = search.grep_package(session, "ZZ_NOPE_X", "x")
    assert r["failed"] and "not found" in r["failed"][0]["error"]


def test_type_hierarchy_output_is_capped(session):
    from sap_mcp.adt import objectinfo
    from sap_mcp.tools import format as fmt
    h = objectinfo.type_hierarchy(session, "IF_OO_ADT_CLASSRUN", "INTF")
    if len(h["entries"]) <= 50:
        pytest.skip("too few implementations to test the cap")
    out = fmt.type_hierarchy(h, 50)
    assert len(out.splitlines()) == 52 and f"of {len(h['entries'])}" in out


def test_class_tools_accept_an_interface(session):
    """The class outline URI answers 400 (not 404) for an interface name."""
    from sap_mcp.adt import objectinfo, source
    from sap_mcp.tools.read import _class_or_interface
    out = _class_or_interface(session, "IF_OO_ADT_CLASSRUN",
                              source.object_structure,
                              objectinfo.interface_structure)
    assert "MAIN" in {m["name"] for m in out}
    with pytest.raises(AdtError, match="CLASS ZZ_NOPE_X"):
        _class_or_interface(session, "ZZ_NOPE_X", source.class_info,
                            objectinfo.interface_info)
