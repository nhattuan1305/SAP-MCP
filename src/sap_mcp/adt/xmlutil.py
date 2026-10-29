# src/sap_mcp/adt/xmlutil.py
"""Helper parse XML ADT — mọi payload ADT đều dùng namespace, luôn strip trước."""
import xml.etree.ElementTree as ET


def localname(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def attrs(el) -> dict:
    """Attribute của một element, đã bỏ namespace khỏi tên."""
    return {localname(k): v for k, v in el.attrib.items()}


def parse(data: bytes):
    """Trả element gốc, hoặc None nếu payload rỗng/không phải XML."""
    if not data:
        return None
    try:
        return ET.fromstring(data)
    except ET.ParseError:
        return None


def iter_named(data: bytes, tag: str):
    """Duyệt mọi element có local name = tag."""
    root = parse(data)
    if root is None:
        return
    for el in root.iter():
        if localname(el.tag) == tag:
            yield el
