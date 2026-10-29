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
    with pytest.raises(ValueError, match="không thấy"):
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
