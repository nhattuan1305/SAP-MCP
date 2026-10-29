"""Create or update data elements and domains.

Neither has a text source: the whole object is one XML document, written back
with lock -> PUT -> unlock, then activated. Element order follows what SAP
returns on GET; the schema is a strict sequence.
"""
from xml.sax.saxutils import escape, quoteattr

from ..config.safety import check_write
from ..transport.errors import AdtError, raise_for
from ..transport.session import AdtSession
from . import crud, devtools, uri
from .edit import rollback_note
from .xmlutil import attrs, iter_named, parse

LABELS = {"short": 10, "medium": 20, "long": 40, "heading": 55}
# DDIC built-in types (DD01L-DATATYPE on NW 758). SAP turns an unknown type
# into ' ' and only fails at activation, so check here.
DATA_TYPES = {
    "ACCP", "CHAR", "CLNT", "CUKY", "CURR", "D16D", "D16N", "D16R", "D16S",
    "D34D", "D34N", "D34R", "D34S", "DATN", "DATS", "DEC", "FLTP", "GGM1",
    "INT1", "INT2", "INT4", "INT8", "LANG", "LCHR", "LRAW", "NUMC", "PREC",
    "QUAN", "RAW", "RSTR", "SSTR", "STRG", "TIMN", "TIMS", "UNIT", "UTCL",
    "VARC"}
NUMERIC_TYPES = {"INT1", "INT2", "INT4", "INT8", "DEC", "CURR", "QUAN", "FLTP"}


def _data_type(data_type: str) -> str:
    dtype = (data_type or "").strip().upper()
    if not dtype:
        raise ValueError("data_type is required (e.g. CHAR, NUMC, DEC)")
    if dtype not in DATA_TYPES:
        raise ValueError(f"unknown DDIC data type {dtype!r}. Valid: "
                         f"{', '.join(sorted(DATA_TYPES))}")
    return dtype


def _check_fixed_values(dtype: str, length: int, fixed_values: dict) -> None:
    for low in fixed_values:
        low = str(low)
        # Numeric lengths count digits, not sign or decimal point.
        size = (sum(c.isdigit() for c in low) if dtype in NUMERIC_TYPES
                else len(low))
        if size > int(length):
            raise ValueError(f"fixed value {low!r} is longer than the domain "
                             f"length {length}")
        if dtype == "NUMC" and not low.isdigit():
            raise ValueError(f"fixed value {low!r} is not valid for NUMC "
                             f"(digits only)")
        if dtype in NUMERIC_TYPES:
            try:
                float(low)
            except ValueError:
                raise ValueError(f"fixed value {low!r} is not a number, but "
                                 f"the domain type is {dtype}") from None


def _head(root: str, ns: str, code: str, name: str, description: str,
          package: str, language: str, master: str | None) -> str:
    # Without masterLanguage SAP silently drops fixed-value texts (DD07T).
    lang = quoteattr((language or "EN").upper())
    master = quoteattr((master or language or "EN").upper())
    return (f'<?xml version="1.0" encoding="UTF-8"?>'
            f'<{root} {ns} xmlns:adtcore="http://www.sap.com/adt/core" '
            f'adtcore:description={quoteattr(description)} '
            f'adtcore:name={quoteattr(name.strip().upper())} '
            f'adtcore:type={quoteattr(uri.kind(code).adt_type)} '
            f'adtcore:language={lang} adtcore:masterLanguage={master}>'
            f'<adtcore:packageRef adtcore:name={quoteattr(package.strip().upper())}/>')


def _el(prefix: str, tag: str, value) -> str:
    text = escape(str(value)) if value not in (None, "") else ""
    return f"<{prefix}:{tag}>{text}</{prefix}:{tag}>" if text else f"<{prefix}:{tag}/>"


def _bool(value: bool) -> str:
    return "true" if value else "false"


def domain_xml(name: str, description: str, package: str, data_type: str,
               length: int, decimals: int = 0,
               fixed_values: dict | None = None, lowercase: bool = False,
               language: str = "EN", master: str | None = None) -> str:
    dtype = _data_type(data_type)
    _check_fixed_values(dtype, length, fixed_values or {})
    fixed = "".join(
        f"<doma:fixValue>{_el('doma', 'position', f'{i:04d}')}"
        f"{_el('doma', 'low', low)}<doma:high/>{_el('doma', 'text', text)}"
        f"</doma:fixValue>"
        for i, (low, text) in enumerate((fixed_values or {}).items(), 1))
    return (_head("doma:domain",
                  'xmlns:doma="http://www.sap.com/dictionary/domain"',
                  "DOMA", name, description, package, language, master)
            + "<doma:content><doma:typeInformation>"
            + _el("doma", "datatype", dtype)
            + _el("doma", "length", int(length))
            + _el("doma", "decimals", int(decimals or 0))
            # Empty output length: SAP derives it (DEC 13,2 -> 17), as SE11 does.
            + "</doma:typeInformation><doma:outputInformation><doma:length/>"
            + "<doma:style>00</doma:style><doma:conversionExit/>"
            + "<doma:signExists>false</doma:signExists>"
            + _el("doma", "lowercase", _bool(lowercase))
            + "<doma:ampmFormat>false</doma:ampmFormat>"
            + "</doma:outputInformation><doma:valueInformation>"
            + "<doma:valueTableRef/><doma:appendExists>false</doma:appendExists>"
            + (f"<doma:fixValues>{fixed}</doma:fixValues>" if fixed
               else "<doma:fixValues/>")
            + "</doma:valueInformation></doma:content></doma:domain>")


def data_element_xml(name: str, description: str, package: str,
                     domain: str | None = None, data_type: str | None = None,
                     length: int | None = None, decimals: int = 0,
                     labels: dict | None = None, language: str = "EN",
                     master: str | None = None) -> str:
    if bool(domain) == bool(data_type):
        raise ValueError("give either domain or data_type (with length)")
    unknown = set(labels or {}) - set(LABELS)
    if unknown:
        raise ValueError(f"unknown label key(s) {sorted(unknown)}; "
                         f"valid: {', '.join(LABELS)}")
    for k, text in (labels or {}).items():
        if len(text or "") > LABELS[k]:
            raise ValueError(f"{k} label is longer than {LABELS[k]} characters")
    texts = {k: (labels or {}).get(k) or description[:size]
             for k, size in LABELS.items()}
    if domain:
        kind, type_name, dtype, leng, dec = "domain", domain.upper(), "", 0, 0
    else:
        kind, type_name = "predefinedAbapType", ""
        dtype, leng, dec = _data_type(data_type), int(length or 0), int(decimals or 0)
    body = (_el("dtel", "typeKind", kind) + _el("dtel", "typeName", type_name)
            + _el("dtel", "dataType", dtype)
            + _el("dtel", "dataTypeLength", leng)
            + _el("dtel", "dataTypeDecimals", dec))
    for k, size in LABELS.items():
        body += (_el("dtel", f"{k}FieldLabel", texts[k])
                 + _el("dtel", f"{k}FieldLength", size)
                 + _el("dtel", f"{k}FieldMaxLength", size))
    body += ("<dtel:searchHelp/><dtel:searchHelpParameter/>"
             "<dtel:setGetParameter/><dtel:defaultComponentName/>"
             "<dtel:deactivateInputHistory>false</dtel:deactivateInputHistory>"
             "<dtel:changeDocument>false</dtel:changeDocument>"
             "<dtel:leftToRightDirection>false</dtel:leftToRightDirection>"
             "<dtel:deactivateBIDIFiltering>false</dtel:deactivateBIDIFiltering>")
    return (_head("blue:wbobj",
                  'xmlns:blue="http://www.sap.com/wbobj/dictionary/dtel"',
                  "DTEL", name, description, package, language, master)
            + '<dtel:dataElement '
              'xmlns:dtel="http://www.sap.com/adt/dictionary/dataelements">'
            + body + "</dtel:dataElement></blue:wbobj>")


def _domain_problem(session: AdtSession, domain: str) -> str | None:
    """Error text if the domain a data element refers to cannot be used."""
    label = f"domain {domain.strip().upper()}"
    resp = session.get(uri.root_path("DOMA", domain),
                       accept=uri.kind("DOMA").content_type, check=False)
    if resp.status_code == 404:
        return f"Error: {label} does not exist. Create it first with WriteDomain"
    if not 200 <= resp.status_code < 300:
        raise_for(resp.status_code, resp.content, session.system.name,
                  f"reading {label}")
    root = parse(resp.content)
    # version="new": created but never activated, so no active version yet.
    if root is not None and attrs(root).get("version") == "new":
        return (f"Error: {label} has no active version. Activate it first "
                f"(Activate DOMA {domain.strip().upper()}), then call again")
    return None


def _save(session: AdtSession, code: str, name: str, description: str,
          package: str | None, transport: str | None, build,
          precheck=None) -> str:
    label = f"{code} {name.upper()}"
    k = uri.kind(code)
    try:
        existing = crud.exists(session, code, name)
        target, master = package, None
        if existing:
            # Keep the object's own package and master language on update.
            data = session.get(uri.root_path(code, name), accept=k.content_type,
                               action=f"reading {label}").content
            root = parse(data)
            master = attrs(root).get("masterLanguage") if root is not None else None
            # The real package wins, or a passed "$TMP" would slip a
            # forbidden package past check_write.
            target = next(
                (attrs(el).get("name") for el in iter_named(data, "packageRef")),
                None) or target
        if not existing and not target:
            return (f"Error: {label} does not exist. The package parameter is "
                    f"required to create it")
        gate = check_write(session.system, target, name, transport,
                           enforce_transport=True)
        if gate:
            return gate
        body = build(target, session.system.language, master)
        problem = precheck() if precheck else None
        if problem:
            return f"{problem}. Nothing was written"
        if not existing:
            crud.create(session, code, name, target, description, transport)
    except ValueError as e:
        return f"Error: {e}. Nothing was written"
    except AdtError as e:
        return str(e)

    def failed(text: str) -> str:
        if not existing:
            return text + rollback_note(session, code, name, target, transport)
        if "activation failed" not in text:
            return text
        return (text + f"\n  Note: an INACTIVE version of {label} is now on "
                f"the system; the active version is unchanged and still used "
                f"at runtime. Fix the input and call again, or retrieve the "
                f"active version in SE11 (Utilities > Versions > Version "
                f"Management) to discard the change.")

    params = {"corrNr": transport} if transport else {}
    try:
        handle = crud.lock(session, code, name)
    except AdtError as e:
        return failed(str(e))
    put_error = None
    try:
        session.put(uri.root_path(code, name), body=body,
                    content_type=k.content_type, accept=k.content_type,
                    params={"lockHandle": handle, **params},
                    action=f"writing {label}")
    except AdtError as e:
        put_error = str(e)
    finally:
        unlocked = crud.unlock(session, code, name, handle)
    if put_error:
        return failed(put_error)
    stranded = ("" if unlocked else
                f"\n  WARNING: the lock on {label} could NOT be released. "
                f"Try UnlockObject, or wait for the lock to expire.")

    try:
        errors = devtools.activate(session, [(code, name, None)])
    except AdtError as e:
        return failed(f"Error: wrote {label} but activation failed: {e}{stranded}")
    if errors:
        lines = "\n".join(f"  - {m['text']}" for m in errors)
        return failed(f"Error: wrote {label} but activation failed:\n{lines}{stranded}")
    verb = "updated" if existing else "created"
    return f"OK: {verb} {label} and activated it{stranded}"


def write_domain(session: AdtSession, name: str, description: str,
                 data_type: str, length: int, decimals: int = 0,
                 fixed_values: dict | None = None, lowercase: bool = False,
                 package: str | None = None,
                 transport: str | None = None) -> str:
    """Create or update a domain, then activate it."""
    return _save(session, "DOMA", name, description, package, transport,
                 lambda pkg, lang, master: domain_xml(
                     name, description, pkg, data_type, length, decimals,
                     fixed_values, lowercase, lang, master))


def write_data_element(session: AdtSession, name: str, description: str,
                       domain: str | None = None,
                       data_type: str | None = None,
                       length: int | None = None, decimals: int = 0,
                       labels: dict | None = None,
                       package: str | None = None,
                       transport: str | None = None) -> str:
    """Create or update a data element, then activate it."""
    return _save(session, "DTEL", name, description, package, transport,
                 lambda pkg, lang, master: data_element_xml(
                     name, description, pkg, domain, data_type, length,
                     decimals, labels, lang, master),
                 precheck=(lambda: _domain_problem(session, domain))
                 if domain else None)
