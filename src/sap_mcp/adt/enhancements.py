"""BAdI implementations (ENHO/XHB) and BAdI enhancement spots (ENHS/XSB).

Read side. Measured on NetWeaver 7.58 (S/4HANA 2023):

- enhancements/enhoxhb/<name> answers with enho:objectData: one
  enho:badiImplementation per implementation (BAdI definition, spot,
  implementing class, active flag, filter values).
- enhancements/enhsxsb/<name> answers 406 to application/xml; it needs
  application/vnd.sap.adt.enh.enhs.v2+xml and returns one
  enhs:badiDefinition per BAdI (interface, single use, filters).
- No ADT resource lists the implementations of a BAdI; table BADIIMPL_ENH
  does (one row per implementation, with ACTIVE), BADI_SPOT maps a BAdI
  definition to its spot.
"""
import re
from xml.sax.saxutils import quoteattr

from ..transport.errors import AdtError
from ..transport.session import AdtSession
from . import query
from . import uri as uri_mod
from .xmlutil import attrs, localname, parse

IMPL_PATH = f"{uri_mod.ADT}/enhancements/enhoxhb"
SPOT_PATH = f"{uri_mod.ADT}/enhancements/enhsxsb"
IMPL_ACCEPT = "application/vnd.sap.adt.enh.enhoxhb.v4+xml"
SPOT_ACCEPT = "application/vnd.sap.adt.enh.enhs.v2+xml"
_NAME = re.compile(r"^[A-Z0-9_]{1,30}$")
MAX_IMPLEMENTATIONS = 100


def _check(name: str) -> str:
    value = (name or "").strip().upper()
    if not _NAME.match(value):
        raise ValueError(f"{name!r} is not a valid enhancement or BAdI name "
                         "(letters, digits and _ only, at most 30)")
    return value


def _ref(el) -> dict:
    a = attrs(el)
    return {"name": a.get("name", ""), "type": a.get("type", ""),
            "uri": a.get("uri", "")}


def _header(root) -> dict:
    a = attrs(root)
    head = {"name": a.get("name", ""), "type": a.get("type", ""),
            "description": a.get("description", ""), "package": "",
            "language_version": a.get("abapLanguageVersion", "")}
    for el in root:
        if localname(el.tag) == "packageRef":
            head["package"] = attrs(el).get("name", "")
    return head


def parse_implementation(data: bytes) -> dict:
    root = parse(data)
    if root is None:
        return {}
    out = {**_header(root), "tool": "", "implementations": []}
    for el in root.iter():
        tag = localname(el.tag)
        if tag == "contentCommon":
            out["tool"] = attrs(el).get("toolType", "")
        elif tag == "badiImplementation":
            a = attrs(el)
            impl = {"name": a.get("name", ""), "text": a.get("shortText", ""),
                    "active": a.get("active") == "true",
                    "default": a.get("default") == "true",
                    "example": a.get("example") == "true",
                    "spot": "", "badi": "", "class": "", "filters": []}
            for child in el.iter():
                ctag = localname(child.tag)
                if ctag == "enhancementSpot":
                    impl["spot"] = _ref(child)["name"]
                elif ctag == "badiDefinition":
                    impl["badi"] = _ref(child)["name"]
                elif ctag == "implementingClass":
                    impl["class"] = _ref(child)["name"]
                elif ctag == "filterToken":
                    f = attrs(child)
                    impl["filters"].append(
                        f"{f.get('filterName', '')} {f.get('comparator', '=')} "
                        f"{f.get('value', '')}".strip())
            out["implementations"].append(impl)
    return out


def parse_spot(data: bytes) -> dict:
    root = parse(data)
    if root is None:
        return {}
    out = {**_header(root), "badis": []}
    for el in root.iter():
        if localname(el.tag) != "badiDefinition":
            continue
        a = attrs(el)
        badi = {"name": a.get("name", ""), "text": a.get("shorttext", ""),
                "single_use": a.get("singleUse") == "true",
                "fallback_class": a.get("useFallbackClass") == "true",
                "internal": a.get("internalUse") == "true",
                "interface": "", "filters": []}
        for child in el.iter():
            ctag = localname(child.tag)
            if ctag == "interface":
                badi["interface"] = _ref(child)["name"]
            elif ctag == "filter":
                f = attrs(child)
                badi["filters"].append(f.get("filterName", ""))
                check = next((_ref(c) for c in child.iter()
                              if localname(c.tag) == "checkObject"), None)
                badi.setdefault("filter_defs", {})[f.get("filterName", "")] = {
                    "type": f.get("filterType", "C"), "check": check}
        out["badis"].append(badi)
    return out


def implementations_of(session: AdtSession, spot: str = "",
                       badi: str = "") -> dict:
    """Rows of BADIIMPL_ENH for a spot or one BAdI definition."""
    where = (f"badi_name = '{_check(badi)}'" if badi
             else f"spotname = '{_check(spot)}'")
    r = query.run_query(
        session, "SELECT enhname, badi_impl, badi_name, active FROM badiimpl_enh "
                 f"WHERE {where} ORDER BY badi_name, enhname, badi_impl",
        MAX_IMPLEMENTATIONS)
    rows = [{"enhancement": row[0], "implementation": row[1],
             "badi": row[2], "active": row[3] == "X"} for row in r["rows"]]
    return {"rows": rows, "total": r.get("total", len(rows))}


def spot_of(session: AdtSession, badi: str) -> str:
    r = query.run_query(session, "SELECT enhspotname FROM badi_spot "
                                 f"WHERE badi_name = '{_check(badi)}'", 1)
    return r["rows"][0][0] if r["rows"] else ""


def read(session: AdtSession, name: str) -> dict:
    """Whatever `name` is: BAdI implementation, BAdI spot or BAdI definition."""
    value = _check(name)
    try:
        resp = session.get(f"{IMPL_PATH}/{value.lower()}", accept=IMPL_ACCEPT,
                           action=f"reading enhancement {value}")
        impl = parse_implementation(resp.content)
        if impl.get("tool") == "BADI_IMPL" or impl.get("implementations"):
            return {"kind": "implementation", **impl}
        return {"kind": "other_enhancement", **impl}
    except AdtError as e:
        if e.status != 404:
            raise
    spot, only = value, ""
    try:
        resp = session.get(f"{SPOT_PATH}/{value.lower()}", accept=SPOT_ACCEPT,
                           action=f"reading enhancement spot {value}")
    except AdtError as e:
        if e.status != 404:
            raise
        spot, only = spot_of(session, value), value
        if not spot:
            raise ValueError(
                f"{value} is neither a BAdI implementation, a BAdI enhancement "
                "spot nor a new-style BAdI definition. For a classic BAdI "
                "(SE18) or customer exit use FindExitRegistrations; for a "
                "source-code enhancement use GetSource(object_type='ENHO').")
        resp = session.get(f"{SPOT_PATH}/{spot.lower()}", accept=SPOT_ACCEPT,
                           action=f"reading enhancement spot {spot}")
    data = parse_spot(resp.content)
    if only:
        data["badis"] = [b for b in data["badis"] if b["name"] == only]
    data["implementations"] = implementations_of(session, spot=spot if not only else "",
                                                 badi=only)
    return {"kind": "badi" if only else "spot", **data}


# --- write: create or update one BAdI implementation ------------------------

_NS = ('xmlns:enho="http://www.sap.com/adt/enhancements/enho" '
       'xmlns:adtcore="http://www.sap.com/adt/core" '
       'xmlns:enhcore="http://www.sap.com/abapsource/enhancementscore"')


def _spot_ref(tag: str, spot: str) -> str:
    return (f'<{tag} adtcore:uri="{SPOT_PATH}/{spot.lower()}" '
            f'adtcore:type="ENHS/XSB" adtcore:name="{spot}"/>')


def create_body(name: str, description: str, package: str, spot: str,
                language: str) -> str:
    """Empty BAdI enhancement implementation bound to one spot.

    Measured on 7.58: without the spot in <enho:usages> SAP answers 400
    "I::000"; without <enho:contentSpecific> it rejects the XML.
    """
    return (f'<?xml version="1.0" encoding="UTF-8"?>'
            f'<enho:objectData {_NS} adtcore:description={quoteattr(description)} '
            f'adtcore:name="{name}" adtcore:type="ENHO/XHB" '
            f'adtcore:language="{language}" adtcore:masterLanguage="{language}">'
            f'<adtcore:packageRef adtcore:name={quoteattr(package)}/>'
            f'<enho:contentCommon enho:toolType="BADI_IMPL"><enho:usages>'
            f'<enhcore:referencedObject enhcore:program_id="R3TR" '
            f'enhcore:element_usage="EXTO">'
            f'{_spot_ref("enhcore:objectReference", spot)}'
            f'{_spot_ref("enhcore:mainObjectReference", spot)}'
            f'</enhcore:referencedObject></enho:usages></enho:contentCommon>'
            f'<enho:contentSpecific><enho:badiTechnology><enho:badiImplementations/>'
            f'</enho:badiTechnology></enho:contentSpecific></enho:objectData>')


def _filter_property(name: str, definition: dict) -> str:
    """Copy of the definition's filter: SAP refuses to activate a filter whose
    dictionary reference differs from the BAdI definition (measured on 758)."""
    check = definition.get("check")
    inner = ""
    if check:
        # Declared on the element itself, as SAP's own serializer does: the
        # enclosing document does not always bind the enhcore prefix.
        inner = (f'<enho:filterCheck xsi:type="enhcore:DictionaryCheck" '
                 f'xmlns:enhcore="http://www.sap.com/abapsource/enhancementscore">'
                 f'<enhcore:checkObject adtcore:uri={quoteattr(check["uri"])} '
                 f'adtcore:type={quoteattr(check["type"])} '
                 f'adtcore:name={quoteattr(check["name"])}/></enho:filterCheck>')
    return (f'<enho:filterProperty enho:filterName="{name}" '
            f'enho:filterType="{definition.get("type") or "C"}">{inner}'
            f'</enho:filterProperty>')


def implementation_element(impl: str, text: str, spot: str, badi: str,
                           class_name: str, active: bool,
                           filters: dict[str, str],
                           filter_defs: dict | None = None) -> str:
    tree = ""
    if filters:
        tokens = "".join(
            f'<enho:filterToken xsi:type="enho:Filter" enho:filterName="{f}" '
            f'enho:comparator="=" enho:value={quoteattr(v)} '
            f'enho:filterProperty="#//badi/contentSpecific///{impl}/filterTree/'
            f'filterProperty.{f}"/>' for f, v in filters.items())
        props = "".join(_filter_property(f, (filter_defs or {}).get(f, {}))
                        for f in filters)
        tree = (f'<enho:filterTree xmlns:xsi="http://www.w3.org/2001/'
                f'XMLSchema-instance">{tokens}{props}</enho:filterTree>')
    return (f'<enho:badiImplementation enho:name="{impl}" '
            f'enho:shortText={quoteattr(text)} enho:example="false" '
            f'enho:default="false" enho:active="{str(active).lower()}" '
            f'enho:customizingLock="">'
            f'{_spot_ref("enho:enhancementSpot", spot)}'
            f'<enho:badiDefinition adtcore:uri="{SPOT_PATH}/{spot.lower()}'
            f'#type=enhs%2fxb;name={badi.lower()}" adtcore:type="ENHS/XB" '
            f'adtcore:name="{badi}"/>'
            f'<enho:implementingClass adtcore:uri="{uri_mod.ADT}/oo/classes/'
            f'{class_name.lower()}" adtcore:type="CLAS/OC" '
            f'adtcore:name="{class_name}"/>{tree}</enho:badiImplementation>')


_IMPL_BLOCK = re.compile(r'<enho:badiImplementation\b[^>]*enho:name="(?P<n>[^"]+)"'
                         r'.*?</enho:badiImplementation>', re.S)


def merge_implementation(current: str, impl_name: str, element: str) -> str:
    """Replace the implementation of that name, or add it; keep the others."""
    for m in _IMPL_BLOCK.finditer(current):
        if m.group("n").upper() == impl_name:
            return current[:m.start()] + element + current[m.end():]
    if re.search(r"<enho:badiImplementations\s*/>", current):
        return re.sub(r"<enho:badiImplementations\s*/>",
                      f"<enho:badiImplementations>{element}"
                      f"</enho:badiImplementations>", current, count=1)
    if "</enho:badiImplementations>" in current:
        return current.replace("</enho:badiImplementations>",
                               f"{element}</enho:badiImplementations>", 1)
    if re.search(r"<enho:badiTechnology\s*/>", current):
        return re.sub(r"<enho:badiTechnology\s*/>",
                      f"<enho:badiTechnology><enho:badiImplementations>{element}"
                      f"</enho:badiImplementations></enho:badiTechnology>",
                      current, count=1)
    raise ValueError("unexpected ENHO content: no badiTechnology element")


def class_skeleton(class_name: str, interface: str, methods: list[str]) -> str:
    impl = "\n".join(f"  METHOD {interface.lower()}~{m.lower()}.\n  ENDMETHOD."
                     for m in methods)
    return (f"CLASS {class_name.lower()} DEFINITION PUBLIC FINAL CREATE PUBLIC.\n"
            f"  PUBLIC SECTION.\n    INTERFACES {interface.lower()}.\n"
            f"ENDCLASS.\n\n"
            f"CLASS {class_name.lower()} IMPLEMENTATION.\n{impl}\nENDCLASS.\n")


def write_implementation(session: AdtSession, enhancement: str, badi: str,
                         implementation: str = "", class_name: str = "",
                         package: str | None = None,
                         transport: str | None = None,
                         description: str = "", active: bool = True,
                         filters: dict[str, str] | None = None) -> str:
    """Upsert one BAdI implementation (and its class skeleton). Returns OK/Error."""
    from ..config.safety import check_write
    from . import crud, devtools, edit, objectinfo

    enho = _check(enhancement)
    badi_name = _check(badi)
    impl = _check(implementation or enho)
    cls = _check(class_name or f"ZCL_{impl}"[:30])
    filters = {_check(k): str(v) for k, v in (filters or {}).items()}

    spot = spot_of(session, badi_name)
    if not spot:
        return (f"Error: {badi_name} is not a BAdI definition of the enhancement "
                f"framework (no entry in BADI_SPOT). Classic BAdIs (SE18) are "
                f"implemented in SE19.")
    definition = next((b for b in parse_spot(session.get(
        f"{SPOT_PATH}/{spot.lower()}", accept=SPOT_ACCEPT,
        action=f"reading enhancement spot {spot}").content)["badis"]
        if b["name"] == badi_name), None)
    if not definition or not definition["interface"]:
        return f"Error: could not read the interface of BAdI {badi_name}"
    unknown = set(filters) - set(definition["filters"])
    if unknown:
        return (f"Error: BAdI {badi_name} has no filter {', '.join(sorted(unknown))}; "
                f"its filters: {', '.join(definition['filters']) or 'none'}")

    path = f"{IMPL_PATH}/{enho.lower()}"
    try:
        current = session.get(path, accept=IMPL_ACCEPT,
                              action=f"reading enhancement {enho}").text
        existing = parse_implementation(current.encode())
        if existing.get("tool") != "BADI_IMPL":
            return f"Error: {enho} exists and is not a BAdI enhancement implementation"
        target_package = existing.get("package") or package or ""
    except AdtError as e:
        if e.status != 404:
            raise
        current, target_package = None, (package or "").strip().upper()
        if not target_package:
            return f"Error: {enho} does not exist yet; pass package to create it"

    for name in (enho, cls):
        gate = check_write(session.system, target_package, name, transport)
        if gate:
            return gate

    done = []
    if not crud.exists(session, "CLAS", cls):
        methods = [m["name"] for m in objectinfo.interface_structure(
            session, definition["interface"]) if m["type"] == "INTF/IO"]
        outcome = edit.write_source(
            session, "CLAS", cls,
            class_skeleton(cls, definition["interface"], methods),
            package=target_package, transport=transport,
            description=f"BAdI {badi_name}"[:60])
        if not outcome.startswith("OK"):
            return f"Error: creating implementing class {cls} failed: {outcome}"
        done.append(f"created class {cls} implementing {definition['interface']} "
                    f"({len(methods)} empty methods)")

    if current is None:
        params = {"corrNr": transport} if transport else None
        session.post(IMPL_PATH, body=create_body(
                         enho, description or f"BAdI {badi_name}", target_package,
                         spot, session.system.language),
                     content_type=IMPL_ACCEPT, accept=IMPL_ACCEPT, params=params,
                     action=f"creating enhancement implementation {enho}")
        current = session.get(path, accept=IMPL_ACCEPT,
                              action=f"reading enhancement {enho}").text
        done.append(f"created enhancement implementation {enho}")

    body = merge_implementation(current, impl, implementation_element(
        impl, description or f"Implementation of {badi_name}", spot, badi_name,
        cls, active, filters, definition.get("filter_defs")))
    handle = crud.lock_path(session, path, f"ENHO {enho}")
    try:
        params = {"lockHandle": handle}
        if transport:
            params["corrNr"] = transport
        session.put(path, body=body, content_type=IMPL_ACCEPT, accept=IMPL_ACCEPT,
                    params=params, stateful=True,
                    action=f"writing BAdI implementation {impl}")
    finally:
        crud.unlock_path(session, path, handle)
    errors = devtools.activate_refs(session, [(path, enho)])
    if errors:
        text = "; ".join(m.get("text", "") for m in errors)
        return (f"Error: wrote {impl} into {enho} but activation failed: {text}. "
                + "; ".join(done))
    state = ("switched on" if active
             else "switched OFF: saved and activated, but not called at runtime")
    done.append(f"activated {enho}: BAdI implementation {impl} of {badi_name}, "
                f"class {cls}, {state}")
    return "OK: " + "; ".join(done)
