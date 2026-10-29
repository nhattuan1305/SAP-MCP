# src/sap_mcp/adt/runner.py
"""Chạy report ABAP có selection-screen, qua một class trung gian trên SAP.

Vì sao cần class trung gian: ADT REST không có endpoint chạy report. Chỉ có
/oo/classrun, vốn đòi class implement IF_OO_ADT_CLASSRUN. Nên ta SUBMIT report
từ bên trong một class như vậy.

Vì sao vẫn phải ghi vào SAP mỗi lần: IF_OO_ADT_CLASSRUN~MAIN( out ) chỉ nhận
đúng một tham số. Không query param, không body. Kênh truyền tham số duy nhất
mà ADT REST mở ra là source của một object. vibing-steampunk né được chuyện này
bằng một WebSocket APC, nhưng cái đó phải cấu hình tay bằng SAPC + SICF.

Nhưng object bị ghi KHÔNG PHẢI là class. Class ZCL_MCP_RUNNER hoàn toàn tổng
quát và không bao giờ bị sửa: nó đọc tham số lúc chạy bằng READ REPORT từ
chương trình ZMCP_RUNNER_ARGS — một file chỉ gồm dòng chú thích. Hệ quả quan
trọng nhất là về an toàn: **không có thứ gì do agent cung cấp trở thành mã ABAP
nữa**. Tên report, tên tham số, giá trị lọc — tất cả là DỮ LIỆU, đi qua
SUBMIT (biến) và bảng RSPARAMS dựng lúc chạy.

Lợi ích kèm theo: report chạy trong phiên EXTERNAL nên external breakpoint mới
bắt được nó — phiên dialog của SE38 thì không.
"""
import html
import re
import uuid

from ..transport.session import AdtSession
from . import crud, source
from . import uri as uri_mod

CLASS_NAME = "ZCL_MCP_RUNNER"
ARGS_NAME = "ZMCP_RUNNER_ARGS"
PACKAGE = "$TMP"
VERSION = "sap-mcp-runner/2"

# Tiền tố của một dòng tham số trong ZMCP_RUNNER_ARGS. Là chú thích ABAP nên
# chương trình đó luôn hợp lệ cú pháp dù giá trị bên trong có gì đi nữa.
MARK = "*@MCP"

# Đầu ra được đánh dấu để bên Python tách bạch được ba trường hợp: có bảng,
# không có bảng, và lỗi. Không dựa vào việc đoán nội dung console.
OUT_TOKEN = "MCP-TOKEN"
OUT_ROWS = "MCP-ROWS"
OUT_NOALV = "MCP-NOALV"
OUT_ERROR = "MCP-ERROR"

# Template dùng .replace(), KHÔNG dùng .format(): ABAP đầy dấu ngoặc nhọn của
# chuỗi template |{ ... }|, mà format() bắt phải nhân đôi từng dấu — thiếu một
# dấu là KeyError, hoặc tệ hơn, sinh ABAP sai cú pháp.
_TEMPLATE = """CLASS zcl_mcp_runner DEFINITION PUBLIC FINAL CREATE PUBLIC.
  PUBLIC SECTION.
    INTERFACES if_oo_adt_classrun.
    CONSTANTS c_version TYPE string      VALUE '@VERSION@'.
    " Class nay TONG QUAT va KHONG BAO GIO bi server sua. Tham so cua tung lan
    " chay nam trong @ARGS@ -- mot chuong trinh chi gom dong chu thich, doc
    " luc chay bang READ REPORT. Dung sua tay ca hai.
    CONSTANTS c_args    TYPE c LENGTH 40 VALUE '@ARGS@'.
    CONSTANTS c_mark    TYPE c LENGTH 5  VALUE '@MARK@'.
  PRIVATE SECTION.
    TYPES ty_line TYPE c LENGTH 255.
    TYPES ty_src  TYPE STANDARD TABLE OF ty_line WITH EMPTY KEY.
    TYPES ty_sel  TYPE STANDARD TABLE OF rsparams WITH EMPTY KEY.

    DATA mv_token   TYPE string.
    DATA mv_report  TYPE c LENGTH 40.
    DATA mv_variant TYPE c LENGTH 14.
    DATA mv_max     TYPE i VALUE 100.
    DATA mt_sel     TYPE ty_sel.

    METHODS read_args.
    METHODS run_target.
    METHODS write_table IMPORTING io_out  TYPE REF TO if_oo_adt_classrun_out
                                  ir_data TYPE REF TO data.
ENDCLASS.

CLASS zcl_mcp_runner IMPLEMENTATION.

  METHOD if_oo_adt_classrun~main.
    DATA lr_data TYPE REF TO data.
    TRY.
        read_args( ).
        " Token ra TRUOC moi thu: server doi chieu no de biet chac lan chay
        " nay dung dung tham so vua ghi, khong phai tham so cu con sot lai.
        out->write( |@TOKEN@ { mv_token }| ).
        IF mv_report IS INITIAL.
          out->write( |@ERROR@ khong doc duoc tham so tu { c_args }| ).
          RETURN.
        ENDIF.

        " Chan ALV hien thi nhung van giu bang du lieu: report ket thuc bang
        " ALV se dump trong phien external neu khong chan.
        cl_salv_bs_runtime_info=>set( display  = abap_false
                                      metadata = abap_true
                                      data     = abap_true ).
        run_target( ).
        TRY.
            cl_salv_bs_runtime_info=>get_data_ref( IMPORTING r_data = lr_data ).
          CATCH cx_salv_bs_sc_runtime_info.
            CLEAR lr_data.
        ENDTRY.
        cl_salv_bs_runtime_info=>clear_all( ).

        IF lr_data IS NOT BOUND.
          out->write( '@NOALV@' ).
          RETURN.
        ENDIF.
        write_table( io_out = out ir_data = lr_data ).

      CATCH cx_root INTO DATA(lx_err).
        cl_salv_bs_runtime_info=>clear_all( ).
        out->write( |@ERROR@ { lx_err->get_text( ) }| ).
    ENDTRY.
  ENDMETHOD.

  METHOD read_args.
    DATA lt_src TYPE ty_src.
    DATA lv_key TYPE string.
    DATA lv_val TYPE string.
    DATA lv_a   TYPE string.
    DATA lv_b   TYPE string.
    DATA lv_c   TYPE string.
    DATA lv_d   TYPE string.

    READ REPORT c_args INTO lt_src.
    IF sy-subrc <> 0.
      RETURN.
    ENDIF.

    LOOP AT lt_src INTO DATA(lv_raw).
      DATA(lv_line) = CONV string( lv_raw ).
      IF strlen( lv_line ) < 7 OR lv_line(5) <> c_mark.
        CONTINUE.
      ENDIF.
      SPLIT substring( val = lv_line off = 6 ) AT space INTO lv_key lv_val.
      CASE lv_key.
        WHEN 'TOKEN'.
          mv_token = lv_val.
        WHEN 'REPORT'.
          mv_report = lv_val.
        WHEN 'VARIANT'.
          mv_variant = lv_val.
        WHEN 'MAX'.
          mv_max = lv_val.
        WHEN 'SEL'.
          SPLIT lv_val AT space INTO lv_a lv_b lv_c lv_d.
          APPEND VALUE #( selname = lv_a kind   = lv_b
                          sign    = lv_c option = lv_d ) TO mt_sel.
        WHEN 'LOW' OR 'HIGH'.
          " Gia tri di kem dong SEL ngay truoc no. Tach ra dong rieng de gia
          " tri co the chua dau cach ma khong lam lech cac truong khac.
          IF lines( mt_sel ) > 0.
            READ TABLE mt_sel INDEX lines( mt_sel )
                 ASSIGNING FIELD-SYMBOL(<ls_sel>).
            IF lv_key = 'LOW'.
              <ls_sel>-low = lv_val.
            ELSE.
              <ls_sel>-high = lv_val.
            ENDIF.
          ENDIF.
        WHEN OTHERS.
          " Khoa la: bo qua, de ban server moi con chay duoc voi class cu.
      ENDCASE.
    ENDLOOP.
  ENDMETHOD.

  METHOD run_target.
    IF mv_variant IS NOT INITIAL.
      SUBMIT (mv_report) USING SELECTION-SET mv_variant AND RETURN.
    ELSEIF mt_sel IS NOT INITIAL.
      SUBMIT (mv_report) WITH SELECTION-TABLE mt_sel AND RETURN.
    ELSE.
      SUBMIT (mv_report) AND RETURN.
    ENDIF.
  ENDMETHOD.

  METHOD write_table.
    DATA lv_n     TYPE i.
    DATA lv_line  TYPE string.
    DATA lv_first TYPE abap_bool.
    FIELD-SYMBOLS <lt_alv> TYPE ANY TABLE.
    FIELD-SYMBOLS <ls_row> TYPE any.
    FIELD-SYMBOLS <lv_fld> TYPE any.

    ASSIGN ir_data->* TO <lt_alv>.
    DATA(lo_tab) = CAST cl_abap_tabledescr(
                     cl_abap_typedescr=>describe_by_data_ref( ir_data ) ).
    DATA(lo_str) = CAST cl_abap_structdescr( lo_tab->get_table_line_type( ) ).

    io_out->write( |@ROWS@ { lines( <lt_alv> ) }| ).

    lv_first = abap_true.
    LOOP AT lo_str->components INTO DATA(ls_comp).
      IF lv_first = abap_true.
        lv_line  = ls_comp-name.
        lv_first = abap_false.
      ELSE.
        lv_line = |{ lv_line }| && cl_abap_char_utilities=>horizontal_tab
                  && |{ ls_comp-name }|.
      ENDIF.
    ENDLOOP.
    io_out->write( lv_line ).

    LOOP AT <lt_alv> ASSIGNING <ls_row>.
      lv_n = lv_n + 1.
      IF lv_n > mv_max.
        EXIT.
      ENDIF.
      CLEAR lv_line.
      lv_first = abap_true.
      LOOP AT lo_str->components INTO ls_comp.
        ASSIGN COMPONENT ls_comp-name OF STRUCTURE <ls_row> TO <lv_fld>.
        IF lv_first = abap_true.
          lv_line  = |{ <lv_fld> }|.
          lv_first = abap_false.
        ELSE.
          lv_line = |{ lv_line }| && cl_abap_char_utilities=>horizontal_tab
                    && |{ <lv_fld> }|.
        ENDIF.
      ENDLOOP.
      io_out->write( lv_line ).
    ENDLOOP.
  ENDMETHOD.

ENDCLASS."""


def template() -> str:
    """Source đầy đủ của class trung gian. Không phụ thuộc lần chạy nào."""
    out = _TEMPLATE
    for token, value in (("@VERSION@", VERSION), ("@ARGS@", ARGS_NAME),
                         ("@MARK@", MARK), ("@TOKEN@", OUT_TOKEN),
                         ("@ROWS@", OUT_ROWS), ("@NOALV@", OUT_NOALV),
                         ("@ERROR@", OUT_ERROR)):
        out = out.replace(token, value)
    return out


def needs_install(session: AdtSession) -> bool:
    """True nếu class chưa có, hoặc có nhưng cũ hơn template.

    Kiểm cả phiên bản chứ không chỉ sự tồn tại: một class từ bản cũ sẽ chạy
    được nhưng trả sai định dạng, và cái đó im lặng chứ không báo lỗi.
    """
    if not crud.exists(session, "CLAS", CLASS_NAME):
        return True
    try:
        current = source.get_source(session, "CLAS", CLASS_NAME)
    except Exception:  # noqa: BLE001
        return True
    return VERSION not in current


_MAX_ROWS_CAP = 5000

# Phải khớp với `DATA mv_max TYPE i VALUE 100.` trong _TEMPLATE.
DEFAULT_MAX_ROWS = 100

# RSPARAMS-LOW và -HIGH là CHAR45. Dài hơn thì SAP cắt cụt trong im lặng, tức
# lọc sai mà không ai biết — từ chối còn hơn.
VALUE_MAX = 45


def _selname(name: str) -> str:
    ident = (name or "").strip().upper()
    if not re.fullmatch(r"[A-Z_][A-Z0-9_]{0,7}", ident):
        raise ValueError(f"tên tham số không hợp lệ: {name!r}")
    return ident


def _value(value, what: str) -> str:
    """Giá trị đi vào một dòng tham số. Không bao giờ thành mã ABAP.

    Chỉ hai thứ thật sự cấm: xuống dòng (đẻ ra một dòng tham số giả) và dài
    quá sức chứa của RSPARAMS. Dấu nháy, dấu cách, ký tự lạ đều vô hại vì
    chúng là dữ liệu chứ không phải cú pháp.
    """
    text = "" if value is None else str(value)
    if "\n" in text or "\r" in text:
        raise ValueError(f"{what} không được chứa ký tự xuống dòng")
    if len(text) > VALUE_MAX:
        raise ValueError(
            f"{what} dài {len(text)} ký tự, quá sức chứa của RSPARAMS "
            f"({VALUE_MAX}) — SAP sẽ cắt cụt và lọc sai")
    return text


def build_args(token: str, report: str, parameters: dict | None = None,
               variant: str = "", max_rows: int = DEFAULT_MAX_ROWS) -> str:
    """Source của ZMCP_RUNNER_ARGS: chỉ chú thích, không một câu lệnh nào."""
    uri_mod.root_path("PROG", report)      # chặn tên bậy ngay từ đây
    name = report.strip().upper()
    if not re.fullmatch(r"[A-Z_/][A-Z0-9_/]{0,39}", name):
        raise ValueError(f"tên report không hợp lệ: {report!r}")
    if not re.fullmatch(r"[0-9a-f]{4,32}", token):
        raise ValueError(f"token không hợp lệ: {token!r}")
    rows = max(1, min(int(max_rows), _MAX_ROWS_CAP))

    body = [f"{MARK} TOKEN {token}",
            f"{MARK} REPORT {name}",
            f"{MARK} MAX {rows}"]

    if variant.strip():
        # Từ chối thay vì bỏ im lặng: trả về dữ liệu lọc SAI mà không ai biết
        # là hỏng nặng hơn báo lỗi.
        if parameters:
            raise ValueError(
                "không truyền đồng thời variant và parameters — variant đã "
                "chứa sẵn giá trị màn hình chọn; bỏ một trong hai")
        var = variant.strip().upper()
        if not re.fullmatch(r"[A-Z0-9_/]{1,14}", var):
            raise ValueError(f"tên variant không hợp lệ: {variant!r}")
        body.append(f"{MARK} VARIANT {var}")

    for raw_name, value in (parameters or {}).items():
        selname = _selname(raw_name)
        # S_* là select-option (bảng RANGES), còn lại là PARAMETERS. vsp
        # hardcode 'P' cho mọi thứ nên select-option bị truyền sai kiểu.
        kind = "S" if selname.startswith("S_") else "P"
        if isinstance(value, (list, tuple)):
            low, high = (list(value) + ["", ""])[:2]
            option = "BT" if high else "EQ"
        else:
            low, high, option = value, "", "EQ"
        body.append(f"{MARK} SEL {selname} {kind} I {option}")
        body.append(f"{MARK} LOW {_value(low, f'giá trị của {selname}')}")
        body.append(f"{MARK} HIGH {_value(high, f'cận trên của {selname}')}")

    header = [f"REPORT {ARGS_NAME.lower()}.",
              "",
              "* Tham so cua lan chay hien tai, do SAP-MCP ghi truoc moi lan.",
              "* Chi la chu thich: chuong trinh nay khong lam gi ca. Doc boi",
              f"* {CLASS_NAME} bang READ REPORT. Dung sua tay.",
              ""]
    return "\n".join(header + body) + "\n"


def parse_output(text: str, token: str = "") -> dict:
    """Giải mã output có đánh dấu của ZCL_MCP_RUNNER."""
    body = (text or "").strip()
    empty = {"total": 0, "columns": [], "rows": [], "truncated": False,
             "error": ""}
    lines = body.splitlines()
    if not lines or not lines[0].startswith(OUT_TOKEN):
        # Không có mốc nào: class trên hệ không phải bản ta nghĩ. Báo ra chứ
        # không trả rỗng — im lặng ở đây là giấu một hệ sai cấu hình.
        return {**empty,
                "error": f"output không nhận dạng được từ {CLASS_NAME}: "
                         f"{body[:200]}"}
    got = lines[0][len(OUT_TOKEN):].strip()
    if token and got != token:
        # Ghi tham số hỏng mà vẫn chạy tiếp thì report chạy với THAM SỐ CŨ, rồi
        # kết quả được gắn nhãn của lần hỏi mới. Sai lặng lẽ, phải chặn.
        return {**empty,
                "error": f"{CLASS_NAME} chạy bằng tham số của lần khác "
                         f"(token {got!r}, cần {token!r}) — ghi {ARGS_NAME} "
                         f"có thể đã hỏng"}
    body = "\n".join(lines[1:]).strip()
    lines = body.splitlines()

    if body.startswith(OUT_ERROR):
        # Giải escape cả thông điệp lỗi: ngoại lệ ABAP có '&' sẽ tới agent
        # dưới dạng '&amp;' nếu bỏ sót, lệch với nhánh dữ liệu.
        return {**empty, "error": html.unescape(body[len(OUT_ERROR):].strip())}
    if body.startswith(OUT_NOALV):
        return empty
    if not body.startswith(OUT_ROWS):
        return {**empty,
                "error": f"output không nhận dạng được từ {CLASS_NAME}: "
                         f"{body[:200]}"}

    # Tách dòng và cột TRƯỚC, giải escape từng ô SAU. Làm ngược lại thì một ô
    # có nội dung thật là '&#9;' biến thành TAB và đẻ ra một cột thừa, '&#10;'
    # đẻ ra một dòng thừa — đúng họ lỗi mà mốc đầu ra sinh ra để diệt.
    raw_total = lines[0][len(OUT_ROWS):].strip()
    try:
        total = int(raw_total)
    except ValueError:
        total = -1
    if total < 0:
        # total=0 âm thầm khiến formatter báo "không có bảng ALV" dù vừa nhận
        # được dữ liệu. Sai số dòng là hệ sai, phải nói ra.
        return {**empty,
                "error": f"{CLASS_NAME} trả số dòng không đọc được: "
                         f"{raw_total!r}"}

    columns = [html.unescape(c) for c in lines[1].split("\t")] if len(lines) > 1 else []
    rows = [[html.unescape(c) for c in ln.split("\t")] for ln in lines[2:]]
    return {"total": total, "columns": columns, "rows": rows,
            "truncated": len(rows) < total, "error": ""}


def _must_succeed(outcome: str, what: str) -> None:
    """Ném nếu một lệnh ghi của lớp edit thất bại.

    edit.write_source TRẢ CHUỖI và không bao giờ ném. Bỏ qua giá trị trả về
    nghĩa là ghi hỏng vẫn đi tiếp và chạy với THAM SỐ CŨ còn nằm trên hệ, rồi
    gắn nhãn report mới lên kết quả.
    """
    if not (outcome or "").startswith("OK"):
        raise ValueError(f"{what} thất bại: {outcome}")


def run_report(session: AdtSession, report: str,
               parameters: dict | None = None, variant: str = "",
               max_rows: int = DEFAULT_MAX_ROWS,
               timeout: float | None = None, trace: bool = False) -> dict:
    """Ghi tham số của lần chạy này rồi gọi class trung gian.

    Class chỉ được cài một lần cho cả đời hệ; mỗi lần chạy chỉ ghi lại
    ZMCP_RUNNER_ARGS. Hai phiên chạy song song trên cùng một hệ vẫn đè tham số
    của nhau — token trong output là thứ phát hiện ra chuyện đó.

    timeout chỉ nới cho lời gọi CHẠY, không nới cho lệnh ghi: ghi treo là hệ
    có vấn đề, phải biết sớm; còn chạy treo có thể chỉ là đang dừng ở
    breakpoint và ta chủ động chờ.
    """
    from . import edit, execute

    token = uuid.uuid4().hex[:16]
    # Dựng (và kiểm tra) tham số TRƯỚC khi ghi bất cứ thứ gì lên hệ: tên report
    # bậy hay giá trị quá dài phải dừng ngay, không để lại rác.
    args = build_args(token, report, parameters, variant, max_rows)
    if needs_install(session):
        _must_succeed(edit.write_source(session, "CLAS", CLASS_NAME,
                                        template(), package=PACKAGE),
                      f"cài {CLASS_NAME}")
    _must_succeed(edit.write_source(session, "PROG", ARGS_NAME, args,
                                    package=PACKAGE),
                  f"ghi tham số vào {ARGS_NAME}")
    if trace:
        # Giới hạn phép đo vào ĐÚNG report này. Yêu cầu trace không giới hạn
        # sẽ tóm chính lời gọi tạo ra nó, và trả về một bảng toàn ICFSERVICE
        # trông như thật — xem diagnostics.start_trace.
        from . import diagnostics
        diagnostics.start_trace(session, report, object_type="report")
    result = parse_output(
        execute.run_class(session, CLASS_NAME, timeout=timeout), token)
    result["report"] = report.upper()
    return result
