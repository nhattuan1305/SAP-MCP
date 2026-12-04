"""Text elements of programs, classes and function groups: selection texts
and text symbols, in the logon language."""
from ..config.safety import check_write
from ..transport.errors import AdtError
from ..transport.session import AdtSession
from . import crud, devtools, uri
from .xmlutil import attrs, iter_named

COLLECTIONS = {"PROG": "programs", "CLAS": "classes", "FUGR": "functiongroups"}
MIME = "application/vnd.sap.adt.textelements.{}.v1"
# What SAP shows for a selection parameter that has no text.
NO_TEXT = "?..."
DDIC_REF = "@DDICReference"
MAX_LENGTH = "@MaxLength:"
SELECTION_MAX = 30
SYMBOL_MAX = 132


def _target(object_type: str, name: str) -> tuple[str, str]:
    object_type, name, _ = uri.function_group_target(object_type, name)
    code = uri.kind(object_type).code
    if code not in COLLECTIONS:
        raise ValueError(f"text elements are supported for PROG, CLAS and "
                         f"FUGR, not {code}")
    obj = uri.root_path(code, name).rsplit("/", 1)[1]  # validates the name
    return code, f"{uri.ADT}/textelements/{COLLECTIONS[code]}/{obj}"


def parse(text: str) -> list[dict]:
    """Blocks separated by a blank line: '@...' annotation lines, then KEY=text."""
    entries = []
    for block in text.replace("\r\n", "\n").split("\n\n"):
        lines = [line for line in block.split("\n") if line.strip()]
        body = [line for line in lines if not line.startswith("@")]
        if not body:
            continue
        key, _, value = body[0].partition("=")
        entries.append({"key": key.strip(), "text": value,
                        "notes": [line for line in lines if line.startswith("@")]})
    return entries


def serialize(entries: list[dict], key_width: int = 0) -> str:
    return "\r\n\r\n".join(
        "\r\n".join(e["notes"] + [f"{e['key']:<{key_width}}={e['text']}"])
        for e in entries)


def merge_selections(entries: list[dict], changes: dict) -> list[dict]:
    by_key = {e["key"].upper(): e for e in entries}
    for key, text in changes.items():
        entry = by_key.get(key.strip().upper())
        if entry is None:
            known = ", ".join(by_key) or "(none)"
            # SAP stores unknown names without complaint, so catch typos here.
            raise ValueError(f"{key!r} is not a parameter or select-option of "
                             f"this selection screen. Known: {known}")
        if len(text or "") > SELECTION_MAX:
            raise ValueError(f"selection text for {key!r} is {len(text)} "
                             f"characters; the maximum is {SELECTION_MAX}")
        entry["text"] = text or NO_TEXT
        entry["notes"] = [n for n in entry["notes"] if n != DDIC_REF]
    return entries


def merge_symbols(entries: list[dict], changes: dict) -> list[dict]:
    by_key = {e["key"].upper(): e for e in entries}
    for key, text in changes.items():
        key = key.strip().upper()
        if len(key) != 3:
            raise ValueError(f"text symbol key {key!r} must be exactly 3 "
                             f"characters, e.g. '001' for TEXT-001")
        if len(text) > SYMBOL_MAX:
            raise ValueError(f"text symbol {key} is {len(text)} characters; "
                             f"the maximum is {SYMBOL_MAX}")
        entry = by_key.get(key)
        if entry is None:
            entry = {"key": key, "text": "", "notes": []}
            entries.append(entry)
            by_key[key] = entry
        # Every symbol needs its own @MaxLength, at least the text length.
        limit = max([len(text)] + [int(n[len(MAX_LENGTH):]) for n in entry["notes"]
                                   if n.startswith(MAX_LENGTH)])
        entry["text"] = text
        entry["notes"] = ([n for n in entry["notes"] if not n.startswith(MAX_LENGTH)]
                          + [f"{MAX_LENGTH}{limit}"])
    return entries


def read(session: AdtSession, object_type: str, name: str) -> dict:
    code, path = _target(object_type, name)
    action = f"reading text elements of {code} {name.upper()}"
    meta = session.get(path, action=action)
    package = next((attrs(el).get("name", "") for el in
                    iter_named(meta.content, "packageRef")), "")
    out = {"code": code, "path": path, "package": package}
    for kind in ("selections", "symbols"):
        resp = session.get(f"{path}/source/{kind}", accept=MIME.format(kind),
                           action=action)
        out[kind] = parse(resp.text)
    return out


def describe(session: AdtSession, state: dict, name: str) -> str:
    lines = [f"{state['code']} {name.upper()} text elements (language "
             f"{session.system.language}, package {state['package']})",
             "Selection texts:"]
    for e in state["selections"]:
        text = "(no text)" if e["text"] == NO_TEXT else e["text"]
        source = " (from dictionary)" if DDIC_REF in e["notes"] else ""
        lines.append(f"  {e['key']:<8}  {text}{source}")
    if not state["selections"]:
        lines.append("  (none)")
    lines.append("Text symbols:")
    for e in state["symbols"]:
        lines.append(f"  {e['key']}  {e['text']}")
    if not state["symbols"]:
        lines.append("  (none)")
    return "\n".join(lines)


def show(session: AdtSession, object_type: str, name: str) -> str:
    return describe(session, read(session, object_type, name), name)


def _lock(session: AdtSession, path: str, label: str) -> str:
    # The text pool has its own lock; a lock on the program is rejected (423).
    action = f"locking text elements of {label}"
    resp = session.post(path, accept=crud.LOCK_ACCEPT, stateful=True,
                        params={"_action": "LOCK", "accessMode": "MODIFY"},
                        action=action)
    handle = crud.parse_lock_handle(resp.content)
    if not handle:
        raise AdtError(resp.status_code, "", "SAP returned no lock handle",
                       session.system.name, action)
    return handle


def _unlock(session: AdtSession, path: str, handle: str) -> bool:
    try:
        resp = session.post(path, stateful=True, check=False,
                            params={"_action": "UNLOCK", "lockHandle": handle})
        return resp.status_code in (200, 202, 204)
    except AdtError:
        return False


def write(session: AdtSession, object_type: str, name: str,
          selections: dict | None = None, symbols: dict | None = None,
          transport: str | None = None) -> str:
    """Merge the given texts into the current ones, write, activate."""
    try:
        state = read(session, object_type, name)
    except AdtError as e:
        return str(e)
    except ValueError as e:
        return f"Error: {e}"
    code, path = state["code"], state["path"]
    label = f"{code} {name.upper()}"
    if code == "CLAS" and selections:
        return f"Error: classes have no selection texts. Only symbols can be set for {label}"

    gate = check_write(session.system, state["package"], name, transport,
                       enforce_transport=True)
    if gate:
        return gate

    try:
        bodies = []
        if selections:
            bodies.append(("selections", serialize(
                merge_selections(state["selections"], selections), 8)))
        if symbols:
            bodies.append(("symbols", serialize(
                merge_symbols(state["symbols"], symbols))))
    except ValueError as e:
        return f"Error: {e}. Nothing was written"

    params = {"corrNr": transport} if transport else {}
    handle = _lock(session, path, label)
    params["lockHandle"] = handle
    put_error = None
    try:
        # Only stateful calls until unlock: a stateless one drops the lock.
        for kind, body in bodies:
            session.put(f"{path}/source/{kind}", body=body,
                        accept=MIME.format(kind),
                        content_type=f"{MIME.format(kind)}; charset=utf-8",
                        params=params, stateful=True,
                        action=f"writing {kind} of {label}")
    except AdtError as e:
        put_error = str(e)
    finally:
        unlocked = _unlock(session, path, handle)

    if put_error:
        tail = ("" if unlocked else
                f". The text elements may still be locked on system {session.system.name!r}")
        return f"{put_error}{tail}"
    stranded = ("" if unlocked else
                f"\n  WARNING: the lock on the text elements of {label} could "
                f"NOT be released. Wait for it to expire or release it in SM12.")

    act_errors = devtools.activate_refs(session, [(path, name)])
    if act_errors:
        lines = "\n".join(f"  - {m['text']}" for m in act_errors)
        return (f"Error: wrote the text elements of {label} but activation "
                f"failed:\n{lines}{stranded}")
    return (f"OK: wrote the text elements of {label} and activated them{stranded}\n"
            f"{show(session, object_type, name)}")
