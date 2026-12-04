"""ABAP feed của ADT: SAP Gateway error log, system message, lỗi tạo URI,...

/sap/bc/adt/feeds là danh mục feed hệ đang có; mỗi feed là một atom feed.
Lấy từ ADT-MCP, đã chạy trên hệ thật.
"""
import urllib.parse

from ..transport.session import AdtSession
from . import uri as uri_mod
from .xmlutil import attrs, iter_named, localname

FEEDS = f"{uri_mod.ADT}/feeds"
ATOM = "application/atom+xml;type=feed"

# Tên ngắn -> một đoạn của tiêu đề feed (không phân biệt hoa thường). Đoạn,
# không phải nguyên tiêu đề: cùng một feed mang tên "ABAP ..." hay "RAP ..."
# tuỳ release.
ALIASES = {
    "gateway_log": "SAP Gateway Error Log",
    "system_messages": "ABAP System Messages",
    "dumps": "ABAP Runtime Errors",
    "event_log": "Enterprise Event Enablement Error Log",
    "uri_errors": "URI Creation Errors",
    "atc": "ATC Findings",
    "contract_violations": "Contract Check Violations",
}


def parse_catalog(data: bytes) -> list[dict]:
    """[{title, href, summary}]; href lấy từ link, rồi content/@src, rồi id."""
    out = []
    for entry in iter_named(data, "entry"):
        title = summary = href = src = ident = ""
        for ch in entry:
            tag, a = localname(ch.tag), attrs(ch)
            if tag == "title" and not title:
                title = (ch.text or "").strip()
            elif tag == "summary":
                summary = (ch.text or "").strip()
            elif tag == "link" and not href:
                href = a.get("href", "")
            elif tag == "content" and not src:
                src = a.get("src", "")
            elif tag == "id" and not ident:
                ident = (ch.text or "").strip()
        link = href or src or ident
        if title and link:
            out.append({"title": title, "href": link, "summary": summary})
    return out


def parse_entries(data: bytes) -> list[dict]:
    """[{title, author, date, summary}]; nội dung nằm trong atom:summary."""
    out = []
    for entry in iter_named(data, "entry"):
        d = {"title": "", "author": "", "date": "", "summary": ""}
        for ch in entry:
            tag = localname(ch.tag)
            if tag == "title" and not d["title"]:
                d["title"] = (ch.text or "").strip()
            elif tag in ("updated", "published") and not d["date"]:
                d["date"] = (ch.text or "").strip()
            elif tag == "author":
                for a in ch:
                    if localname(a.tag) == "name":
                        d["author"] = (a.text or "").strip()
            elif tag == "summary":
                d["summary"] = (ch.text or "").strip()
        if d["title"] or d["summary"]:
            out.append(d)
    return out


def catalog(session: AdtSession) -> list[dict]:
    resp = session.get(FEEDS, accept=ATOM, action="reading the feed catalog")
    return parse_catalog(resp.content)


def alias_of(title: str) -> str:
    """Tên ngắn của một feed, '' nếu không có."""
    return next((k for k, part in ALIASES.items()
                 if part.lower() in title.lower()), "")


def find(feeds: list[dict], feed: str) -> dict | None:
    """Theo tên ngắn, rồi theo một đoạn của tiêu đề (không phân biệt hoa thường)."""
    key = feed.strip().lower()
    return (next((f for f in feeds if key and alias_of(f["title"]) == key), None)
            or next((f for f in feeds if key and key in f["title"].lower()), None))


def entries(session: AdtSession, href: str) -> list[dict]:
    path = urllib.parse.urlsplit(href)
    if not path.path.startswith(uri_mod.ADT + "/"):
        raise ValueError(f"feed link {href!r} is not an ADT path")
    # httpx thay cả query của URL bằng params: query phải đi qua params.
    params = dict(urllib.parse.parse_qsl(path.query, keep_blank_values=True))
    resp = session.get(path.path, accept=ATOM, params=params,
                       action="reading a feed")
    return parse_entries(resp.content)
