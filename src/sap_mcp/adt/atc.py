# src/sap_mcp/adt/atc.py
"""ABAP Test Cockpit: kiểm chất lượng như Eclipse "Run As > ABAP Test Cockpit".

Ba bước, đo trên NW 758 (DEV): đọc check variant của hệ từ customizing →
tạo worklist → chạy run trên danh sách object → đọc finding của worklist.
2 object mất ~40 giây: run là lời gọi dài, cần timeout riêng.
"""
import re
from xml.sax.saxutils import quoteattr

from ..transport.session import AdtSession
from . import uri as uri_mod
from .xmlutil import attrs, iter_named, localname

BASE = f"{uri_mod.ADT}/atc"
RUN_TIMEOUT = 600.0


def system_variant(session: AdtSession) -> str:
    resp = session.get(f"{BASE}/customizing", accept="*/*",
                       action="reading ATC customizing")
    m = re.search(r'name="systemCheckVariant" value="([^"]+)"', resp.text)
    return m.group(1) if m else "DEFAULT"


def _where(location: str, fallback: str) -> str:
    """'ZCL_A[testclasses]:13' từ uri vị trí của finding."""
    path, _, frag = location.partition("#")
    parts = path.rstrip("/").split("/")
    name = fallback
    part = ""
    if "includes" in parts:
        name, part = parts[parts.index("includes") - 1].upper(), parts[-1]
    m = re.search(r"start=(\d+)", frag)
    method = re.search(r"name=([^;]+)", frag)
    if method:
        part = f"method {method.group(1).replace('%7e', '~').replace('%7E', '~')}"
    return f"{name}{f'[{part}]' if part else ''}:{m.group(1) if m else '?'}"


def run(session: AdtSession, object_uris: list[str], variant: str = "",
        max_findings: int = 100) -> dict:
    """{variant, findings: [{priority, object, where, check, message}], infos}."""
    if not object_uris:
        raise ValueError("at least one object or package is required")
    chosen = (variant or "").strip().upper() or system_variant(session)
    worklist = session.post(f"{BASE}/worklists",
                            params={"checkVariant": chosen}, accept="text/plain",
                            action=f"creating ATC worklist ({chosen})").text.strip()
    refs = "".join(f"<adtcore:objectReference adtcore:uri={quoteattr(u)}/>"
                   for u in object_uris)
    body = ('<?xml version="1.0" encoding="UTF-8"?>'
            f'<atc:run maximumVerdicts="{int(max_findings)}" '
            'xmlns:atc="http://www.sap.com/adt/atc">'
            '<objectSets xmlns:adtcore="http://www.sap.com/adt/core">'
            '<objectSet kind="inclusive"><adtcore:objectReferences>'
            f'{refs}</adtcore:objectReferences></objectSet></objectSets>'
            '</atc:run>')
    ran = session.post(f"{BASE}/runs", params={"worklistId": worklist},
                       body=body, content_type="application/xml",
                       accept="application/xml", timeout=RUN_TIMEOUT,
                       action="running ATC")
    infos = [i for i in re.findall(r"<atcinfo:description>([^<]+)<", ran.text)
             if not re.fullmatch(r"[\d,]+", i)]
    result = session.get(f"{BASE}/worklists/{worklist}",
                         params={"includeExemptedFindings": "false"},
                         accept="application/atc.worklist.v1+xml",
                         action="reading ATC results")
    findings = []
    for obj in iter_named(result.content, "object"):
        oa = attrs(obj)
        for f in obj.iter():
            if localname(f.tag) != "finding":
                continue
            fa = attrs(f)
            findings.append({"priority": fa.get("priority", ""),
                             "object": oa.get("name", ""),
                             "where": _where(fa.get("location", ""),
                                             oa.get("name", "")),
                             "check": fa.get("checkTitle", ""),
                             "message": fa.get("messageTitle", "")})
    findings.sort(key=lambda f: (f["priority"], f["object"], f["where"]))
    return {"variant": chosen, "findings": findings, "infos": infos}
