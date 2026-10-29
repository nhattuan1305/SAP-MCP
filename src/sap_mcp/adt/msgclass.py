"""Message classes (SE91): read, create, add and update messages."""
from xml.sax.saxutils import quoteattr

from ..config.safety import check_write
from ..transport.errors import AdtError, raise_for
from ..transport.session import AdtSession
from . import crud, uri
from .xmlutil import attrs, iter_named, parse

CONTENT_TYPE = "application/vnd.sap.adt.mc.messageclass+xml"
MAX_TEXT = 73


def read(session: AdtSession, name: str) -> dict | None:
    """The message class, or None if it does not exist."""
    action = f"reading message class {name.upper()}"
    resp = session.get(uri.root_path("MSAG", name), accept=CONTENT_TYPE,
                       check=False)
    if resp.status_code == 404:
        return None
    raise_for(resp.status_code, resp.content, session.system.name, action)
    root = parse(resp.content)
    if root is None:
        raise AdtError(resp.status_code, "", "SAP returned no message class XML",
                       session.system.name, action)
    head = attrs(root)
    package = next((attrs(el).get("name", "") for el in
                    iter_named(resp.content, "packageRef")), "")
    messages = {}
    for el in iter_named(resp.content, "messages"):
        a = attrs(el)
        messages[a.get("msgno", "")] = {
            "text": a.get("msgtext", ""),
            "selfexplainatory": a.get("selfexplainatory", "true")}
    return {"description": head.get("description", ""), "package": package,
            "language": head.get("masterLanguage", ""), "messages": messages}


def build_body(name: str, description: str, package: str, language: str,
               messages: dict) -> str:
    parts = [f'<mc:messages mc:msgno={quoteattr(no)} '
             f'mc:msgtext={quoteattr(m["text"])} '
             f'mc:selfexplainatory={quoteattr(m["selfexplainatory"])}/>'
             for no, m in sorted(messages.items())]
    return (f'<?xml version="1.0" encoding="UTF-8"?>'
            f'<mc:messageClass xmlns:mc="http://www.sap.com/adt/MessageClass" '
            f'xmlns:adtcore="http://www.sap.com/adt/core" '
            f'adtcore:description={quoteattr(description)} '
            f'adtcore:language={quoteattr(language)} '
            f'adtcore:masterLanguage={quoteattr(language)} '
            f'adtcore:name={quoteattr(name.upper())} adtcore:type="MSAG/N">'
            f'<adtcore:packageRef adtcore:name={quoteattr(package.upper())}/>'
            f'{"".join(parts)}</mc:messageClass>')


def describe(name: str, mc: dict) -> str:
    lines = [f"MSAG {name.upper()} {mc['description']!r} (package {mc['package']})"]
    lines += [f"  {no}  {m['text']}" for no, m in sorted(mc["messages"].items())]
    if not mc["messages"]:
        lines.append("  (no messages)")
    return "\n".join(lines)


def show(session: AdtSession, name: str) -> str:
    mc = read(session, name)
    if mc is None:
        return (f"Error: message class {name.upper()} does not exist. Pass "
                f"messages and package to create it")
    return describe(name, mc)


def write(session: AdtSession, name: str, messages: dict,
          description: str = "", package: str | None = None,
          transport: str | None = None) -> str:
    """Add or update messages; create the class first if needed. Never deletes."""
    label = f"MSAG {name.upper()}"
    for no, text in messages.items():
        if not (len(no) == 3 and no.isdigit()):
            return f"Error: message number {no!r} must be 3 digits, e.g. '001'"
        # SAP only answers 400 "error when deserializing" for this.
        if len(text) > MAX_TEXT:
            return (f"Error: message {no} is {len(text)} characters long; "
                    f"the maximum is {MAX_TEXT}. Nothing was written")
    try:
        mc = read(session, name)
    except AdtError as e:
        return str(e)

    created = mc is None
    if created:
        if not package:
            return (f"Error: {label} does not exist. The package parameter is "
                    f"required to create it")
        mc = {"description": description or name.upper(), "package": package,
              "language": session.system.language, "messages": {}}
    gate = check_write(session.system, mc["package"], name, transport,
                       enforce_transport=True)
    if gate:
        return gate

    params = {"corrNr": transport} if transport else {}
    if created:
        try:
            session.post(f"{uri.ADT}/{uri.kind('MSAG').collection}",
                         body=build_body(name, mc["description"], mc["package"],
                                         mc["language"], {}),
                         content_type=CONTENT_TYPE, accept=CONTENT_TYPE,
                         params=params, action=f"creating {label}")
        except AdtError as e:
            return f"Error: could not create {label}: {e}"

    if description:
        mc["description"] = description
    for no, text in messages.items():
        old = mc["messages"].get(no, {"selfexplainatory": "true"})
        mc["messages"][no] = {**old, "text": text}

    handle = crud.lock(session, "MSAG", name)
    put_error = None
    try:
        # Send every message, not just the changed ones, so none can be lost.
        session.put(uri.root_path("MSAG", name),
                    body=build_body(name, mc["description"], mc["package"],
                                    mc["language"], mc["messages"]),
                    content_type=CONTENT_TYPE, accept=CONTENT_TYPE,
                    params={**params, "lockHandle": handle}, stateful=True,
                    action=f"writing {label}")
    except AdtError as e:
        put_error = str(e)
    finally:
        unlocked = crud.unlock(session, "MSAG", name, handle)

    note = (f"\n  Note: the empty {label} WAS created in {mc['package'].upper()}."
            if created and put_error else "")
    if put_error:
        tail = ("" if unlocked else
                f". The object may still be locked on system {session.system.name!r}")
        return f"{put_error}{tail}{note}"
    stranded = ("" if unlocked else
                f"\n  WARNING: the lock on {label} could NOT be released. Try "
                f"UnlockObject, or wait for the lock to expire.")
    verb = "created" if created else "wrote"
    return f"OK: {verb} {label}{stranded}\n{show(session, name)}"
