# src/sap_mcp/tools/write.py
"""Tool ghi: WriteSource/EditSource, activate, khoá và CRUD."""
from ..adt import crud, devtools, edit, source as source_mod, uri
from ..config.safety import check_write
from . import format as fmt
from ._registry import ToolContext, call, require_write


def register(mcp, ctx: ToolContext, tool) -> None:
    @tool("WriteSource")
    def write_source(system: str, object_type: str, name: str, source: str,
                     package: str | None = None,
                     transport: str | None = None, activate: bool = True,
                     parent: str | None = None,
                     include: str | None = None) -> str:
        """Ghi source, tự tạo object nếu chưa tồn tại, rồi activate.

        package bắt buộc khi object chưa tồn tại. transport bắt buộc khi package
        không phải local ($TMP). Có lỗi cú pháp thì KHÔNG ghi gì cả.
        """
        return call(ctx, system, lambda s: edit.write_source(
            s, object_type, name, source, package, transport, activate,
            parent, include))

    @tool("EditSource")
    def edit_source(system: str, object_type: str, name: str, old: str,
                    new: str, transport: str | None = None,
                    activate: bool = True, parent: str | None = None,
                    include: str | None = None) -> str:
        """Thay chính xác đoạn `old` bằng `new` trong source rồi activate.

        `old` phải xuất hiện đúng MỘT lần — nếu không, thêm ngữ cảnh xung quanh.
        Có lỗi cú pháp thì KHÔNG ghi gì cả.
        """
        return call(ctx, system, lambda s: edit.edit_source(
            s, object_type, name, old, new, transport, activate, parent,
            include))

    @tool("Activate")
    def activate(system: str, object_type: str, name: str,
                 parent: str | None = None) -> str:
        """Activate một object đang inactive."""
        def run(session):
            blocked = require_write(session.system)
            if blocked:
                return blocked
            errors = devtools.activate(session, [(object_type, name, parent)])
            code = uri.kind(object_type).code
            if errors:
                lines = "\n".join(f"  - {e['text']}" for e in errors)
                return f"Error: activate {code} {name.upper()} thất bại:\n{lines}"
            return f"OK: đã activate {code} {name.upper()}"

        return call(ctx, system, run)

    @tool("ActivatePackage")
    def activate_package(system: str, package: str) -> str:
        """Activate hàng loạt mọi object đang inactive trong một package."""
        def run(session):
            blocked = require_write(session.system)
            if blocked:
                return blocked
            return fmt.activation_result(
                devtools.activate_package(session, package))

        return call(ctx, system, run)

    @tool("CreatePackage")
    def create_package(system: str, name: str, description: str,
                       parent: str = "$TMP",
                       transport: str | None = None) -> str:
        """Tạo package mới dưới `parent`. Package local bắt đầu bằng '$'."""
        def run(session):
            gate = check_write(session.system, parent, name, transport,
                               enforce_transport=True)
            if gate:
                return gate
            crud.create_package(session, name, description, parent, transport)
            return f"OK: đã tạo package {name.upper()} dưới {parent.upper()}"

        return call(ctx, system, run)

    @tool("GetInactiveObjects")
    def get_inactive_objects(system: str) -> str:
        """Liệt kê object đang inactive của user hiện tại."""
        return call(ctx, system, lambda s: fmt.objects(
            devtools.inactive_objects(s)))

    @tool("LockObject")
    def lock_object(system: str, object_type: str, name: str,
                    parent: str | None = None) -> str:
        """Lấy lock sửa đổi, trả lock handle.

        Lock chỉ sống trong phiên của hệ này; nhớ gọi UnlockObject khi xong,
        nếu không object sẽ bị khoá với cả người dùng thật trong SE80.
        """
        def run(session):
            blocked = require_write(session.system)
            if blocked:
                return blocked
            return (f"OK: lock handle = "
                    f"{crud.lock(session, object_type, name, parent)}")

        return call(ctx, system, run)

    @tool("UnlockObject")
    def unlock_object(system: str, object_type: str, name: str,
                      lock_handle: str, parent: str | None = None) -> str:
        """Nhả lock đã lấy bằng LockObject."""
        def run(session):
            ok = crud.unlock(session, object_type, name, lock_handle, parent)
            return ("OK: đã nhả lock" if ok else
                    "Error: SAP không xác nhận việc nhả lock")

        return call(ctx, system, run)

    @tool("CreateObject", expert=True)
    def create_object(system: str, object_type: str, name: str, package: str,
                      description: str = "", transport: str | None = None,
                      service_definition: str | None = None,
                      parent: str | None = None) -> str:
        """Tạo shell object mới (chưa có source). Dùng WriteSource để tạo kèm source."""
        def run(session):
            gate = check_write(session.system, package, name, transport,
                               enforce_transport=True)
            if gate:
                return gate
            crud.create(session, object_type, name, package, description,
                        transport, service_definition, parent=parent)
            return (f"OK: đã tạo {uri.kind(object_type).code} "
                    f"{name.upper()} trong {package.upper()}")

        return call(ctx, system, run)

    @tool("UpdateSource", expert=True)
    def update_source(system: str, object_type: str, name: str, source: str,
                      lock_handle: str, transport: str | None = None,
                      parent: str | None = None,
                      include: str | None = None) -> str:
        """PUT source thô với lock handle tự quản (từ LockObject). Không activate.

        Dùng WriteSource cho luồng thông thường — tool này chỉ để kiểm soát
        thủ công chuỗi lock → ghi → unlock.
        """
        def run(session):
            package = source_mod.object_package(session, object_type, name,
                                                parent) or ""
            gate = check_write(session.system, package, name, transport,
                               enforce_transport=True)
            if gate:
                return gate
            source_mod.put_source(session, object_type, name, source,
                                  lock_handle, transport, parent, include)
            return (f"OK: đã ghi {uri.kind(object_type).code} "
                    f"{name.upper()} (chưa activate)")

        return call(ctx, system, run)

    @tool("DeleteObject", expert=True)
    def delete_object(system: str, object_type: str, name: str,
                      transport: str | None = None,
                      parent: str | None = None) -> str:
        """Xoá một object khỏi hệ SAP. Không hoàn tác được."""
        def run(session):
            package = source_mod.object_package(session, object_type, name,
                                                parent) or ""
            gate = check_write(session.system, package, name, transport,
                               enforce_transport=True)
            if gate:
                return gate
            crud.delete(session, object_type, name, transport, parent)
            return f"OK: đã xoá {uri.kind(object_type).code} {name.upper()}"

        return call(ctx, system, run)
