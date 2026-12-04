# src/sap_mcp/adt/execute.py
"""Chạy code ABAP qua ADT REST.

classrun là cơ chế F9 của Eclipse: class phải implement IF_OO_ADT_CLASSRUN.
Không có endpoint REST nào chạy report cổ điển có màn hình chọn — đó là lý do
vibing-steampunk phải cài plugin ABAP cho việc này.

CẢNH BÁO: classrun trả HTTP 200 kể cả khi thất bại, lỗi nằm trong body dạng
text thuần. Đây là ngoại lệ duy nhất của mô hình lỗi trong dự án.
"""
import re
import urllib.parse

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


# --- RunHttp: một request HTTP bất kỳ tới hệ (OData, RAP action, ICF) ---

HTTP_METHODS = ("GET", "HEAD", "POST", "PUT", "PATCH", "DELETE")
# Các header này mang hoặc điều khiển session ABAP của kênh: để người gọi đặt
# thì cướp được hoặc giết session đó.
_RESERVED_HEADERS = ("cookie", "authorization", "x-csrf-token",
                     "x-sap-adt-sessiontype")
# Một collection OData hay trang lỗi HTML dài cả MB, rơi hết vào context agent.
HTTP_BODY_LIMIT = 20000
_TEXT_TYPES = ("text", "json", "xml", "javascript")
# Token CSRF hỏi ở gốc service, không ở path của request: GET lên URL của một
# action là lỗi, và trang lỗi không chắc có token.
_SERVICE_ROOT = re.compile(
    r"^(/sap/opu/odata4/.+?/\d{4}/|/sap/opu/odata/[^/]+/[^/?]+/)",
    re.IGNORECASE)


def _token_path(path: str) -> str:
    m = _SERVICE_ROOT.match(path)
    return m.group(1) if m else path


def run_http(session: AdtSession, method: str, path: str, body: str = "",
             content_type: str = "", accept: str = "*/*",
             headers: dict | None = None, timeout: float | None = None,
             max_chars: int = HTTP_BODY_LIMIT) -> str:
    """Gửi một request tới hệ, trả 'HTTP <status> <type>' và body (cắt ở
    max_chars). Status lỗi được trả về chứ không ném: lỗi OData hay trang lỗi
    ABAP chính là thứ người gọi cần đọc."""
    verb = (method or "").strip().upper()
    if verb not in HTTP_METHODS:
        raise ValueError(f"invalid method {method!r} (valid: {', '.join(HTTP_METHODS)})")
    target = (path or "").strip()
    # URL đầy đủ hay //host sẽ mang cookie của session này sang host khác.
    if not target.startswith("/") or target.startswith("//"):
        raise ValueError(f"path must be a path on the system starting with '/', got {path!r}")
    if session.system.rfc_sysnr:
        raise ValueError("RunHttp needs an HTTP connection: over RFC only ADT "
                         "paths (/sap/bc/adt/...) are reachable")
    extra = dict(headers or {})
    reserved = [k for k in extra if k.strip().lower() in _RESERVED_HEADERS]
    if reserved:
        raise ValueError(f"header {reserved[0]!r} is managed by the server")
    # httpx thay cả query của URL bằng params, nên query phải đi qua params.
    route, _, query = target.partition("?")
    params = dict(urllib.parse.parse_qsl(query, keep_blank_values=True))
    action = f"{verb} {route[:60]}"
    if verb not in ("GET", "HEAD"):
        root = _token_path(route)
        probe = session.request("GET", root,
                                params=params if root == route else None,
                                headers={"X-CSRF-Token": "fetch"},
                                check=False, action=action)
        token = probe.headers.get("x-csrf-token", "")
        if token:
            extra["X-CSRF-Token"] = token
    resp = session.request(verb, route, accept=accept or "*/*",
                           body=body or None, content_type=content_type or None,
                           params=params, headers=extra, check=False,
                           timeout=timeout, action=action)
    if 300 <= resp.status_code < 400 or b"SAMLRequest" in resp.content:
        raise AdtError(resp.status_code, "", "redirected to a login page: the "
                       "service needs another logon (SSO) or the session expired",
                       session.system.name, action)
    ctype = resp.headers.get("content-type", "").split(";")[0].strip()
    head = f"HTTP {resp.status_code} {ctype}".rstrip()
    if not resp.content:
        return f"{head}\n(empty body)"
    if ctype and not any(t in ctype for t in _TEXT_TYPES):
        return f"{head}\n({len(resp.content)} bytes of binary content)"
    text = resp.text
    limit = max_chars if max_chars and max_chars > 0 else HTTP_BODY_LIMIT
    if len(text) > limit:
        text = f"{text[:limit]}\n… cut at {limit} of {len(text)} chars (raise max_chars for more)"
    return f"{head}\n{text}"
