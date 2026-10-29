# src/sap_mcp/adt/execute.py
"""Chạy code ABAP qua ADT REST.

classrun là cơ chế F9 của Eclipse: class phải implement IF_OO_ADT_CLASSRUN.
Không có endpoint REST nào chạy report cổ điển có màn hình chọn — đó là lý do
vibing-steampunk phải cài plugin ABAP cho việc này.

CẢNH BÁO: classrun trả HTTP 200 kể cả khi thất bại, lỗi nằm trong body dạng
text thuần. Đây là ngoại lệ duy nhất của mô hình lỗi trong dự án.
"""
import re

from ..transport.errors import AdtError
from ..transport.session import AdtSession
from . import uri as uri_mod
from .xmlutil import attrs, iter_named

CLASSRUN = f"{uri_mod.ADT}/oo/classrun"
TESTRUNS = f"{uri_mod.ADT}/abapunit/testruns"

# Khi classrun hỏng, SAP thay TOÀN BỘ output console bằng một dòng thông báo.
# Nên chỉ xét dòng đầu, và chỉ khi nó mở đầu bằng dấu hiệu của SAP.
#
# Quét chuỗi con trên cả body là sai: 'Exception', 'Error:' xuất hiện đầy
# trong output ABAP hợp lệ (log, thông báo nghiệp vụ), và một lần chạy thành
# công bị báo là lỗi sẽ cắt đứt luôn đường debug của agent.
_FAILURE_PREFIXES = ("Error:", "ABEND")
_MISSING_OBJECT = re.compile(r"^Object \S+ of type \w+ does not exist\.")


def _looks_like_failure(text: str) -> bool:
    first = (text.splitlines() or [""])[0].strip()
    return first.startswith(_FAILURE_PREFIXES) or bool(_MISSING_OBJECT.match(first))


def run_class(session: AdtSession, name: str,
              timeout: float | None = None) -> str:
    """Chạy một class implement IF_OO_ADT_CLASSRUN, trả output console.

    Ném AdtError nếu SAP báo lỗi trong body — status 200 ở đây không đủ.

    timeout: trần riêng cho lời gọi này. Khi code dừng ở breakpoint, SAP giữ
    luôn request HTTP đang chạy nó, nên trần mặc định của hệ (30s) sẽ cắt
    ngang giữa phiên debug và kết quả lần chạy mất trắng. Lớp tool truyền vào
    `debug_timeout` khi đang debug.
    """
    # Gọi chỉ để validate tên: root_path ném ValueError nếu tên chứa khoảng
    # trắng, '..', '?' hay ký tự khác lọt được vào URL. Đường dẫn classrun
    # không suy ra từ nó nên giá trị trả về bị bỏ.
    uri_mod.root_path("CLAS", name)
    # Accept PHẢI là text/plain: classrun trả console output dạng text thuần và
    # SAP từ chối bằng 406 với mặc định application/xml của session.post. Đo
    # trên NW 758: application/xml -> 406, text/plain -> 200.
    resp = session.post(f"{CLASSRUN}/{name.strip().lower()}",
                        accept="text/plain", timeout=timeout,
                        action=f"running class {name.upper()}")
    text = resp.text.strip()
    if _looks_like_failure(text):
        raise AdtError(resp.status_code, "", text[:400],
                       session.system.name, f"running class {name.upper()}")
    return text


def run_unit_tests(session: AdtSession, object_type: str, name: str,
                   timeout: float | None = None) -> list[dict]:
    """Chạy ABAP Unit cho một object, trả từng test method kèm kết quả.

    timeout: xem run_class — test cũng dừng được ở breakpoint.
    """
    target = uri_mod.root_path(object_type, name)
    body = ('<?xml version="1.0" encoding="UTF-8"?>'
            '<aunit:runConfiguration xmlns:aunit="http://www.sap.com/adt/aunit">'
            '<external><coverage active="false"/></external>'
            # Mandatory on 758: without explicit risk levels and durations
            # SAP selects no test and answers an empty result, which reads as
            # "no test methods" (measured on DEV with a class holding two).
            '<options><uriType value="semantic"/>'
            '<testDeterminationStrategy sameProgram="true" '
            'assignedTests="false" appendAssignedTestsPreview="true"/>'
            '<testRiskLevels harmless="true" dangerous="true" critical="true"/>'
            '<testDurations short="true" medium="true" long="true"/>'
            '</options>'
            '<adtcore:objectSets xmlns:adtcore="http://www.sap.com/adt/core">'
            '<objectSet kind="inclusive"><adtcore:objectReferences>'
            f'<adtcore:objectReference adtcore:uri="{target}"/>'
            '</adtcore:objectReferences></objectSet>'
            '</adtcore:objectSets></aunit:runConfiguration>')
    resp = session.post(TESTRUNS, body=body, content_type="application/xml",
                        timeout=timeout,
                        action=f"running unit tests for {name.upper()}")
    out = []
    for el in iter_named(resp.content, "testMethod"):
        a = attrs(el)
        texts, failed = [], False
        for alert in el.iter():
            if not alert.tag.endswith("}alert") and alert.tag != "alert":
                continue
            # Only critical/fatal fail a test; SAP also reports tolerable
            # alerts (e.g. a missing RISK LEVEL) on tests that passed.
            failed |= attrs(alert).get("severity", "").lower() in (
                "critical", "fatal")
            for t in alert.iter():
                tag = t.tag.rsplit("}", 1)[-1]
                if tag == "title" and t.text:
                    texts.append(t.text)
                elif tag == "detail" and attrs(t).get("text"):
                    texts.append(attrs(t)["text"])
                elif tag == "stackEntry" and attrs(t).get("description"):
                    texts.append(attrs(t)["description"])
        out.append({"name": a.get("name", ""),
                    "ok": not failed,
                    "message": "; ".join(texts)})
    return out
