# src/sap_mcp/transport/errors.py
"""Chuyển lỗi ADT thành thông điệp tiếng Việt mà agent hiểu được."""
import re
import xml.etree.ElementTree as ET

LOCK_EXCEPTIONS = ("ExceptionResourceAlreadyLocked", "ExceptionResourceNoAccess")

# Che các header/nhãn hay chứa thông tin nhạy cảm trước khi vớt text thô vào
# thông điệp lỗi. Khớp tới hết dòng (hoặc hết chuỗi) để không để lọt phần giá
# trị nhiều-token như "Basic <base64>".
_SECRET = re.compile(
    r"(?im)(authorization|cookie|x-csrf-token|sap-contextid|password)\s*[:=]\s*.*$")


class AdtError(Exception):
    """Lỗi từ hệ SAP. Tool bắt lại và trả về chuỗi 'Error: …'."""

    def __init__(self, status: int, code: str, message: str,
                 system: str = "", action: str = ""):
        self.status = status
        self.code = code
        self.message = message
        self.system = system
        self.action = action
        super().__init__(describe_parts(status, code, message, system, action))


def _localname(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _parse_xml(data: bytes) -> tuple[str, str, bool]:
    """(type_id, message, parsed_ok). parsed_ok=False nghĩa là `data` không
    phải XML hợp lệ (thân lỗi text thuần từ web dispatcher/ICM/proxy)."""
    if not data:
        return "", "", True
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        return "", "", False
    type_id, message = "", ""
    # Ưu tiên con TRỰC TIẾP của root — một <type>/<message> lồng sâu bên trong
    # (vd. một nested exception trong <properties>) không được đè lên giá trị
    # thật ở cấp ngoài.
    for el in root:
        ln = _localname(el.tag)
        if ln == "type" and not type_id:
            type_id = (el.attrib.get("id") or "").strip()
        elif ln == "message" and not message:
            message = (el.text or "").strip()
    if not type_id or not message:
        for el in root.iter():
            ln = _localname(el.tag)
            if ln == "type" and not type_id:
                type_id = (el.attrib.get("id") or "").strip()
            elif ln == "message" and not message:
                message = (el.text or "").strip()
    return type_id, message, True


def parse_exception(data: bytes) -> tuple[str, str]:
    """Trả (exception_type_id, message) từ payload <exc:exception>."""
    type_id, message, _ = _parse_xml(data)
    return type_id, message


# Trang lỗi của SAP (ICM, web dispatcher, short dump) mở đầu bằng hàng trăm
# ký tự CSS rồi mới tới lý do thật. Cắt thô ở 200 ký tự chỉ ra được boilerplate
# — một thông điệp dài mà rỗng nghĩa còn tệ hơn không có thông điệp nào.
_SCRIPT_STYLE = re.compile(r"(?is)<(script|style)\b.*?</\1\s*>")
_TAGS = re.compile(r"(?s)<[^>]+>")


def _salvage_text(data: bytes) -> str:
    """Vớt phần text thuần từ thân lỗi, che thông tin nhạy cảm rồi rút gọn."""
    text = data.decode("utf-8", "replace")
    if "<" in text and ">" in text:
        text = _SCRIPT_STYLE.sub(" ", text)   # bỏ hẳn nội dung script/style
        text = _TAGS.sub(" ", text)           # rồi mới bỏ thẻ
    text = _SECRET.sub(r"\1: [đã ẩn]", text)
    text = " ".join(text.split())
    text = text.strip()
    if len(text) > 200:
        text = text[:200].rstrip() + "…"
    return text


def _extract(data: bytes) -> tuple[str, str]:
    """(exception_type_id, message) từ thân lỗi ADT.

    Ưu tiên payload <exc:exception>. Nếu thân không parse được thành XML thì
    vớt lấy phần text thuần làm message — nhiều lỗi on-prem (web dispatcher,
    ICM, proxy) trả text chứ không trả XML, và đó thường là lỗi đáng đọc nhất.
    """
    type_id, message, parsed_ok = _parse_xml(data)
    if message:
        return type_id, message
    # Vớt text kể cả khi thân PARSE ĐƯỢC: trang lỗi HTML của SAP là XML hợp lệ
    # nên parsed_ok=True, mà nó không có <exc:exception> nào — bỏ qua ở đây là
    # trả về thông điệp rỗng trong khi lý do thật đang nằm ngay trong body.
    del parsed_ok
    if data:
        return type_id, _salvage_text(data)
    return type_id, message


def describe_parts(status: int, code: str, message: str,
                   system: str, action: str) -> str:
    at = f" trên hệ {system!r}" if system else ""
    what = f" khi {action}" if action else ""
    detail = f" — SAP: {message}" if message else ""

    if code in LOCK_EXCEPTIONS:
        return (f"Error: object đang bị khoá trong một phiên khác{at} "
                f"(thường là đang mở trong Eclipse ADT, hoặc còn lock cũ chưa "
                f"nhả). Đóng object đó rồi thử lại.{detail}")
    if status == 401:
        return (f"Error: xác thực thất bại (HTTP 401){at} — kiểm tra "
                f"username/password/sap-client{what}")
    if status == 403:
        return f"Error: thiếu quyền (authorization, HTTP 403){at}{what}{detail}"
    if status == 404:
        return f"Error: không tìm thấy đối tượng (HTTP 404){at}{what}{detail}"
    if status in (409, 423):
        return f"Error: xung đột / object bị khoá (HTTP {status}){at}{what}{detail}"
    return f"Error: SAP trả HTTP {status}{at}{what}{detail}"


def describe(status: int, body: bytes, system: str = "",
             action: str = "") -> str:
    code, message = _extract(body)
    return describe_parts(status, code, message, system, action)


def raise_for(status: int, body: bytes, system: str = "",
              action: str = "") -> None:
    """Ném AdtError nếu status không thành công."""
    if 200 <= status < 300:
        return
    code, message = _extract(body)
    raise AdtError(status, code, message, system, action)
