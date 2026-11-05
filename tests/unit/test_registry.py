import json
import os
import pytest
from sap_mcp.config.registry import System, SystemRegistry, _DEFAULTS


def test_from_dict_applies_defaults():
    s = System.from_dict("DEV", {"url": "https://sap:44300"})
    assert s.name == "DEV"
    assert s.client == "100"
    assert s.language == "EN"
    assert s.verify_ssl is True
    assert s.allow_write is False
    assert s.require_transport is True
    assert s.timeout == 30.0


def test_to_dict_omits_defaults_and_name():
    s = System.from_dict("DEV", {"url": "https://sap:44300"})
    d = s.to_dict()
    assert d == {"url": "https://sap:44300"}


def test_to_dict_keeps_non_defaults():
    s = System.from_dict("DEV", {"url": "u", "allow_write": True,
                                 "write_packages": ["Z*"]})
    d = s.to_dict()
    assert d["allow_write"] is True
    assert d["write_packages"] == ["Z*"]


def test_registry_roundtrip(tmp_path):
    path = tmp_path / "systems.json"
    reg = SystemRegistry(str(path))
    reg.upsert(System.from_dict("DEV", {"url": "https://sap:44300"}))
    assert [s.name for s in reg.list()] == ["DEV"]

    reloaded = SystemRegistry(str(path))
    assert reloaded.get("DEV").url == "https://sap:44300"
    assert json.loads(path.read_text())["DEV"]["url"] == "https://sap:44300"


def test_registry_get_unknown_raises(tmp_path):
    reg = SystemRegistry(str(tmp_path / "s.json"))
    try:
        reg.get("NOPE")
        assert False, "phải raise KeyError"
    except KeyError:
        pass


def test_registry_delete(tmp_path):
    path = tmp_path / "systems.json"
    reg = SystemRegistry(str(path))
    reg.upsert(System.from_dict("DEV", {"url": "u"}))
    reg.delete("DEV")
    assert reg.list() == []
    assert json.loads(path.read_text()) == {}


def test_load_rejects_malformed_json(tmp_path):
    path = tmp_path / "systems.json"
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(ValueError) as exc_info:
        SystemRegistry(str(path))
    assert str(path) in str(exc_info.value)


def test_from_dict_requires_url():
    with pytest.raises(ValueError) as exc_info:
        System.from_dict("DEV", {})
    msg = str(exc_info.value)
    assert "DEV" in msg
    assert "url" in msg


def test_password_not_in_repr():
    s = System.from_dict("DEV", {"url": "u", "password": "SuperSecret123"})
    assert "SuperSecret123" not in repr(s)
    assert s.password == "SuperSecret123"


def test_defaults_match_dataclass_fields():
    assert "name" not in _DEFAULTS
    assert "url" not in _DEFAULTS
    assert _DEFAULTS["timeout"] == 30.0
    assert _DEFAULTS["allow_write"] is False


def test_unicode_round_trips(tmp_path):
    path = tmp_path / "systems.json"
    reg = SystemRegistry(str(path))
    reg.upsert(System.from_dict("DEV", {"url": "u",
                                        "write_packages": ["Z_ĐƠN_HÀNG*"]}))

    reloaded = SystemRegistry(str(path))
    assert reloaded.get("DEV").write_packages == ["Z_ĐƠN_HÀNG*"]
    assert "Z_ĐƠN_HÀNG*" in path.read_text(encoding="utf-8")


def test_save_leaves_no_temp_files(tmp_path):
    path = tmp_path / "systems.json"
    reg = SystemRegistry(str(path))
    reg.upsert(System.from_dict("DEV", {"url": "u"}))
    assert os.listdir(tmp_path) == ["systems.json"]


def test_failed_save_leaves_original_intact_and_no_temp_file(tmp_path, monkeypatch):
    path = tmp_path / "systems.json"
    reg = SystemRegistry(str(path))
    reg.upsert(System.from_dict("DEV", {"url": "u"}))
    original_bytes = path.read_bytes()

    def boom(*args, **kwargs):
        raise RuntimeError("ghi hỏng giữa chừng")

    monkeypatch.setattr("sap_mcp.config.registry.json.dump", boom)

    with pytest.raises(RuntimeError):
        reg.upsert(System.from_dict("QAS", {"url": "u2"}))

    assert path.read_bytes() == original_bytes
    leftover = [n for n in os.listdir(tmp_path) if n.startswith(".systems-")]
    assert leftover == []


def test_to_dict_from_dict_are_inverses():
    original = System.from_dict("DEV", {
        "url": "https://sap:44300",
        "client": "200",
        "allow_write": True,
        "write_packages": ["Z*"],
        "timeout": 60.0,
    })
    roundtripped = System.from_dict("DEV", original.to_dict())
    assert roundtripped == original


def test_allow_debug_defaults_to_false():
    """Fail-safe: quên cấu hình thì debugger phải tắt, không phải bật."""
    s = System.from_dict("DEV", {"url": "https://sap:44300"})
    assert s.allow_debug is False


def test_allow_delete_defaults_to_false_and_round_trips():
    """Deleting is opt-in per system, even where writing is allowed."""
    assert System.from_dict("DEV", {"url": "https://sap:44300",
                                    "allow_write": True}).allow_delete is False
    s = System.from_dict("DEV", {"url": "https://sap:44300", "allow_delete": True})
    assert s.allow_delete is True
    assert s.to_dict()["allow_delete"] is True


def test_allow_debug_round_trips():
    s = System.from_dict("DEV", {"url": "https://sap:44300", "allow_debug": True})
    assert s.allow_debug is True
    assert s.to_dict()["allow_debug"] is True


def test_allow_debug_omitted_when_default():
    s = System.from_dict("DEV", {"url": "https://sap:44300"})
    assert "allow_debug" not in s.to_dict()


def _write(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")


def test_picks_up_systems_another_process_added(tmp_path):
    p = tmp_path / "systems.json"
    reg = SystemRegistry(str(p))          # file does not exist yet
    assert reg.list() == []
    _write(p, {"DEV": {"url": "https://sap:44300"}})
    assert [s.name for s in reg.list()] == ["DEV"]
    _write(p, {"DEV": {"url": "https://sap:44300", "client": "200"}})
    assert reg.get("DEV").client == "200"


def test_broken_hand_edit_keeps_last_good_systems(tmp_path):
    p = tmp_path / "systems.json"
    _write(p, {"DEV": {"url": "u"}})
    reg = SystemRegistry(str(p))
    p.write_text("{ not json", encoding="utf-8")
    assert [s.name for s in reg.list()] == ["DEV"]
    _write(p, {"QAS": {"url": "q"}})      # fixed again: reload
    assert [s.name for s in reg.list()] == ["QAS"]


def test_upsert_keeps_systems_added_by_another_process(tmp_path):
    p = tmp_path / "systems.json"
    reg = SystemRegistry(str(p))
    _write(p, {"DEV": {"url": "u"}})
    reg.upsert(System.from_dict("QAS", {"url": "q"}))
    assert set(json.loads(p.read_text(encoding="utf-8"))) == {"DEV", "QAS"}


@pytest.mark.parametrize("given, url", [
    ("10.0.0.5", "https://10.0.0.5:44300"),
    (" 10.0.0.5 ", "https://10.0.0.5:44300"),
    ("sapdev.corp", "https://sapdev.corp:44300"),
    ("10.0.0.5:44301", "https://10.0.0.5:44301"),
    ("https://10.0.0.5:44300/", "https://10.0.0.5:44300"),
    ("http://10.0.0.5:8000", "http://10.0.0.5:8000"),
])
def test_application_server_becomes_url(given, url):
    from sap_mcp.config.registry import normalize_url
    assert normalize_url(given) == url
    assert System.from_dict("DEV", {"url": given}).url == url


@pytest.mark.parametrize("bad", ["", "10.0.0.5:abc", "10.0.0.5/sap"])
def test_invalid_application_server_is_rejected(bad):
    with pytest.raises(ValueError):
        System.from_dict("DEV", {"url": bad})
