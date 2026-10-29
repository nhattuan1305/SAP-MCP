# tests/integration/test_live_sform.py
"""GetSmartForm / WriteSmartForm trên hệ thật, với form mẫu chuẩn của SAP.

Bản copy ZZ_MCP_SF_IT nằm trong $TMP và được để lại sau test (chưa có lệnh xoá
Smart Form); lần chạy sau ghi đè nó.
"""
import pytest

from sap_mcp.adt import sform

pytestmark = pytest.mark.integration

DEMO, COPY = "SF_EXAMPLE_01", "ZZ_MCP_SF_IT"


def test_read_and_draw_the_demo_form(session, debug_system):
    form = sform.parse(sform.read_xml(session, DEMO))
    drawn = sform.render(form)
    assert "┌ MAIN" in drawn and "LOOP_CONNECT" in drawn
    assert "CODE:" in drawn and "collect l_sums into t_sums." in drawn


def test_copy_edit_and_generate(session, debug_system):
    data = sform.rename(sform.read_xml(session, DEMO), DEMO, COPY)
    data, notes = sform.apply_edits(data, [{"old": "Dear Sir or Madam,",
                                            "new": "Dear customer,"}])
    assert notes
    done = sform.write_xml(session, COPY, data, "$TMP",
                           replace=sform.package(session, COPY) is not None)
    assert done["fm"].startswith("/1BCDWB/SF"), done
    again = sform.render(sform.parse(sform.read_xml(session, COPY)))
    assert "Dear customer," in again and "Dear Sir or Madam," not in again


def test_replace_keeps_master_language(session, debug_system):
    from sap_mcp.adt import query
    sform.write_xml(session, COPY, sform.read_xml(session, COPY), "$TMP",
                    replace=True)
    rows = query.run_query(session, "SELECT masterlang FROM stxfadm "
                                     f"WHERE formname = '{COPY}'", 1)["rows"]
    assert rows and rows[0][0], rows    # MODIFY enqueue used to blank it
