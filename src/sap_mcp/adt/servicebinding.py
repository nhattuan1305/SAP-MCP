"""Publish or unpublish the local service endpoint of a service binding.

Same call as the Publish button of the ADT service binding editor. Measured
on 758: publishjobs answers 406 unless Accept is application/vnd.sap.as+xml,
and returns HTTP 200 with SEVERITY/SHORT_TEXT even when publishing fails.
"""
from xml.sax.saxutils import quoteattr

from ..config.safety import check_write
from ..transport.errors import AdtError
from ..transport.session import AdtSession
from . import uri
from .xmlutil import attrs, iter_named

SERVICE_TYPES = {
    "V2": "application/vnd.sap.adt.businessservices.odatav2.v2+xml",
    "V4": "application/vnd.sap.adt.businessservices.odatav4.v1+xml",
}


def read_binding(session: AdtSession, name: str) -> dict:
    """Package, OData version, service name/version and service definition."""
    k = uri.kind("SRVB")
    data = session.get(uri.root_path("SRVB", name), accept=k.content_type,
                       action=f"reading SRVB {name.upper()}").content
    info = {"name": name.strip().upper(), "package": "", "odata": "",
            "service": "", "version": "", "definition": ""}
    for el in iter_named(data, "packageRef"):
        info["package"] = attrs(el).get("name", "")
    for el in iter_named(data, "binding"):
        info["odata"] = attrs(el).get("version", "").upper()
    for el in iter_named(data, "services"):
        info["service"] = attrs(el).get("name", "")
        break
    for el in iter_named(data, "content"):
        if attrs(el).get("version"):
            info["version"] = attrs(el)["version"]
            break
    for el in iter_named(data, "serviceDefinition"):
        info["definition"] = attrs(el).get("name", "")
    return info


def service_url(session: AdtSession, info: dict) -> tuple[bool, str]:
    """(published, service URL) as the binding editor shows them."""
    odata = info["odata"]
    resp = session.get(
        f"{uri.ADT}/businessservices/odata{odata.lower()}/{info['name']}",
        accept=SERVICE_TYPES[odata], check=False,
        params={"servicename": info["service"],
                "serviceversion": info["version"],
                "srvdname": info["definition"]})
    if resp.status_code != 200:
        return False, ""
    published, url = False, ""
    for el in iter_named(resp.content, "services"):
        a = attrs(el)
        url = a.get("serviceUrl", "")
        published = a.get("published") == "true"
    # V4 keeps the published flag on the service group, not the service.
    for el in iter_named(resp.content, "serviceGroup"):
        published = attrs(el).get("published") == "true"
    return published, url


def publish(session: AdtSession, name: str, unpublish: bool = False) -> str:
    label = f"SRVB {name.strip().upper()}"
    try:
        info = read_binding(session, name)
    except (AdtError, ValueError) as e:
        return str(e) if isinstance(e, AdtError) else f"Error: {e}"
    if info["odata"] not in SERVICE_TYPES:
        return (f"Error: {label} has binding version {info['odata'] or '?'}; "
                f"only OData V2 and V4 bindings can be published here")
    gate = check_write(session.system, info["package"], info["name"],
                       enforce_transport=False)
    if gate:
        return gate
    job = "unpublishjobs" if unpublish else "publishjobs"
    body = ('<?xml version="1.0" encoding="UTF-8"?>'
            '<adtcore:objectReferences '
            'xmlns:adtcore="http://www.sap.com/adt/core">'
            '<adtcore:objectReference adtcore:type="SRVB/SVB" '
            f'adtcore:name={quoteattr(info["name"])}/>'
            '</adtcore:objectReferences>')
    verb = "unpublishing" if unpublish else "publishing"
    try:
        resp = session.post(
            f"{uri.ADT}/businessservices/odata{info['odata'].lower()}/{job}",
            body=body, content_type="application/xml",
            accept="application/vnd.sap.as+xml",
            params={"servicename": info["service"],
                    "serviceversion": info["version"]},
            action=f"{verb} {label}")
    except AdtError as e:
        return str(e)
    severity = next((el.text or "" for el in
                     iter_named(resp.content, "SEVERITY")), "")
    text = " ".join(filter(None, (
        next((el.text or "" for el in iter_named(resp.content, tag)), "")
        for tag in ("SHORT_TEXT", "LONG_TEXT"))))
    if severity.upper() != "OK":
        reason = text or severity or "no answer from SAP"
        return (f"Error: {verb} {label} failed: {reason}. Activate the "
                f"binding and its service definition first, then call again")
    published, url = service_url(session, info)
    out = f"OK: {text or verb + ' done'} (OData {info['odata']})"
    if url and not unpublish:
        out += f"\n  Service URL: {url}"
    if published == unpublish:
        out += (f"\n  Note: SAP still reports the service as "
                f"{'published' if published else 'not published'}")
    return out
