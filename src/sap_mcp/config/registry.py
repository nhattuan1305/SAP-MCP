"""Danh mục hệ SAP, lưu bền vào một file JSON."""
import json
import logging
import os
import re
import tempfile
import threading
from dataclasses import MISSING, dataclass, field, fields
from urllib.parse import urlsplit

from ..transport.saprouter import parse_route

log = logging.getLogger(__name__)

# HTTPS port of SAP instance 00 (443<NN>); used when only a host is given.
DEFAULT_PORT = 44300


def normalize_url(value: str) -> str:
    """'10.0.0.5' -> 'https://10.0.0.5:44300'; '10.0.0.5:44301' keeps the port;
    a full URL is kept as is."""
    v = (value or "").strip().rstrip("/")
    if "://" in v:
        return v
    try:
        parts = urlsplit("//" + v)
        port = parts.port
    except ValueError:
        parts, port = None, None
    if not v or parts is None or not parts.hostname or parts.path:
        raise ValueError(f"invalid application server {value!r}: "
                         "use an IP or host name, e.g. 10.0.0.5 or 10.0.0.5:44301")
    return f"https://{v}" if port else f"https://{v}:{DEFAULT_PORT}"


@dataclass
class System:
    name: str
    url: str
    client: str = "100"
    language: str = "EN"
    username: str = ""
    password: str = field(default="", repr=False)
    verify_ssl: bool = True
    ca_bundle: str | None = None
    # Route string như SAP Logon, vd /H/192.0.2.10/S/3299; url vẫn là IP nội bộ.
    saprouter: str = ""
    # Có rfc_sysnr thì gọi ADT qua RFC (gateway 33NN, như Eclipse ADT) thay
    # cho HTTP; host lấy từ url. rfc_library là đường dẫn sapnwrfc.dll.
    rfc_sysnr: str = ""
    rfc_library: str = ""
    timeout: float = 30.0
    allow_write: bool = False
    write_packages: list[str] | None = None
    write_objects: list[str] | None = None
    require_transport: bool = True
    # Separate from allow_write: a delete cannot be undone from the tool, so a
    # system that lets the agent write code does not let it delete by default.
    allow_delete: bool = False
    # Tách khỏi allow_write: RunClass thực thi ABAP tuỳ ý. Nó không ghi source
    # nên allow_write không chạm tới, nhưng code chạy được có thể xoá dữ liệu,
    # gọi RFC, gửi mail — hậu quả lớn hơn một lần ghi rất nhiều.
    allow_debug: bool = False
    # Bao lâu bạn được phép dừng ở một breakpoint. Code đang dừng giữ luôn
    # request HTTP đã chạy nó, nên `timeout` thường (30s) sẽ cắt ngang giữa
    # phiên debug: xem xong vài biến là mất kết quả lần chạy. Chỉ áp dụng khi
    # đang debug — không thì một report treo sẽ ôm work process của SAP hàng
    # giờ mà không ai biết.
    debug_timeout: float = 1800.0
    # Mặc định cho DebuggerListen khi agent không nói rõ. Phải rộng hơn nhịp
    # làm việc của agent: listener hết giờ trước lúc code chạy thì breakpoint
    # không nổ, và triệu chứng chỉ là "không thấy gì cả".
    debug_listen_seconds: int = 300

    @classmethod
    def from_dict(cls, name: str, d: dict) -> "System":
        if "url" not in d:
            raise ValueError(f"system {name!r} is missing the required field 'url'")
        kwargs = {"name": name, "url": normalize_url(d["url"])}
        for key, default in _DEFAULTS.items():
            kwargs[key] = d.get(key, default)
        # Ép kiểu số: web admin gửi mọi thứ dưới dạng chuỗi, và một timeout là
        # chuỗi sẽ chỉ nổ tận trong httpx, ở một chỗ chẳng liên quan gì.
        kwargs["timeout"] = float(kwargs["timeout"])
        kwargs["debug_timeout"] = float(kwargs["debug_timeout"])
        kwargs["debug_listen_seconds"] = int(kwargs["debug_listen_seconds"])
        kwargs["saprouter"] = (kwargs["saprouter"] or "").strip()
        if kwargs["saprouter"]:
            parse_route(kwargs["saprouter"])  # sai cú pháp thì báo lúc lưu, không phải lúc gọi
        kwargs["rfc_sysnr"] = str(kwargs["rfc_sysnr"] or "").strip()
        kwargs["rfc_library"] = (kwargs["rfc_library"] or "").strip()
        if kwargs["rfc_sysnr"]:
            if not re.fullmatch(r"\d\d", kwargs["rfc_sysnr"]):
                raise ValueError("rfc_sysnr must be a 2-digit instance number, e.g. 00")
            if not kwargs["rfc_library"]:
                raise ValueError("rfc_library (path to sapnwrfc.dll) is required for RFC")
        return cls(**kwargs)

    def to_dict(self) -> dict:
        """Chỉ giữ url + những trường khác giá trị mặc định (file gọn, dễ đọc)."""
        out = {"url": self.url}
        for f in fields(self):
            if f.name in ("name", "url"):
                continue
            value = getattr(self, f.name)
            if value != _DEFAULTS[f.name]:
                out[f.name] = value
        return out


# Một nguồn sự thật duy nhất cho các giá trị mặc định: lấy trực tiếp từ
# dataclass field defaults, thay vì khai báo tay một lần nữa (dễ lệch nhau).
_DEFAULTS = {f.name: f.default for f in fields(System)
             if f.default is not MISSING}


class SystemRegistry:
    def __init__(self, path: str):
        self._path = path
        self._systems: dict[str, System] = {}
        self._stamp: tuple[int, int] | None = None
        self._lock = threading.Lock()
        self._load()

    def _file_stamp(self) -> tuple[int, int] | None:
        try:
            st = os.stat(self._path)
        except FileNotFoundError:
            return None
        return st.st_mtime_ns, st.st_size

    def _reload_if_changed(self) -> None:
        """Pick up edits from another process (the plugin's web admin, a hand edit)."""
        if self._file_stamp() == self._stamp:
            return
        try:
            self._load()
        except (OSError, ValueError, TypeError) as e:
            # A half-saved hand edit: keep the last good systems until the file changes again.
            log.warning("Ignoring changed %s: %s", self._path, e)

    def _load(self) -> None:
        self._stamp = self._file_stamp()
        if self._stamp is None:
            self._systems = {}
            return
        try:
            with open(self._path, encoding="utf-8") as f:
                raw = json.load(f)
        except json.JSONDecodeError as e:
            raise ValueError(f"{self._path} is not valid JSON: {e}") from e
        self._systems = {n: System.from_dict(n, d) for n, d in raw.items()}

    def _save(self) -> None:
        raw = {s.name: s.to_dict() for s in self._systems.values()}
        directory = os.path.dirname(os.path.abspath(self._path))
        os.makedirs(directory, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=directory, prefix=".systems-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(raw, f, indent=2, ensure_ascii=False)
            os.replace(tmp, self._path)
            self._stamp = self._file_stamp()
        except BaseException:
            # đừng để lại file tạm khi ghi hỏng
            if os.path.exists(tmp):
                os.remove(tmp)
            raise

    def list(self) -> list[System]:
        with self._lock:
            self._reload_if_changed()
            return list(self._systems.values())

    def get(self, name: str) -> System:
        with self._lock:
            self._reload_if_changed()
            return self._systems[name]

    def upsert(self, system: System) -> None:
        with self._lock:
            self._reload_if_changed()  # don't overwrite systems another process just added
            self._systems[system.name] = system
            self._save()

    def delete(self, name: str) -> None:
        with self._lock:
            self._reload_if_changed()
            self._systems.pop(name, None)
            self._save()
