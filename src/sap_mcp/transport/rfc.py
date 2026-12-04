"""ADT qua RFC, như Eclipse ADT: mỗi request HTTP gói vào một lần gọi
SADT_REST_RFC_ENDPOINT trên một kết nối RFC (gateway 33NN).

Dùng khi không tới được port HTTP(S) của ICM, vd SAProuter chỉ mở port SAP
GUI/RFC. Gọi thẳng sapnwrfc.dll (NW RFC SDK, có sẵn trong bộ cài SAP GUI)
bằng ctypes, vì pyrfc đã bị SAP ngừng hỗ trợ và gỡ khỏi PyPI.
"""
import ctypes as C
import os
import sys
import threading
from urllib.parse import urlsplit

import httpx

FM = "SADT_REST_RFC_ENDPOINT"
# RFC_RC: kết nối hỏng thì bỏ handle, lần gọi sau mở lại.
_BROKEN = {1, 6, 7, 13}  # COMMUNICATION_FAILURE, CLOSED, CANCELED, INVALID_HANDLE
# Dump hoặc message E/A/X trong ABAP: SAP trả lỗi rồi ĐÓNG kết nối. Qua HTTP
# cùng tình huống là một trang 500 của ICF; transport dựng lại đúng trang đó
# để lớp trên (vd. RunReport đọc "(Message E 00 398)") chạy như với HTTP.
RUNTIME_FAILURE, ABAP_MESSAGE = 3, 4
# Header do httpx tự thêm, không có nghĩa trong RFC (đã đăng nhập bằng user RFC).
_DROP = {"authorization", "host", "content-length", "accept-encoding",
         "connection", "cookie"}


class _ErrorInfo(C.Structure):
    _fields_ = [("code", C.c_int), ("group", C.c_int),
                ("key", C.c_wchar * 128), ("message", C.c_wchar * 512),
                ("msg_class", C.c_wchar * 21), ("msg_type", C.c_wchar * 2),
                ("msg_number", C.c_wchar * 4), ("v1", C.c_wchar * 51),
                ("v2", C.c_wchar * 51), ("v3", C.c_wchar * 51),
                ("v4", C.c_wchar * 51)]


class _ConnParam(C.Structure):
    _fields_ = [("name", C.c_wchar_p), ("value", C.c_wchar_p)]


class RfcError(Exception):
    def __init__(self, info: _ErrorInfo):
        self.code = info.code
        self.key, self.text = info.key, info.message
        self.msg_class, self.msg_type = info.msg_class, info.msg_type
        self.msg_number = info.msg_number
        super().__init__(" ".join(x for x in (info.key, info.message) if x)
                         or f"RFC error {info.code}")


_H, _E, _S = C.c_void_p, C.POINTER(_ErrorInfo), C.c_wchar_p
_PH, _PU, _U, _RC = C.POINTER(C.c_void_p), C.POINTER(C.c_uint), C.c_uint, C.c_int
_SIGNATURES = {
    "RfcOpenConnection": (_H, [C.POINTER(_ConnParam), _U, _E]),
    "RfcCloseConnection": (_RC, [_H, _E]),
    "RfcResetServerContext": (_RC, [_H, _E]),
    "RfcSetTraceDir": (_RC, [_S, _E]),
    "RfcGetFunctionDesc": (_H, [_H, _S, _E]),
    "RfcCreateFunction": (_H, [_H, _E]),
    "RfcDestroyFunction": (_RC, [_H, _E]),
    "RfcInvoke": (_RC, [_H, _H, _E]),
    "RfcGetStructure": (_RC, [_H, _S, _PH, _E]),
    "RfcGetTable": (_RC, [_H, _S, _PH, _E]),
    "RfcAppendNewRow": (_H, [_H, _E]),
    "RfcGetRowCount": (_RC, [_H, _PU, _E]),
    "RfcMoveTo": (_RC, [_H, _U, _E]),
    "RfcGetCurrentRow": (_H, [_H, _E]),
    "RfcSetString": (_RC, [_H, _S, _S, _U, _E]),
    "RfcGetString": (_RC, [_H, _S, _S, _U, _PU, _E]),
    "RfcGetStringLength": (_RC, [_H, _S, _PU, _E]),
    "RfcSetXString": (_RC, [_H, _S, C.c_char_p, _U, _E]),
    "RfcGetXString": (_RC, [_H, _S, C.c_char_p, _U, _PU, _E]),
}


class NwRfc:
    """Phần nhỏ của NW RFC SDK mà ADT cần: mở/đóng kết nối, gọi FM."""

    def __init__(self, path: str):
        if sys.platform != "win32":
            # shortcut: SAP_UC là UTF-16 = c_wchar chỉ trên Windows; Linux/macOS cần tự mã hoá chuỗi.
            raise OSError("ADT over RFC is only supported on Windows")
        # Mặc định SDK ghi dev_rfc.log vào thư mục hiện hành (thư mục project
        # của người dùng), ngay lúc nạp DLL; RFC_TRACE_DIR phải có trước đó.
        trace_dir = os.path.join(os.path.expanduser("~"), ".sap-mcp")
        os.makedirs(trace_dir, exist_ok=True)
        os.environ.setdefault("RFC_TRACE_DIR", trace_dir)
        try:
            self._dll = C.WinDLL(path)
        except OSError as e:
            raise OSError(f"cannot load NW RFC library {path!r}: {e}") from e
        for name, (restype, argtypes) in _SIGNATURES.items():
            fn = getattr(self._dll, name)
            fn.restype, fn.argtypes = restype, argtypes
        self._dll.RfcSetTraceDir(os.environ["RFC_TRACE_DIR"],
                                 C.byref(_ErrorInfo()))

    def open(self, params: dict) -> int:
        err = _ErrorInfo()
        arr = (_ConnParam * len(params))(
            *[_ConnParam(k, v) for k, v in params.items()])
        conn = self._dll.RfcOpenConnection(arr, len(params), C.byref(err))
        if not conn:
            raise RfcError(err)
        return conn

    def close(self, conn: int) -> None:
        self._dll.RfcCloseConnection(conn, C.byref(_ErrorInfo()))

    def reset(self, conn: int) -> None:
        """Bỏ user context phía ABAP, giữ kết nối (RfcResetServerContext)."""
        err = _ErrorInfo()
        self._ok(self._dll.RfcResetServerContext(conn, C.byref(err)), err)

    def call(self, conn: int, method: str, uri: str,
             headers: list[tuple[str, str]], body: bytes):
        """Gửi một request ADT. Trả (status, headers, body)."""
        d, err = self._dll, _ErrorInfo()
        desc = d.RfcGetFunctionDesc(conn, FM, C.byref(err))
        func = desc and d.RfcCreateFunction(desc, C.byref(err))
        if not func:
            raise RfcError(err)
        try:
            req = self._child(d.RfcGetStructure, func, "REQUEST")
            line = self._child(d.RfcGetStructure, req, "REQUEST_LINE")
            for name, value in (("METHOD", method), ("URI", uri),
                                ("VERSION", "HTTP/1.1")):
                self._set(line, name, value)
            table = self._child(d.RfcGetTable, req, "HEADER_FIELDS")
            for name, value in headers:
                row = d.RfcAppendNewRow(table, C.byref(err))
                if not row:
                    raise RfcError(err)
                self._set(row, "NAME", name)
                self._set(row, "VALUE", value)
            self._ok(d.RfcSetXString(req, "MESSAGE_BODY", body, len(body),
                                     C.byref(err)), err)
            self._ok(d.RfcInvoke(conn, func, C.byref(err)), err)

            resp = self._child(d.RfcGetStructure, func, "RESPONSE")
            status = self._child(d.RfcGetStructure, resp, "STATUS_LINE")
            table = self._child(d.RfcGetTable, resp, "HEADER_FIELDS")
            count = C.c_uint()
            self._ok(d.RfcGetRowCount(table, C.byref(count), C.byref(err)), err)
            out = []
            for i in range(count.value):
                self._ok(d.RfcMoveTo(table, i, C.byref(err)), err)
                row = d.RfcGetCurrentRow(table, C.byref(err))
                if not row:
                    raise RfcError(err)
                out.append((self._get(row, "NAME"), self._get(row, "VALUE")))
            return (int(self._get(status, "STATUS_CODE")), out,
                    self._get_bytes(resp, "MESSAGE_BODY"))
        finally:
            d.RfcDestroyFunction(func, C.byref(_ErrorInfo()))

    @staticmethod
    def _ok(rc: int, err: _ErrorInfo) -> None:
        if rc:
            raise RfcError(err)

    def _child(self, getter, handle: int, name: str) -> int:
        err, child = _ErrorInfo(), C.c_void_p()
        self._ok(getter(handle, name, C.byref(child), C.byref(err)), err)
        return child.value

    def _set(self, handle: int, name: str, value: str) -> None:
        err = _ErrorInfo()
        length = len(value.encode("utf-16-le")) // 2  # đơn vị SAP_UC
        self._ok(self._dll.RfcSetString(handle, name, value, length,
                                        C.byref(err)), err)

    def _length(self, handle: int, name: str) -> int:
        err, n = _ErrorInfo(), C.c_uint()
        self._ok(self._dll.RfcGetStringLength(handle, name, C.byref(n),
                                              C.byref(err)), err)
        return n.value

    def _get(self, handle: int, name: str) -> str:
        err, got = _ErrorInfo(), C.c_uint()
        n = self._length(handle, name) + 1
        buf = C.create_unicode_buffer(n)
        self._ok(self._dll.RfcGetString(handle, name, buf, n, C.byref(got),
                                        C.byref(err)), err)
        return buf.value

    def _get_bytes(self, handle: int, name: str) -> bytes:
        err, got = _ErrorInfo(), C.c_uint()
        n = self._length(handle, name)
        buf = C.create_string_buffer(max(n, 1))
        self._ok(self._dll.RfcGetXString(handle, name, buf, n, C.byref(got),
                                         C.byref(err)), err)
        return buf.raw[:got.value]


def connection_params(system) -> dict:
    # NO_COMPRESSION: with RFC compression on, some request bodies arrive
    # corrupted and SAP dumps XML_FORMAT_ERROR in SADT_REST_RFC_ENDPOINT
    # before ADT runs (measured: NW RFC SDK 7.50 PL11 against NW 7.58, a
    # 200 KB syntax-check body failed every time, either half alone passed,
    # and the same body passed uncompressed). ADT payloads are text, so the
    # cost is bandwidth only.
    params = {"ASHOST": urlsplit(system.url).hostname,
              "SYSNR": system.rfc_sysnr, "CLIENT": system.client,
              "LANG": system.language, "USER": system.username,
              "PASSWD": system.password, "NO_COMPRESSION": "1"}
    if system.saprouter:
        params["SAPROUTER"] = system.saprouter
    return params


def abap_error_page(e: RfcError) -> str:
    """Text an ICF 500 page carries for the same failure over HTTP."""
    text = " ".join((e.text or str(e)).split())
    if e.code == ABAP_MESSAGE and e.msg_type:
        return (f"Internal Server Error {text} "
                f"(Message {e.msg_type} {e.msg_class} {e.msg_number})")
    return f"Internal Server Error {text} (ABAP runtime error, see ST22)"


def _stateful(request: httpx.Request) -> bool:
    return request.headers.get("x-sap-adt-sessiontype", "").lower() == "stateful"


class RfcTransport(httpx.BaseTransport):
    """httpx transport chạy request ADT qua một kết nối RFC.

    Một transport giữ một kết nối RFC = một session ABAP, nên lock và
    stateful session của ADT sống trên đó giống như cookie session của HTTP.

    Khác HTTP ở chỗ session RFC KHÔNG tự hết sau một request stateless: mọi
    thứ request đó để lại trong user context (subroutine pool của data
    preview, attribute static, bộ nhớ) cộng dồn qua các lần gọi. Đo trên
    NetWeaver 7.58: lần RunQuery thứ 37 dump GENERATE_SUBPOOL_DIR_FULL (tối đa
    36 subroutine pool một session). Vì vậy sau mỗi request stateless,
    transport reset server context; HTTP cũng kết thúc stateful session khi
    gặp request stateless, nên lock vẫn chỉ sống qua chuỗi request stateful.
    shortcut: lời gọi RFC không có timeout; treo thì chờ tới khi SAP cắt.
    """

    def __init__(self, system, lib: NwRfc | None = None):
        self._params = connection_params(system)
        self._library = system.rfc_library
        self._lib = lib
        self._conn = None
        self._lock = threading.Lock()

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        headers = [(k, v) for k, v in request.headers.items()
                   if k.lower() not in _DROP]
        uri = request.url.raw_path.decode("ascii")
        with self._lock:
            try:
                if self._lib is None:
                    self._lib = NwRfc(self._library)
                if self._conn is None:
                    self._conn = self._lib.open(self._params)
                status, out, body = self._lib.call(
                    self._conn, request.method, uri, headers, request.read())
                if not _stateful(request):
                    self._reset()
            except RfcError as e:
                if e.code in (RUNTIME_FAILURE, ABAP_MESSAGE):
                    self._conn = None
                    return httpx.Response(500, text=abap_error_page(e),
                                          request=request)
                if e.code in _BROKEN:
                    self._conn = None
                raise httpx.ConnectError(f"RFC: {e}", request=request) from e
            except OSError as e:
                raise httpx.ConnectError(str(e), request=request) from e
        return httpx.Response(status, headers=out, content=body, request=request)

    def _reset(self) -> None:
        """Reset user context; lỗi thì bỏ kết nối để lần sau mở cái mới.

        Không ném: response của request vừa xong vẫn đúng, chỉ có context
        bẩn. Đóng kết nối cũng xoá context, chậm hơn một lần mở lại.
        """
        try:
            self._lib.reset(self._conn)
        except (RfcError, OSError):
            try:
                self._lib.close(self._conn)
            except (RfcError, OSError):
                pass
            self._conn = None

    def close(self) -> None:
        with self._lock:
            if self._conn is not None:
                self._lib.close(self._conn)
                self._conn = None
