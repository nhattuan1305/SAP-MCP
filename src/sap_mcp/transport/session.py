# src/sap_mcp/transport/session.py
"""Phiên HTTP tới một hệ SAP on-premise qua ADT."""
import threading
from urllib.parse import urlsplit

import httpx

from ..config.registry import System
from .errors import AdtError, raise_for
from .rfc import RfcTransport
from .saprouter import router_transport

DISCOVERY = "/sap/bc/adt/discovery"

# Kết nối bị giới hạn ở 10s để phát hiện host chết nhanh; read/write/pool lấy
# theo system.timeout vì activation/ATC hợp lệ có thể chạy nhiều phút.
_MAX_CONNECT_TIMEOUT = 10.0


def base_url(url: str) -> str:
    """Chỉ giữ scheme://host:port."""
    parts = urlsplit(url.strip())
    return f"{parts.scheme}://{parts.netloc}"


def verify_option(system: System):
    """Giá trị `verify` cho httpx: đường dẫn CA bundle nếu có, ngược lại cờ bool."""
    if system.ca_bundle:
        return system.ca_bundle
    return bool(system.verify_ssl)


def _build_timeout(system: System) -> httpx.Timeout:
    connect = min(_MAX_CONNECT_TIMEOUT, system.timeout)
    return httpx.Timeout(connect=connect, read=system.timeout,
                         write=system.timeout, pool=system.timeout)


class AdtSession:
    """Một phiên tới một hệ SAP qua ADT.

    SessionPool là cách được chấp thuận để lấy một instance: lock handle của
    SAP chỉ hợp lệ trong một stateful session trên MỘT connection cho mỗi hệ,
    nên không được tạo AdtSession mới cho từng lời gọi.

    Class này KHÔNG an toàn khi nhiều luồng gọi song song nói chung — việc
    tuần tự hoá request vẫn là trách nhiệm của SessionPool. Chỉ riêng CSRF
    token được khoá bảo vệ nội bộ (self._token_lock) để nhiều luồng dùng
    chung một session không cùng fetch token trùng nhau.
    """

    def __init__(self, system: System,
                 transport: httpx.BaseTransport | None = None):
        self.system = system
        self.base = base_url(system.url)
        if transport is None and system.rfc_sysnr:
            transport = RfcTransport(system)
        elif transport is None and system.saprouter:
            transport = router_transport(system.saprouter, verify_option(system))
        self._client = httpx.Client(
            base_url=self.base,
            auth=httpx.BasicAuth(system.username, system.password),
            verify=verify_option(system),
            timeout=_build_timeout(system),
            transport=transport,
            # KHÔNG tự đi theo redirect: SAP trả 302 cho một PUT sẽ bị httpx
            # hạ cấp thành GET và mất body -> ghi hỏng nhưng vẫn báo 200. Để
            # 3xx nổi lên thành lỗi thật. Redirect cũng làm rò X-CSRF-Token
            # sang host khác (vd. một reverse proxy chuyển tới trang SSO).
            follow_redirects=False,
        )
        self._token = ""
        self._token_lock = threading.Lock()
        # Qua RFC, SAP không kiểm CSRF (đã đăng nhập bằng RFC logon) và cũng
        # không trả token: hỏi token trước mỗi lệnh ghi chỉ tốn một vòng, và
        # vì request hỏi token là stateless nên nó còn reset mất lock (đo trên
        # NetWeaver 7.58).
        self._csrf = not isinstance(transport, RfcTransport)

    # --- CSRF ---

    def _fetch_token(self, action: str = "", stateful: bool = False) -> str:
        """Lấy token CSRF mới từ DISCOVERY. LUÔN gọi khi đang giữ
        self._token_lock — tự nó không khoá, để tránh khoá lồng.

        Mang cùng session type với request đang chờ token: một GET stateless
        kết thúc stateful session, nên làm mới token giữa lock và PUT sẽ làm
        mất lock."""
        try:
            resp = self._client.get(
                DISCOVERY,
                params=self._params(None),
                headers={"X-CSRF-Token": "fetch",
                         "Accept": "application/atomsvc+xml",
                         "X-sap-adt-sessiontype":
                             "stateful" if stateful else "stateless"})
        except httpx.HTTPError as e:
            raise AdtError(
                0, "", f"could not fetch CSRF token from {DISCOVERY}: {e}",
                self.system.name, action) from e
        self._token = resp.headers.get("x-csrf-token", "")
        return self._token

    def _token_or_fetch(self, action: str = "", stateful: bool = False) -> str:
        with self._token_lock:
            return self._token or self._fetch_token(action, stateful)

    @staticmethod
    def _csrf_rejected(resp: httpx.Response) -> bool:
        return (resp.status_code == 403
                and resp.headers.get("x-csrf-token", "").lower() == "required")

    # --- request ---

    def _params(self, extra: dict | None) -> dict:
        params = {"sap-client": self.system.client,
                  "sap-language": self.system.language}
        if extra:
            params.update({k: v for k, v in extra.items() if v is not None})
        return params

    def _headers(self, accept: str, content_type: str | None,
                 stateful: bool, token: str | None) -> dict:
        headers = {"Accept": accept,
                   "X-sap-adt-sessiontype": "stateful" if stateful else "stateless"}
        if content_type:
            headers["Content-Type"] = content_type
        if token:
            headers["X-CSRF-Token"] = token
        return headers

    def request(self, method: str, path: str, *, accept: str = "*/*",
                body: str | bytes | None = None,
                content_type: str | None = None, stateful: bool = False,
                params: dict | None = None, action: str = "",
                check: bool = True,
                timeout: float | None = None,
                headers: dict | None = None,
                bare: bool = False) -> httpx.Response:
        """Gửi một request ADT. Ném AdtError khi lỗi (trừ khi check=False).

        headers: thêm vào (và đè lên) header ADT, cho RunHttp gọi service
        ngoài ADT với token CSRF của chính service đó.
        bare: không có query string, client và language đi bằng header. Vài
        handler hỏng khi có query bất kỳ (proposal của quick fix dump với
        NULL reference, ghi nhận trong ADT-MCP)."""
        needs_token = self._csrf and method.upper() not in ("GET", "HEAD")
        token = self._token_or_fetch(action, stateful) if needs_token else None
        content = body.encode("utf-8") if isinstance(body, str) else body

        def send(tok):
            kwargs = {"timeout": timeout} if timeout is not None else {}
            head = self._headers(accept, content_type, stateful, tok)
            if bare:
                head.update({"sap-client": self.system.client,
                             "sap-language": self.system.language})
            return self._client.request(
                method, path, params=None if bare else self._params(params),
                headers={**head, **(headers or {})},
                content=content, **kwargs)

        try:
            resp = send(token)
            if needs_token and self._csrf_rejected(resp):
                with self._token_lock:
                    self._token = ""
                    fresh = self._fetch_token(action, stateful)
                resp = send(fresh)
        except httpx.HTTPError as e:
            raise AdtError(0, "", str(e), self.system.name, action) from e

        if check:
            raise_for(resp.status_code, resp.content, self.system.name, action)
        return resp

    def get(self, path: str, **kw) -> httpx.Response:
        return self.request("GET", path, **kw)

    def post(self, path: str, **kw) -> httpx.Response:
        kw.setdefault("accept", "application/xml")
        return self.request("POST", path, **kw)

    def put(self, path: str, **kw) -> httpx.Response:
        kw.setdefault("stateful", True)
        return self.request("PUT", path, **kw)

    def delete(self, path: str, **kw) -> httpx.Response:
        return self.request("DELETE", path, **kw)

    def close(self) -> None:
        self._client.close()
