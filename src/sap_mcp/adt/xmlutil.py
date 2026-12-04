# src/sap_mcp/adt/xmlutil.py
"""Helper parse XML ADT — mọi payload ADT đều dùng namespace, luôn strip trước."""
import re
import xml.etree.ElementTree as ET

# Character references XML 1.0 forbids (control characters other than tab,
# LF, CR). SAP serializes an initial CHAR field as NULs, e.g.
# <modificationUser>&#0;&#0;...</modificationUser> in the ST05 state of an
# instance nobody touched (measured on 758); one of them makes the whole
# document unparseable.
_BAD_CHAR_REF = re.compile(rb"&#(?:0*(?:[0-8]|1[124-9]|2[0-9]|3[01])|"
                           rb"x0*(?:[0-8]|[bBcC]|[eEfF]|1[0-9a-fA-F]));")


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
        cleaned = _BAD_CHAR_REF.sub(b"", data)
        if cleaned == data:
            return None
        try:
            return ET.fromstring(cleaned)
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
