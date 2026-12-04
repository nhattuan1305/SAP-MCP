"""Tra user SAP theo id hoặc họ tên (system/users của ADT).

system/users chỉ lọc theo id, nên đọc cả danh sách rồi lọc ở đây, bỏ dấu
tiếng Việt để "nhat" khớp "Nhật". Lấy từ ADT-MCP, đã chạy trên hệ thật.
"""
import unicodedata

from ..transport.session import AdtSession
from . import uri as uri_mod
from .xmlutil import iter_named, localname

USERS = f"{uri_mod.ADT}/system/users"


def fold(text: str) -> str:
    """Chữ thường, không dấu: 'Nhật' -> 'nhat'."""
    text = unicodedata.normalize("NFKD", text.replace("đ", "d").replace("Đ", "D"))
    return "".join(c for c in text if not unicodedata.combining(c)).casefold()


def parse_users(data: bytes) -> dict[str, str]:
    """atom feed -> {user id: họ tên}."""
    out = {}
    for entry in iter_named(data, "entry"):
        uid = name = ""
        for child in entry:
            tag = localname(child.tag)
            if tag == "id":
                uid = (child.text or "").strip()
            elif tag == "title":
                name = (child.text or "").strip()
        if uid:
            out[uid.upper()] = name
    return out


def find_users(session: AdtSession, query: str = "") -> tuple[list, int]:
    """([(id, họ tên)] khớp query trong id hoặc tên, tổng số user trên hệ)."""
    # application/atom+xml bị 406; */* thì trả feed.
    resp = session.get(USERS, params={"querystring": "*", "maxcount": "5000"},
                       action="reading the user list")
    users = parse_users(resp.content)
    q = fold(query.strip())
    hits = [(u, n) for u, n in sorted(users.items())
            if q in fold(u) or q in fold(n)]
    return hits, len(users)
