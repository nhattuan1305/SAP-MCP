"""API release state (release contracts C0-C4) of a repository object.

What Eclipse shows on the "API State" tab. The answer to the clean-core
question "may ABAP Cloud / key user code use this object, and if not, what
replaces it". Measured on NetWeaver 7.58 (S/4HANA 2023): GET
/sap/bc/adt/apireleases/<url-encoded object uri> returns one <ars:cNRelease>
element per contract the object type supports, each with its state and
successors; a contract the object type does not support is absent.
"""
import urllib.parse

from ..transport.session import AdtSession
from . import uri as uri_mod
from .xmlutil import attrs, localname, parse

BASE = f"{uri_mod.ADT}/apireleases"
ACCEPT = "application/vnd.sap.adt.apirelease.v10+xml"

CONTRACTS = {
    "C0": "extend (stable extension points, e.g. custom fields)",
    "C1": "use system-internally (ABAP Cloud, key user apps)",
    "C2": "use as remote API",
    "C3": "manage configuration content",
    "C4": "use in ABAP-managed database procedures",
}


def object_uri(object_type: str, name: str, parent: str | None = None,
               uri: str = "") -> str:
    """Root uri of the object: an explicit uri wins, '#...' and source parts go."""
    if uri:
        path = uri.split("#", 1)[0].split("?", 1)[0]
        for tail in ("/source/main",):
            if path.endswith(tail):
                path = path[: -len(tail)]
        if not path.startswith(uri_mod.ADT + "/"):
            raise ValueError(f"uri {uri!r} is not an ADT object uri")
        return path
    return uri_mod.root_path(object_type, name, parent)


def type_code(adt_type: str) -> str:
    """'CLAS/OC' -> 'CLAS'; a function module ('FUGR/FF') is 'FUNC'."""
    return "FUNC" if adt_type == "FUGR/FF" else adt_type.split("/")[0]


def _bool(value: str | None) -> bool:
    return (value or "").lower() == "true"


def parse_release(data: bytes) -> dict:
    root = parse(data)
    out = {"object": {}, "contracts": []}
    if root is None:
        return out
    for el in root:
        tag = localname(el.tag)
        if tag == "releasableObject":
            a = attrs(el)
            out["object"] = {"uri": a.get("uri", ""), "type": a.get("type", ""),
                             "name": a.get("name", "")}
        elif tag.startswith("c") and tag.endswith("Release") and attrs(el).get("contract"):
            a = attrs(el)
            item = {"contract": a["contract"],
                    "key_user_apps": _bool(a.get("useInKeyUserApps")),
                    "cloud_development": _bool(a.get("useInSAPCloudPlatform")),
                    "state": "", "state_text": "", "successors": [],
                    "successor_concept": "", "comment": a.get("comment", ""),
                    "changed_at": a.get("changedAt", "")[:10]}
            for child in el:
                ctag = localname(child.tag)
                if ctag == "status":
                    sa = attrs(child)
                    item["state"] = sa.get("state", "")
                    item["state_text"] = sa.get("stateDescription", "")
                elif ctag == "successors":
                    for succ in child:
                        sa = attrs(succ)
                        item["successors"].append(
                            {"type": sa.get("type", ""), "name": sa.get("name", ""),
                             "uri": sa.get("uri", "")})
                elif ctag == "successorConceptName":
                    item["successor_concept"] = (child.text or "").strip()
            out["contracts"].append(item)
    return out


def language_version(session: AdtSession, path: str) -> str:
    """adtcore:abapLanguageVersion of the object, '' when the type has none."""
    try:
        resp = session.get(path, action="reading object metadata")
    except Exception:  # noqa: BLE001 — the release state is the main answer
        return ""
    root = parse(resp.content)
    if root is None:
        return ""
    return attrs(root).get("abapLanguageVersion", "")


def release_state(session: AdtSession, object_type: str = "", name: str = "",
                  parent: str | None = None, uri: str = "") -> dict:
    path = object_uri(object_type, name, parent, uri)
    resp = session.get(f"{BASE}/{urllib.parse.quote(path, safe='')}",
                       accept=ACCEPT, action="reading the API release state")
    result = parse_release(resp.content)
    # A missing object also gets an empty answer, not a 404: tell them apart.
    if not result["contracts"] and session.get(
            path, check=False, action="checking the object").status_code == 404:
        label = f"{object_type.upper()} {name.upper()}".strip() or path
        raise ValueError(f"{label} not found")
    result["language_version"] = language_version(session, path)
    result["uri"] = path
    return result


def verdict(result: dict) -> list[str]:
    """Plain answers to the clean-core questions, from the contract states."""
    by = {c["contract"]: c for c in result["contracts"]}
    c1 = by.get("C1")
    lines = []
    if c1 and c1["state"] in ("RELEASED", "DEPRECATED"):
        where = [w for w, ok in (("ABAP for Cloud Development",
                                  c1["cloud_development"]),
                                 ("key user apps", c1["key_user_apps"])) if ok]
        if c1["state"] == "DEPRECATED":
            succ = ", ".join(f"{type_code(s['type'])} {s['name']}"
                             for s in c1["successors"]) or c1["successor_concept"]
            lines.append("Deprecated: still compiles in "
                         f"{' and '.join(where) or 'released code'}, but ATC "
                         f"flags it; use {succ or 'its successor'} instead.")
        elif where:
            lines.append(f"Released (C1) for {' and '.join(where)}.")
        else:
            lines.append("C1 released, but not visible in ABAP Cloud or key "
                         "user apps.")
    else:
        lines.append("Not released for use (C1): ABAP for Cloud Development "
                     "cannot use it; classic (tier 3) code only, or wrap it.")
        # C0 and C1 often name the same successor: list it once.
        succ = dict.fromkeys(f"{type_code(s['type'])} {s['name']}"
                             for c in result["contracts"] for s in c["successors"])
        if succ:
            lines.append("Successor: " + ", ".join(succ))
    c0 = by.get("C0")
    if c0 and c0["state"] == "RELEASED":
        lines.append("Released for extension (C0).")
    c2 = by.get("C2")
    if c2 and c2["state"] == "RELEASED":
        lines.append("Released as remote API (C2).")
    return lines
