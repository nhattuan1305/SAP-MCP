# src/sap_mcp/adt/crud.py
"""Lock/unlock, tạo và xoá object ADT."""
from xml.sax.saxutils import escape, quoteattr

from ..transport.errors import LOCK_EXCEPTIONS, AdtError, raise_for
from ..transport.session import AdtSession
from . import uri
from .xmlutil import attrs, iter_named, localname

LOCK_ACCEPT = ("application/vnd.sap.as+xml;charset=UTF-8;"
               "dataname=com.sap.adt.lock.result")

# Root element + khai báo namespace cho payload create, theo từng object type.
CREATE_ROOTS = {
    "PROG": ("program:abapProgram",
             'xmlns:program="http://www.sap.com/adt/programs/programs"'),
    "INCL": ("include:abapInclude",
             'xmlns:include="http://www.sap.com/adt/programs/includes"'),
    "CLAS": ("class:abapClass",
             'xmlns:class="http://www.sap.com/adt/oo/classes"'),
    "INTF": ("intf:abapInterface",
             'xmlns:intf="http://www.sap.com/adt/oo/interfaces"'),
    "FUGR": ("group:abapFunctionGroup",
             'xmlns:group="http://www.sap.com/adt/functions/groups"'),
    "FUNC": ("fmodule:abapFunctionModule",
             'xmlns:fmodule="http://www.sap.com/adt/functions/fmodules"'),
    "FUGR/I": ("finclude:abapFunctionGroupInclude",
               'xmlns:finclude="http://www.sap.com/adt/functions/fincludes"'),
    "DDLS": ("ddl:ddlSource",
             'xmlns:ddl="http://www.sap.com/adt/ddic/ddlsources"'),
    "DDLX": ("ddlx:ddlxSource",
             'xmlns:ddlx="http://www.sap.com/adt/ddic/ddlxsources"'),
    "BDEF": ("blue:blueSource", 'xmlns:blue="http://www.sap.com/wbobj/blue"'),
    "SRVD": ("srvd:srvdSource",
             'xmlns:srvd="http://www.sap.com/adt/ddic/srvdsources"'),
    "SRVB": ("srvb:serviceBinding",
             'xmlns:srvb="http://www.sap.com/adt/ddic/ServiceBindings"'),
    "DCLS": ("dcl:dclSource",
             'xmlns:dcl="http://www.sap.com/adt/acm/dclsources"'),
    "DEVC": ("pak:package", 'xmlns:pak="http://www.sap.com/adt/packages"'),
    "TABL": ("blue:blueSource", 'xmlns:blue="http://www.sap.com/wbobj/blue"'),
    "STRU": ("blue:blueSource", 'xmlns:blue="http://www.sap.com/wbobj/blue"'),
    "DTEL": ("blue:wbobj",
             'xmlns:blue="http://www.sap.com/wbobj/dictionary/dtel"'),
    "DOMA": ("domain:domain",
             'xmlns:domain="http://www.sap.com/dictionary/domain"'),
    "TTYP": ("ttyp:tableType",
             'xmlns:ttyp="http://www.sap.com/dictionary/tabletype"'),
}


DDIC_STRICT_ACCEPT = {"TABL", "STRU", "DTEL", "DOMA", "DDLS", "DDLX", "SRVD",
                      "DCLS", "TTYP", "ENQU", "SRVB"}


def parse_lock_handle(data: bytes) -> str:
    for el in iter_named(data, "LOCK_HANDLE"):
        return (el.text or "").strip()
    return ""


def lock(session: AdtSession, object_type: str, name: str,
         parent: str | None = None) -> str:
    """Lấy lock MODIFY. Ném AdtError nếu object đang bị khoá nơi khác."""
    return lock_path(session, uri.root_path(object_type, name, parent),
                     f"{uri.kind(object_type).code} {name.upper()}")


def lock_path(session: AdtSession, path: str, label: str) -> str:
    """lock() cho object không có trong uri.KINDS (vd. ENHO/XHB)."""
    action = f"locking {label}"
    resp = session.post(path, accept=LOCK_ACCEPT, stateful=True,
                        params={"_action": "LOCK", "accessMode": "MODIFY"},
                        action=action)
    handle = parse_lock_handle(resp.content)
    if not handle:
        raise AdtError(resp.status_code, "", "SAP returned no lock handle",
                       session.system.name, action)
    return handle


def unlock(session: AdtSession, object_type: str, name: str, handle: str,
           parent: str | None = None) -> bool:
    """Nhả lock. Không bao giờ ném — luôn gọi trong finally.

    Nuốt MỌI lỗi (AdtError từ HTTP lẫn ValueError từ việc dựng path) chính vì
    hàm này luôn chạy trong finally: một lock bỏ sót chặn dev thật trong
    SE80, nhưng để unlock ném lên sẽ đè mất lỗi gốc đang xử lý.
    """
    try:
        path = uri.root_path(object_type, name, parent)
    except ValueError:
        return False
    return unlock_path(session, path, handle)


def unlock_path(session: AdtSession, path: str, handle: str) -> bool:
    """unlock() theo path. Không bao giờ ném, cùng lý do."""
    try:
        resp = session.post(path, stateful=True, check=False,
                            params={"_action": "UNLOCK", "lockHandle": handle})
        return resp.status_code in (200, 202, 204)
    except (AdtError, ValueError):
        return False


def is_unlocked(session: AdtSession, object_type: str, name: str,
                parent: str | None = None) -> bool:
    """True if a separate session can lock the object, i.e. nobody holds it.

    SAP answers 200 to UNLOCK whatever handle is sent (measured on 758), so
    the status of the unlock call proves nothing.
    """
    probe = AdtSession(session.system)
    try:
        handle = lock(probe, object_type, name, parent)
    except AdtError as e:
        if e.code in LOCK_EXCEPTIONS:
            return False
        raise
    else:
        unlock(probe, object_type, name, handle, parent)
        return True
    finally:
        probe.close()


def build_creation_body(object_type: str, name: str, package: str,
                        description: str, language: str = "EN",
                        service_definition: str | None = None,
                        binding_version: str = "V2",
                        parent: str | None = None) -> str:
    """Payload XML tạo object mới."""
    k = uri.kind(object_type)
    if not k.creatable:
        raise ValueError(f"object type {k.code} cannot be created with this tool")
    root, ns = CREATE_ROOTS[k.code]
    obj = name.strip().upper()
    pkg = package.strip().upper()
    lang = (language or "EN").upper()

    head = (f'<?xml version="1.0" encoding="UTF-8"?>\n'
            f'<{root} {ns} xmlns:adtcore="http://www.sap.com/adt/core" '
            f'adtcore:description={quoteattr(description)} '
            f'adtcore:name={quoteattr(obj)} '
            f'adtcore:type={quoteattr(k.adt_type)} '
            f'adtcore:language={quoteattr(lang)} '
            f'adtcore:masterLanguage={quoteattr(lang)}')
    if k.code == "SRVD":
        head += ' srvd:srvdSourceType="S"'
    extra = ""
    if k.code == "SRVB":
        if not service_definition:
            raise ValueError("SRVB requires service_definition")
        version = (binding_version or "V2").upper()
        if version not in ("V2", "V4"):
            raise ValueError("binding_version must be V2 or V4")
        # Shape of a GET of an existing binding. Attributes on the root
        # instead answer 500 "No implementation was selected for the current
        # BAdI" (measured on 758). Category 0 = UI, 1 = Web API.
        extra = (f'  <srvb:services srvb:name={quoteattr(obj)}>'
                 f'<srvb:content srvb:version="0001">'
                 f'<srvb:serviceDefinition adtcore:name='
                 f'{quoteattr(service_definition.strip().upper())}/>'
                 f'</srvb:content></srvb:services>\n'
                 f'  <srvb:binding srvb:type="ODATA" '
                 f'srvb:version={quoteattr(version)} srvb:category="0">'
                 f'<srvb:implementation adtcore:name={quoteattr(obj)}/>'
                 f'</srvb:binding>\n')
    container = ""
    if k.code == "FUGR/I" and parent:
        # Shape that worked on a real system: containerRef before packageRef,
        # lower-case uri like Eclipse sends.
        group = parent.strip().upper()
        container = (f'  <adtcore:containerRef adtcore:name={quoteattr(group)} '
                     f'adtcore:type="FUGR/F" adtcore:uri='
                     f'{quoteattr(uri.root_path("FUGR", group).lower())}/>\n')
    body = (f'{head}>\n{container}'
            f'  <adtcore:packageRef adtcore:name={quoteattr(pkg)}/>\n'
            f'{extra}</{root}>')
    return body


def create(session: AdtSession, object_type: str, name: str, package: str,
           description: str = "", transport: str | None = None,
           service_definition: str | None = None,
           binding_version: str = "V2", parent: str | None = None) -> None:
    """Tạo shell của object (chưa có source)."""
    object_type, name, parent = uri.function_group_target(object_type, name,
                                                          parent)
    k = uri.kind(object_type)
    body = build_creation_body(k.code, name, package, description,
                               session.system.language, service_definition,
                               binding_version, parent)
    path = f"{uri.ADT}/{k.collection}"
    if k.parent_param:
        path = (f"{uri.ADT}/{k.collection}/{(parent or '').upper()}"
                f"/{k.child_segment}")
    params = {"corrNr": transport} if transport else None
    # DDIC collections answer 406 unless Accept equals their own content type.
    accept = k.content_type if k.code in DDIC_STRICT_ACCEPT else "application/xml"
    session.post(path, body=body, content_type=k.content_type, accept=accept,
                 params=params, action=f"creating {k.code} {name.upper()}")


def exists(session: AdtSession, object_type: str, name: str,
           parent: str | None = None) -> bool:
    """True nếu object tồn tại, False nếu SAP trả 404.

    Mọi lỗi khác (500, 403, mất mạng...) được ném lên chứ KHÔNG quy về
    "không tồn tại" — một hệ đang hỏng không được phép trông giống một hệ
    trống, vì người gọi sẽ đi tạo đè lên.
    """
    resp = session.get(uri.root_path(object_type, name, parent), check=False)
    if 200 <= resp.status_code < 300:
        return True
    if resp.status_code == 404:
        return False
    raise_for(resp.status_code, resp.content, session.system.name,
              f"checking {uri.kind(object_type).code} {name.upper()}")


# ADT deletion API, the one Eclipse's Delete uses. Needs no lock and answers
# 200 with a per-object verdict plus SAP's own reasons (measured on 758).
DELETION_NS = ('xmlns:del="http://www.sap.com/adt/deletion" '
               'xmlns:adtcore="http://www.sap.com/adt/core"')
DELETION_CHECK_TYPE = "application/vnd.sap.adt.deletion.check.request.v1+xml"
DELETION_TYPE = "application/vnd.sap.adt.deletion.request.v1+xml"


def parse_deletion(data: bytes) -> dict | None:
    """First del:object of a check/delete response, or None."""
    for el in iter_named(data, "object"):
        a = attrs(el)
        messages = [(attrs(m).get("type", ""), "".join(m.itertext()).strip())
                    for m in el.iter() if localname(m.tag) == "message"]
        return {
            "ok": (a.get("isDeletable") or a.get("isDeleted")) == "true",
            "strong": int(a.get("externalStrongReferences") or 0),
            "weak": int(a.get("externalWeakReferences") or 0),
            "transport": next((t.text.strip() for t in el.iter()
                               if localname(t.tag) == "trkorr"
                               and (t.text or "").strip()), ""),
            "messages": [(t, text) for t, text in messages if text],
        }
    return None


def _deletion(session: AdtSession, step: str, inner: str, content_type: str,
              action: str) -> dict:
    root = "checkRequest" if step == "check" else "deletionRequest"
    body = (f'<?xml version="1.0" encoding="UTF-8"?><del:{root} {DELETION_NS}>'
            f'{inner}</del:{root}>')
    resp = session.post(f"{uri.ADT}/deletion/{step}", body=body,
                        content_type=content_type, accept="*/*", action=action)
    result = parse_deletion(resp.content)
    if result is None:
        raise AdtError(resp.status_code, "", "SAP returned no deletion result",
                       session.system.name, action)
    return result


def check_deletion(session: AdtSession, object_type: str, name: str,
                   parent: str | None = None) -> dict:
    """Ask SAP whether the object may be deleted. Read-only."""
    path = uri.root_path(object_type, name, parent)
    return _deletion(session, "check",
                     f"<del:object adtcore:uri={quoteattr(path)}/>",
                     DELETION_CHECK_TYPE,
                     f"checking deletion of {uri.kind(object_type).code} "
                     f"{name.upper()}")


def delete(session: AdtSession, object_type: str, name: str,
           transport: str | None = None, parent: str | None = None) -> dict:
    """Delete the object via the deletion API. Raises AdtError if SAP refuses."""
    path = uri.root_path(object_type, name, parent)
    action = f"deleting {uri.kind(object_type).code} {name.upper()}"
    if uri.kind(object_type).code == "SRVB":
        # The deletion API refuses a service binding with "cannot be created
        # without a package" (measured on 758); lock + DELETE works.
        handle = lock(session, object_type, name, parent)
        try:
            session.delete(path, stateful=True, action=action,
                           params={"lockHandle": handle,
                                   **({"corrNr": transport} if transport else {})})
        finally:
            unlock(session, object_type, name, handle, parent)
        return {"ok": True, "strong": 0, "weak": 0, "transport": "",
                "messages": []}
    tr = (f"<del:transportNumber>{escape(transport.strip().upper())}"
          f"</del:transportNumber>" if transport else "<del:transportNumber/>")
    result = _deletion(session, "delete",
                       f"<del:object adtcore:uri={quoteattr(path)}>{tr}"
                       f"</del:object>", DELETION_TYPE, action)
    if not result["ok"]:
        reason = "; ".join(t for _, t in result["messages"]) or "no reason given"
        raise AdtError(200, "", f"SAP did not delete the object: {reason}",
                       session.system.name, action)
    return result


# Collection /sap/bc/adt/packages nhận cả v1 lẫn v2, nhưng KHÔNG chấp nhận
# Accept '*/*' khi Content-Type là v1 (trả 415). v1 có trên mọi release nên
# giữ v1 và cho Accept trùng Content-Type.
PACKAGE_CONTENT_TYPE = "application/vnd.sap.adt.packages.v1+xml"


def build_package_body(name: str, description: str, parent: str,
                       language: str = "EN", responsible: str = "") -> str:
    """Payload tạo package. Package local ($…) thuộc software component LOCAL.

    Schema pak:package là một sequence bắt buộc: thiếu phần tử nào thì SAP
    trả 400 "System expected the element '...'". Riêng transportLayer thiếu
    thì handler dereference NULL và dump ra HTTP 500 — nên phần tử rỗng vẫn
    phải gửi, kể cả khi không có giá trị.
    """
    pkg = name.strip().upper()
    component = "LOCAL" if pkg.startswith("$") else "HOME"
    lang = (language or "EN").upper()
    return (
        f'<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<pak:package xmlns:pak="http://www.sap.com/adt/packages" '
        f'xmlns:adtcore="http://www.sap.com/adt/core" '
        f'adtcore:description={quoteattr(description)} '
        f'adtcore:name={quoteattr(pkg)} adtcore:type="DEVC/K" '
        f'adtcore:responsible={quoteattr(responsible.strip().upper())} '
        f'adtcore:language={quoteattr(lang)} '
        f'adtcore:masterLanguage={quoteattr(lang)}>\n'
        f'  <pak:attributes pak:packageType="development"/>\n'
        f'  <pak:superPackage adtcore:name={quoteattr(parent.strip().upper())}/>\n'
        f'  <pak:transport>\n'
        f'    <pak:softwareComponent pak:name={quoteattr(component)}/>\n'
        f'    <pak:transportLayer pak:name=""/>\n'
        f'  </pak:transport>\n'
        f'  <pak:translation/>\n'
        f'  <pak:useAccesses/>\n'
        f'  <pak:packageInterfaces/>\n'
        f'  <pak:subPackages/>\n'
        f'</pak:package>')


def create_package(session: AdtSession, name: str, description: str,
                   parent: str, transport: str | None = None) -> None:
    """Tạo một package mới dưới `parent`."""
    body = build_package_body(name, description, parent,
                              session.system.language,
                              session.system.username)
    params = {"corrNr": transport} if transport else None
    session.post(f"{uri.ADT}/packages", body=body,
                 accept=PACKAGE_CONTENT_TYPE,
                 content_type=PACKAGE_CONTENT_TYPE,
                 params=params, action=f"creating package {name.upper()}")
