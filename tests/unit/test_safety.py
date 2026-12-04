import pytest
from sap_mcp.config.registry import System
from sap_mcp.config.safety import check_write
from sap_mcp.tools._registry import require_write


def sys_(**over) -> System:
    d = {"url": "u", "allow_write": True}
    d.update(over)
    return System.from_dict("DEV", d)


def test_blocks_when_allow_write_false():
    err = check_write(sys_(allow_write=False), "$TMP", "ZCL_A", None)
    assert err and "allow_write" in err


def test_blocks_sap_standard_namespace_even_when_allowed():
    err = check_write(sys_(write_packages=["*"]), "$TMP", "CL_GUI_ALV", None)
    assert err and "namespace" in err.lower()


@pytest.mark.parametrize("name", ["ZCL_A", "YCL_A", "$FOO", "/VNX/CL_A",
                                  "LZDEMOTOP", "LZDEMOF01", "SAPLZDEMO"])
def test_allows_customer_namespaces(name):
    assert check_write(sys_(), "$TMP", name, None) is None


@pytest.mark.parametrize("name", ["LSVIMTOP", "SAPLSVIM", "SAPZX", "LCL_A"])
def test_blocks_sap_function_group_includes(name):
    err = check_write(sys_(write_packages=["*"]), "$TMP", name, None)
    assert err and "namespace" in err.lower()


def test_blocks_package_outside_write_packages():
    err = check_write(sys_(write_packages=["ZFI*"]), "ZMM_CORE", "ZCL_A", None)
    assert err and "ZMM_CORE" in err


def test_default_write_packages_allow_z_y_and_tmp():
    # enforce_transport=False: bài test này chỉ nhắm vào tầng write_packages,
    # không phải tầng transport (ZFI_CORE không phải package local nên nếu
    # không tắt enforce_transport sẽ bị chặn ở tầng transport thay vì test
    # được đúng điều muốn kiểm tra).
    assert check_write(sys_(), "ZFI_CORE", "ZCL_A", None,
                       enforce_transport=False) is None
    assert check_write(sys_(), "$TMP", "ZCL_A", None) is None


def test_blocks_object_outside_write_objects():
    err = check_write(sys_(write_objects=["ZCL_FI_*"]), "$TMP", "ZCL_MM_X", None)
    assert err and "ZCL_MM_X" in err


def test_transport_enforced_by_default():
    """enforce_transport mặc định True: quên truyền transport phải bị chặn."""
    err = check_write(sys_(require_transport=True), "ZFI_CORE", "ZCL_A",
                      transport=None)
    assert err and "transport" in err.lower()


def test_caller_can_opt_out_of_transport_enforcement():
    assert check_write(sys_(require_transport=True), "ZFI_CORE", "ZCL_A",
                       transport=None, enforce_transport=False) is None


def test_missing_transport_is_reported():
    err = check_write(sys_(require_transport=True), "ZFI_CORE", "ZCL_A",
                      transport=None, enforce_transport=True)
    assert err and "transport" in err.lower()


def test_local_package_needs_no_transport():
    assert check_write(sys_(require_transport=True), "$TMP", "ZCL_A",
                       transport=None, enforce_transport=True) is None


def test_transport_supplied_passes():
    assert check_write(sys_(require_transport=True), "ZFI_CORE", "ZCL_A",
                       transport="DEVK900123", enforce_transport=True) is None


def test_empty_package_is_rejected():
    err = check_write(sys_(), "", "ZCL_A", None)
    assert err and "package" in err.lower()


@pytest.mark.parametrize("name", ["/SAPAPO/CL_X", "/1BCDWB/OBJ", "/ORACLE/CL_X"])
def test_blocks_sap_registered_namespace(name):
    err = check_write(sys_(write_packages=["*"]), "$TMP", name, None)
    assert err and "namespace" in err.lower()


def test_allows_customer_registered_namespace():
    assert check_write(sys_(write_packages=["*"]), "/VNX/PKG", "/VNX/CL_A",
                       transport="DEVK900123") is None


def test_namespace_check_is_case_insensitive():
    assert check_write(sys_(), "$tmp", "zcl_a", None) is None
    err = check_write(sys_(), "$tmp", "cl_gui_alv", None)
    assert err and "namespace" in err.lower()


@pytest.mark.parametrize("name", ["ZCL_A INJECT", "Z\nEVIL", "ZCL-A"])
def test_rejects_malformed_object_names(name):
    err = check_write(sys_(), "$TMP", name, None)
    assert err


def test_enforce_transport_respects_require_transport_false():
    assert check_write(sys_(require_transport=False), "ZFI_CORE", "ZCL_A",
                       transport=None, enforce_transport=True) is None


def test_write_disabled_message_is_shared():
    """require_write() (tools/_registry.py) và check_write() (config/safety.py)
    phải trả CÙNG một câu khi hệ tắt ghi — hai nơi không được lệch nhau."""
    system = sys_(allow_write=False)
    assert require_write(system) == check_write(system, "$TMP", "ZCL_A")


def test_debug_disabled_message_names_the_flag():
    from sap_mcp.config.safety import debug_disabled_message
    s = System.from_dict("DEV", {"url": "https://sap:44300"})
    msg = debug_disabled_message(s)
    assert msg.startswith("Error:")
    assert "allow_debug" in msg and "DEV" in msg


def test_gate_name_maps_customer_lock_objects_only():
    from sap_mcp.config.safety import gate_name
    assert gate_name("ENQU", "EZDEMO") == "ZDEMO"
    assert gate_name("ENQU", "ESFLIGHT") == "SFLIGHT"
    assert gate_name("PROG", "EZDEMO") == "EZDEMO"
