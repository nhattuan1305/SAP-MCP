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

from ..transport.errors import AdtError
from ..transport.session import AdtSession
from . import crud, source
from . import uri as uri_mod

CLASS_NAME = "ZCL_MCP_RUNNER"
ARGS_NAME = "ZMCP_RUNNER_ARGS"
PACKAGE = "$TMP"
VERSION = "sap-mcp-runner/13"

# Tiền tố của một dòng tham số trong ZMCP_RUNNER_ARGS. Là chú thích ABAP nên
# chương trình đó luôn hợp lệ cú pháp dù giá trị bên trong có gì đi nữa.
MARK = "*@MCP"

# Đầu ra được đánh dấu để bên Python tách bạch được ba trường hợp: có bảng,
# không có bảng, và lỗi. Không dựa vào việc đoán nội dung console.
OUT_TOKEN = "MCP-TOKEN"
OUT_ROWS = "MCP-ROWS"
OUT_NOALV = "MCP-NOALV"
OUT_ERROR = "MCP-ERROR"
OUT_SCREEN = "MCP-SCREEN"
OUT_OK = "MCP-OK"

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
    TYPES ty_wide TYPE c LENGTH 1023.

    DATA mv_token   TYPE string.
    DATA mv_report  TYPE c LENGTH 40.
    DATA mv_variant TYPE c LENGTH 14.
    DATA mv_max     TYPE i VALUE 100.
    DATA mt_sel     TYPE ty_sel.
    DATA mv_action  TYPE string VALUE 'REPORT'.
    DATA mv_prog    TYPE c LENGTH 40.
    DATA mv_dynnr   TYPE c LENGTH 4.
    DATA mv_corr    TYPE c LENGTH 20.
    DATA mv_payload TYPE string.
    DATA mv_replace TYPE c LENGTH 1.
    DATA mv_devc    TYPE c LENGTH 30.
    DATA mt_fcat    TYPE lvc_t_fcat.
    DATA mv_object  TYPE c LENGTH 20.
    DATA mv_subobj  TYPE c LENGTH 20.
    DATA mv_user    TYPE c LENGTH 12.
    DATA mv_from    TYPE d.
    DATA mv_to      TYPE d.
    DATA mv_lognum  TYPE c LENGTH 20.
    DATA mv_jobcnt  TYPE c LENGTH 8.
    DATA mv_probs   TYPE c LENGTH 1.
    DATA mv_cap     TYPE i VALUE 100.

    METHODS read_args.
    METHODS screen_read  IMPORTING io_out TYPE REF TO if_oo_adt_classrun_out.
    METHODS screen_insert IMPORTING io_out TYPE REF TO if_oo_adt_classrun_out.
    METHODS cua_read  IMPORTING io_out TYPE REF TO if_oo_adt_classrun_out.
    METHODS cua_write IMPORTING io_out TYPE REF TO if_oo_adt_classrun_out.
    METHODS sform_read  IMPORTING io_out TYPE REF TO if_oo_adt_classrun_out.
    METHODS sform_write IMPORTING io_out TYPE REF TO if_oo_adt_classrun_out.
    METHODS app_log IMPORTING io_out TYPE REF TO if_oo_adt_classrun_out.
    METHODS job_log IMPORTING io_out TYPE REF TO if_oo_adt_classrun_out.
    METHODS free_text RETURNING VALUE(rv) TYPE string.
    METHODS cell IMPORTING iv TYPE csequence RETURNING VALUE(rv) TYPE string.
    METHODS check_sel RETURNING VALUE(rv_error) TYPE string.
    METHODS check_target RETURNING VALUE(rv_error) TYPE string.
    METHODS run_target.
    METHODS write_noalv IMPORTING io_out TYPE REF TO if_oo_adt_classrun_out.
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
        CASE mv_action.
          WHEN 'SCREEN_READ'.
            screen_read( out ).
            RETURN.
          WHEN 'SCREEN_INSERT'.
            screen_insert( out ).
            RETURN.
          WHEN 'CUA_READ'.
            cua_read( out ).
            RETURN.
          WHEN 'CUA_WRITE'.
            cua_write( out ).
            RETURN.
          WHEN 'SFORM_READ'.
            sform_read( out ).
            RETURN.
          WHEN 'SFORM_WRITE'.
            sform_write( out ).
            RETURN.
          WHEN 'APPLOG'.
            app_log( out ).
            RETURN.
          WHEN 'JOBLOG'.
            job_log( out ).
            RETURN.
        ENDCASE.
        IF mv_report IS INITIAL.
          out->write( |@ERROR@ could not read parameters from { c_args }| ).
          RETURN.
        ENDIF.
        DATA(lv_bad) = check_target( ).
        IF lv_bad IS INITIAL.
          lv_bad = check_sel( ).
        ENDIF.
        IF lv_bad IS NOT INITIAL.
          out->write( |@ERROR@ { lv_bad }| ).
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
        " Field catalog mang tieu de cot that (set_long_text...), doc TRUOC
        " clear_all. Khong co thi chi tra ten ky thuat.
        TRY.
            mt_fcat = cl_salv_bs_runtime_info=>get_metadata( )-t_fcat.
          CATCH cx_salv_bs_sc_runtime_info.
            CLEAR mt_fcat.
        ENDTRY.
        cl_salv_bs_runtime_info=>clear_all( ).

        IF lr_data IS NOT BOUND.
          out->write( '@NOALV@' ).
          write_noalv( out ).
          RETURN.
        ENDIF.
        CALL FUNCTION 'LIST_FREE_MEMORY'.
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
        WHEN 'ACTION'.
          mv_action = lv_val.
        WHEN 'PROG'.
          mv_prog = lv_val.
        WHEN 'DYNNR'.
          mv_dynnr = lv_val.
        WHEN 'REPLACE'.
          mv_replace = lv_val.
        WHEN 'CORR'.
          mv_corr = lv_val.
        WHEN 'DEVC'.
          mv_devc = lv_val.
        WHEN 'OBJECT'.
          mv_object = lv_val.
        WHEN 'SUBOBJ'.
          mv_subobj = lv_val.
        WHEN 'USER'.
          mv_user = lv_val.
        WHEN 'FROM'.
          mv_from = lv_val.
        WHEN 'TO'.
          mv_to = lv_val.
        WHEN 'LOGNUM'.
          mv_lognum = lv_val.
        WHEN 'JOBCOUNT'.
          mv_jobcnt = lv_val.
        WHEN 'PROBLEMS'.
          mv_probs = lv_val.
        WHEN 'CAP'.
          mv_cap = lv_val.
        WHEN 'DATA'.
          " Base64 chunks: READ REPORT drops trailing blanks of a line, base64
          " has none, so the payload survives the round trip byte for byte.
          mv_payload = mv_payload && lv_val.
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

  METHOD check_sel.
    " SUBMIT bo qua IM LANG ten tham so khong co tren man hinh chon: report
    " chay voi gia tri rong va ra so sai ma trong van hop ly. Nen doi chieu
    " voi dinh nghia that, va lay KIND (P/S) tu do thay vi doan theo ten.
    DATA lt_info  TYPE STANDARD TABLE OF rsel_info WITH EMPTY KEY.
    DATA lv_known TYPE string.
    IF mt_sel IS INITIAL.
      RETURN.
    ENDIF.
    CALL FUNCTION 'RS_REPORTSELECTIONS_INFO'
      EXPORTING
        report              = mv_report
      TABLES
        field_info          = lt_info
      EXCEPTIONS
        no_selections       = 1
        report_not_existent = 2
        subroutine_pool     = 3
        OTHERS              = 4.
    IF sy-subrc = 1.
      rv_error = |{ mv_report } has no selection screen and accepts no parameters|.
      RETURN.
    ELSEIF sy-subrc <> 0.
      " Khong doc duoc dinh nghia: chay nhu truoc, khong chan.
      RETURN.
    ENDIF.
    DELETE lt_info WHERE kind <> 'P' AND kind <> 'S'.
    LOOP AT lt_info INTO DATA(ls_info).
      lv_known = |{ lv_known } { ls_info-name }({ ls_info-kind })|.
    ENDLOOP.
    LOOP AT mt_sel ASSIGNING FIELD-SYMBOL(<ls_sel>).
      READ TABLE lt_info INTO ls_info WITH KEY name = <ls_sel>-selname.
      IF sy-subrc <> 0.
        rv_error = |{ mv_report } has no parameter { <ls_sel>-selname }.|
                && | Selection screen has:{ lv_known }|.
        RETURN.
      ENDIF.
      <ls_sel>-kind = ls_info-kind.
    ENDLOOP.
  ENDMETHOD.

  METHOD screen_read.
    DATA ls_head  TYPE rpy_dyhead.
    DATA lt_cont  TYPE dycatt_tab.
    DATA lt_field TYPE dyfatc_tab.
    " DEFAULT KEY on purpose: RPY_DYNPRO_READ_NATIVE dumps on an EMPTY KEY table.
    DATA lt_flow  TYPE STANDARD TABLE OF rpy_dyflow WITH DEFAULT KEY.
    DATA lv_xml   TYPE xstring.
    CALL FUNCTION 'RPY_DYNPRO_READ'
      EXPORTING
        progname             = mv_prog
        dynnr                = mv_dynnr
      IMPORTING
        header               = ls_head
      TABLES
        containers           = lt_cont
        fields_to_containers = lt_field
        flow_logic           = lt_flow
      EXCEPTIONS
        cancelled            = 1
        not_found            = 2
        permission_error     = 3
        OTHERS               = 4.
    IF sy-subrc <> 0.
      io_out->write( |@ERROR@ RPY_DYNPRO_READ { mv_prog } { mv_dynnr }: |
                  && SWITCH string( sy-subrc WHEN 2 THEN 'NOT_FOUND'
                                             WHEN 3 THEN 'PERMISSION_ERROR'
                                             ELSE |subrc { sy-subrc }| ) ).
      RETURN.
    ENDIF.
    CALL TRANSFORMATION id SOURCE header = ls_head containers = lt_cont
                                  fields = lt_field flow = lt_flow
                           RESULT XML lv_xml.
    io_out->write( '@SCREEN@' ).
    io_out->write( cl_http_utility=>encode_x_base64( lv_xml ) ).
  ENDMETHOD.

  METHOD screen_insert.
    DATA ls_head  TYPE rpy_dyhead.
    DATA lt_cont  TYPE dycatt_tab.
    DATA lt_field TYPE dyfatc_tab.
    DATA lt_flow  TYPE STANDARD TABLE OF rpy_dyflow WITH DEFAULT KEY.
    DATA lv_msg   TYPE string.
    DATA(lv_xml) = cl_http_utility=>decode_x_base64( mv_payload ).
    CALL TRANSFORMATION id SOURCE XML lv_xml
                           RESULT header = ls_head containers = lt_cont
                                  fields = lt_field flow = lt_flow.
    CALL FUNCTION 'RPY_DYNPRO_INSERT'
      EXPORTING
        header                 = ls_head
        corrnum                = mv_corr
        " 'X' only when the caller asked to replace an existing screen.
        suppress_exist_checks  = mv_replace
      TABLES
        containers             = lt_cont
        fields_to_containers   = lt_field
        flow_logic             = lt_flow
      EXCEPTIONS
        cancelled              = 1
        already_exists         = 2
        program_not_exists     = 3
        not_executed           = 4
        missing_required_field = 5
        illegal_field_value    = 6
        field_not_allowed      = 7
        not_generated          = 8
        illegal_field_position = 9
        OTHERS                 = 10.
    IF sy-subrc = 0.
      io_out->write( '@OK@' ).
      RETURN.
    ENDIF.
    DATA(lv_subrc) = sy-subrc.
    IF sy-msgid IS NOT INITIAL.
      MESSAGE ID sy-msgid TYPE 'S' NUMBER sy-msgno
              WITH sy-msgv1 sy-msgv2 sy-msgv3 sy-msgv4 INTO lv_msg.
    ENDIF.
    IF lv_subrc = 8 AND mv_replace = 'X'.
      " Replacing: removing it would lose the screen altogether.
      lv_msg = lv_msg && ' (screen SAVED but not generated; fix it and overwrite again)'.
    ELSEIF lv_subrc = 8.
      " NOT_GENERATED still SAVES the screen; left there it blocks the
      " number (ALREADY_EXISTS on retry). Remove what this call just created.
      DATA lv_corr TYPE trkorr.
      lv_corr = mv_corr.
      CALL FUNCTION 'RS_SCRP_DELETE'
        EXPORTING
          dynnr           = ls_head-screen
          progname        = ls_head-program
          with_popup      = ' '
          suppress_checks = 'X'
        CHANGING
          corrnum         = lv_corr
        EXCEPTIONS
          OTHERS          = 1.
      lv_msg = lv_msg && COND string( WHEN sy-subrc = 0
                 THEN ' (faulty screen was removed; fix it and create it again)'
                 ELSE | (could NOT remove the faulty screen, subrc { sy-subrc })| ).
    ENDIF.
    io_out->write( |@ERROR@ RPY_DYNPRO_INSERT |
                && SWITCH string( lv_subrc WHEN 1 THEN 'CANCELLED'
                                           WHEN 2 THEN 'ALREADY_EXISTS'
                                           WHEN 3 THEN 'PROGRAM_NOT_EXISTS'
                                           WHEN 4 THEN 'NOT_EXECUTED'
                                           WHEN 5 THEN 'MISSING_REQUIRED_FIELD'
                                           WHEN 6 THEN 'ILLEGAL_FIELD_VALUE'
                                           WHEN 7 THEN 'FIELD_NOT_ALLOWED'
                                           WHEN 8 THEN 'NOT_GENERATED'
                                           WHEN 9 THEN 'ILLEGAL_FIELD_POSITION'
                                           ELSE 'OTHERS' )
                && |: { lv_msg }| ).
  ENDMETHOD.

  METHOD cua_read.
    " The whole GUI interface of a program (every status, function, menu,
    " key and title): RS_CUA_INTERNAL_WRITE only takes it whole, so the
    " server merges a new status into this and writes it all back.
    DATA ls_adm TYPE rsmpe_adm.
    DATA lt_sta TYPE STANDARD TABLE OF rsmpe_stat WITH DEFAULT KEY.
    DATA lt_fun TYPE STANDARD TABLE OF rsmpe_funt WITH DEFAULT KEY.
    DATA lt_men TYPE STANDARD TABLE OF rsmpe_men  WITH DEFAULT KEY.
    DATA lt_mtx TYPE STANDARD TABLE OF rsmpe_mnlt WITH DEFAULT KEY.
    DATA lt_act TYPE STANDARD TABLE OF rsmpe_act  WITH DEFAULT KEY.
    DATA lt_but TYPE STANDARD TABLE OF rsmpe_but  WITH DEFAULT KEY.
    DATA lt_pfk TYPE STANDARD TABLE OF rsmpe_pfk  WITH DEFAULT KEY.
    DATA lt_set TYPE STANDARD TABLE OF rsmpe_staf WITH DEFAULT KEY.
    DATA lt_doc TYPE STANDARD TABLE OF rsmpe_atrt WITH DEFAULT KEY.
    DATA lt_tit TYPE STANDARD TABLE OF rsmpe_titt WITH DEFAULT KEY.
    DATA lt_biv TYPE STANDARD TABLE OF rsmpe_buts WITH DEFAULT KEY.
    DATA lv_xml TYPE xstring.
    CALL FUNCTION 'RS_CUA_INTERNAL_FETCH'
      EXPORTING
        program         = mv_prog
        language        = sy-langu
      IMPORTING
        adm             = ls_adm
      TABLES
        sta             = lt_sta
        fun             = lt_fun
        men             = lt_men
        mtx             = lt_mtx
        act             = lt_act
        but             = lt_but
        pfk             = lt_pfk
        set             = lt_set
        doc             = lt_doc
        tit             = lt_tit
        biv             = lt_biv
      EXCEPTIONS
        not_found       = 1
        unknown_version = 2
        OTHERS          = 3.
    IF sy-subrc > 1.
      io_out->write( |@ERROR@ RS_CUA_INTERNAL_FETCH { mv_prog }: subrc { sy-subrc }| ).
      RETURN.
    ENDIF.
    CALL TRANSFORMATION id SOURCE adm = ls_adm sta = lt_sta fun = lt_fun
                                  men = lt_men mtx = lt_mtx act = lt_act
                                  but = lt_but pfk = lt_pfk set = lt_set
                                  doc = lt_doc tit = lt_tit biv = lt_biv
                           RESULT XML lv_xml.
    io_out->write( '@SCREEN@' ).
    io_out->write( cl_http_utility=>encode_x_base64( lv_xml ) ).
  ENDMETHOD.

  METHOD cua_write.
    DATA ls_adm TYPE rsmpe_adm.
    DATA lt_sta TYPE STANDARD TABLE OF rsmpe_stat WITH DEFAULT KEY.
    DATA lt_fun TYPE STANDARD TABLE OF rsmpe_funt WITH DEFAULT KEY.
    DATA lt_men TYPE STANDARD TABLE OF rsmpe_men  WITH DEFAULT KEY.
    DATA lt_mtx TYPE STANDARD TABLE OF rsmpe_mnlt WITH DEFAULT KEY.
    DATA lt_act TYPE STANDARD TABLE OF rsmpe_act  WITH DEFAULT KEY.
    DATA lt_but TYPE STANDARD TABLE OF rsmpe_but  WITH DEFAULT KEY.
    DATA lt_pfk TYPE STANDARD TABLE OF rsmpe_pfk  WITH DEFAULT KEY.
    DATA lt_set TYPE STANDARD TABLE OF rsmpe_staf WITH DEFAULT KEY.
    DATA lt_doc TYPE STANDARD TABLE OF rsmpe_atrt WITH DEFAULT KEY.
    DATA lt_tit TYPE STANDARD TABLE OF rsmpe_titt WITH DEFAULT KEY.
    DATA lt_biv TYPE STANDARD TABLE OF rsmpe_buts WITH DEFAULT KEY.
    DATA ls_tr  TYPE trkey.
    DATA(lv_xml) = cl_http_utility=>decode_x_base64( mv_payload ).
    CALL TRANSFORMATION id SOURCE XML lv_xml
                           RESULT adm = ls_adm sta = lt_sta fun = lt_fun
                                  men = lt_men mtx = lt_mtx act = lt_act
                                  but = lt_but pfk = lt_pfk set = lt_set
                                  doc = lt_doc tit = lt_tit biv = lt_biv.
    SELECT SINGLE devclass FROM tadir
      WHERE pgmid = 'R3TR' AND object = 'PROG' AND obj_name = @mv_prog
      INTO @ls_tr-devclass.
    ls_tr-obj_type = 'PROG'.
    ls_tr-obj_name = mv_prog.
    ls_tr-sub_type = 'CUAD'.
    ls_tr-sub_name = mv_prog.
    CALL FUNCTION 'RS_CUA_INTERNAL_WRITE'
      EXPORTING
        program      = mv_prog
        language     = sy-langu
        tr_key       = ls_tr
        adm          = ls_adm
      TABLES
        sta          = lt_sta
        fun          = lt_fun
        men          = lt_men
        mtx          = lt_mtx
        act          = lt_act
        but          = lt_but
        pfk          = lt_pfk
        set          = lt_set
        doc          = lt_doc
        tit          = lt_tit
        biv          = lt_biv
      EXCEPTIONS
        not_found    = 1
        invalid_data = 2
        OTHERS       = 3.
    IF sy-subrc = 0.
      io_out->write( '@OK@' ).
    ELSE.
      io_out->write( |@ERROR@ RS_CUA_INTERNAL_WRITE { mv_prog }: |
                  && SWITCH string( sy-subrc WHEN 1 THEN 'NOT_FOUND'
                                             WHEN 2 THEN 'INVALID_DATA'
                                             ELSE 'OTHERS' ) ).
    ENDIF.
  ENDMETHOD.

  METHOD sform_read.
    " FB_CONVERT_FORM_TO_XML is the SMARTFORMS download minus the file
    " dialog: the active version as the official upload/download XML.
    DATA lv_xml TYPE xstring.
    CALL FUNCTION 'FB_CONVERT_FORM_TO_XML'
      EXPORTING
        i_formname       = CONV string( mv_prog )
      IMPORTING
        e_xml            = lv_xml
      EXCEPTIONS
        no_name          = 1
        no_form          = 2
        no_active_source = 3
        conversion_error = 4
        illegal_formtype = 5
        generation_error = 6
        OTHERS           = 7.
    IF sy-subrc <> 0.
      io_out->write( |@ERROR@ FB_CONVERT_FORM_TO_XML { mv_prog }: |
                  && SWITCH string( sy-subrc WHEN 2 THEN 'NO_FORM'
                                             WHEN 3 THEN 'NO_ACTIVE_SOURCE'
                                             WHEN 4 THEN 'CONVERSION_ERROR'
                                             WHEN 5 THEN 'ILLEGAL_FORMTYPE'
                                             ELSE |subrc { sy-subrc }| ) ).
      RETURN.
    ENDIF.
    IF lv_xml IS INITIAL.
      " The FM leaves E_XML empty, with no exception, when SDIXML fails.
      io_out->write( |@ERROR@ FB_CONVERT_FORM_TO_XML { mv_prog }: empty XML| ).
      RETURN.
    ENDIF.
    io_out->write( '@SCREEN@' ).
    io_out->write( cl_http_utility=>encode_x_base64( lv_xml ) ).
  ENDMETHOD.

  METHOD sform_write.
    " Same steps as FB_UPLOAD_FORM + activate, without the file dialog and
    " with the transport chosen up front so no popup can appear.
    DATA lo_form  TYPE REF TO cl_ssf_fb_smart_form.
    DATA lo_new   TYPE REF TO cl_ssf_fb_smart_form.
    DATA lo_check TYPE REF TO cl_ssf_fb_check.
    DATA lx_check TYPE REF TO cx_ssf_fb_check.
    DATA lx_sf    TYPE REF TO cx_ssf_fb.
    DATA lv_name  TYPE tdsfname.
    DATA lv_devc  TYPE devclass.
    DATA lv_corr  TYPE trkorr.
    DATA lv_fm    TYPE rs38l_fnam.
    DATA lv_msg   TYPE string.
    DATA lv_err   TYPE string.
    DATA lv_warn  TYPE string.
    lv_name = mv_prog.
    lv_devc = mv_devc.
    lv_corr = mv_corr.

    SELECT SINGLE masterlang FROM stxfadm WHERE formname = @lv_name
      INTO @DATA(lv_master).
    DATA(lv_exists) = xsdbool( sy-subrc = 0 ).
    IF lv_exists = abap_true AND mv_replace <> 'X'.
      io_out->write( |@ERROR@ { lv_name } ALREADY_EXISTS| ).
      RETURN.
    ENDIF.

    DATA(lo_ixml)   = cl_ixml=>create( ).
    DATA(lo_stream) = lo_ixml->create_stream_factory( ).
    DATA(lo_doc)    = lo_ixml->create_document( ).
    DATA(lo_parser) = lo_ixml->create_parser(
      stream_factory = lo_stream
      istream        = lo_stream->create_istream_xstring(
                         cl_http_utility=>decode_x_base64( mv_payload ) )
      document       = lo_doc ).
    " Like SDIXML_XML_TO_DOM( is_normalizing = space ): keep text blanks.
    lo_parser->set_normalizing( abap_false ).
    IF lo_parser->parse( ) <> 0.
      DATA(lo_perr) = lo_parser->get_error( index = 0 ).
      io_out->write( |@ERROR@ invalid XML: |
                  && COND string( WHEN lo_perr IS BOUND
                                  THEN |line { lo_perr->get_line( ) }: { lo_perr->get_reason( ) }| ) ).
      RETURN.
    ENDIF.
    DATA(lo_root) = lo_doc->get_root_element( ).
    IF lo_root IS NOT BOUND OR lo_root->get_name( ) <> 'SMARTFORM'.
      io_out->write( '@ERROR@ XML is not a Smart Form (root must be sf:SMARTFORM)' ).
      RETURN.
    ENDIF.

    " Record the object in the caller's request first, with no dialog: the
    " enqueue and STORE below then find it there instead of asking.
    CALL FUNCTION 'RS_CORR_INSERT'
      EXPORTING
        object              = lv_name
        object_class        = 'SSFO'
        mode                = COND string( WHEN lv_exists = abap_false THEN 'I' )
        global_lock         = 'X'
        devclass            = lv_devc
        korrnum             = lv_corr
        master_language     = sy-langu
        suppress_dialog     = 'X'
      IMPORTING
        devclass            = lv_devc
        korrnum             = lv_corr
      EXCEPTIONS
        cancelled           = 1
        permission_failure  = 2
        unknown_objectclass = 3
        OTHERS              = 4.
    IF sy-subrc <> 0.
      IF sy-msgid IS NOT INITIAL.
        MESSAGE ID sy-msgid TYPE 'S' NUMBER sy-msgno
                WITH sy-msgv1 sy-msgv2 sy-msgv3 sy-msgv4 INTO lv_msg.
      ENDIF.
      io_out->write( |@ERROR@ RS_CORR_INSERT { lv_name } subrc { sy-subrc }: { lv_msg }| ).
      RETURN.
    ENDIF.

    CREATE OBJECT lo_form.
    TRY.
        lo_form->enqueue( mode            = COND #( WHEN lv_exists = abap_true
                                                    THEN `MODIFY` ELSE `INSERT` )
                          master_language = COND #( WHEN lv_exists = abap_false
                                                    THEN sy-langu )
                          formname        = lv_name ).
      CATCH cx_ssf_fb INTO lx_sf.
        io_out->write( |@ERROR@ ENQUEUE { lv_name }: { lx_sf->get_text( ) }|
                    && | { lx_sf->msgid } { lx_sf->msgno } { lx_sf->msgv1 }| ).
        RETURN.
    ENDTRY.
    " MODIFY leaves the master language empty, and xml_upload copies the
    " header from this object: keep the stored one, or the logon language.
    IF lo_form->header-masterlang IS INITIAL.
      lo_form->header-masterlang = COND #( WHEN lv_master IS NOT INITIAL
                                           THEN lv_master ELSE sy-langu ).
    ENDIF.

    TRY.
        CREATE OBJECT lo_new.
        lo_new->xml_init( ).
        lo_new->xml_upload( EXPORTING dom      = lo_root
                                      formname = lv_name
                                      language = sy-langu
                            CHANGING  sform    = lo_form ).

        " CHECK raises when its list is non-empty, warnings included; only
        " class E blocks activation.
        TRY.
            lo_new->check( EXPORTING global_check_flag = 'X'
                           CHANGING  check_object      = lo_check ).
          CATCH cx_ssf_fb_check INTO lx_check.
            LOOP AT lx_check->error_table INTO DATA(ls_err).
              DATA(lv_line) = |{ ls_err-class } { ls_err-name-iname }: { ls_err-msg }|
                           && COND string( WHEN ls_err-fieldname IS NOT INITIAL
                                           THEN | ({ ls_err-fieldname })| ).
              IF ls_err-class = 'E'.
                lv_err = lv_err && lv_line && cl_abap_char_utilities=>newline.
              ELSE.
                lv_warn = lv_warn && lv_line && cl_abap_char_utilities=>newline.
              ENDIF.
            ENDLOOP.
        ENDTRY.
        IF lv_err IS NOT INITIAL.
          lo_form->dequeue( formname = lv_name ).
          io_out->write( |@ERROR@ form has errors, nothing was saved:| ).
          io_out->write( lv_err && lv_warn ).
          RETURN.
        ENDIF.

        lo_new->header-lastuser = sy-uname.
        lo_new->header-lastdate = sy-datum.
        lo_new->header-lasttime = sy-uzeit.
        lo_new->store( im_formname = lv_name
                       im_language = sy-langu
                       im_active   = 'X' ).
        COMMIT WORK AND WAIT.
      CATCH cx_ssf_fb INTO lx_sf.
        ROLLBACK WORK.
        lo_form->dequeue( formname = lv_name ).
        io_out->write( |@ERROR@ saving { lv_name }: { lx_sf->get_text( ) }|
                    && | { lx_sf->msgid } { lx_sf->msgno } { lx_sf->msgv1 }| ).
        RETURN.
    ENDTRY.
    lo_form->dequeue( formname = lv_name ).

    CALL FUNCTION 'FB_GENERATE_FORM'
      EXPORTING
        i_formname       = lv_name
      EXCEPTIONS
        no_name          = 1
        no_form          = 2
        no_active_source = 3
        generation_error = 4
        illegal_formtype = 5
        OTHERS           = 6.
    IF sy-subrc <> 0.
      CLEAR lv_msg.
      IF sy-msgid IS NOT INITIAL.
        MESSAGE ID sy-msgid TYPE 'S' NUMBER sy-msgno
                WITH sy-msgv1 sy-msgv2 sy-msgv3 sy-msgv4 INTO lv_msg.
      ENDIF.
      io_out->write( |@ERROR@ { lv_name } SAVED (active) but generation failed |
                  && |subrc { sy-subrc }: { lv_msg }| ).
      RETURN.
    ENDIF.
    CALL FUNCTION 'SSF_FUNCTION_MODULE_NAME'
      EXPORTING
        formname           = lv_name
      IMPORTING
        fm_name            = lv_fm
      EXCEPTIONS
        no_form            = 1
        no_function_module = 2
        OTHERS             = 3.
    io_out->write( '@OK@' ).
    io_out->write( |FM { lv_fm }| ).
    io_out->write( |CORR { lv_corr }| ).
    IF lv_warn IS NOT INITIAL.
      io_out->write( lv_warn ).
    ENDIF.
  ENDMETHOD.

  METHOD free_text.
    " External id / job name travel as DATA: they may contain spaces.
    IF mv_payload IS NOT INITIAL.
      rv = cl_abap_codepage=>convert_from( cl_http_utility=>decode_x_base64( mv_payload ) ).
    ENDIF.
  ENDMETHOD.

  METHOD cell.
    rv = replace( val = iv sub = cl_abap_char_utilities=>horizontal_tab with = ` ` occ = 0 ).
    rv = replace( val = rv sub = cl_abap_char_utilities=>newline with = ` ` occ = 0 ).
    rv = replace( val = rv sub = substring( val = cl_abap_char_utilities=>cr_lf len = 1 )
                  with = ` ` occ = 0 ).
  ENDMETHOD.

  METHOD app_log.
    " Headers by Open SQL (newest first, UP TO mv_max), then messages of each
    " log via BAL_DB_LOAD one log at a time.
    DATA lr_obj  TYPE RANGE OF balhdr-object.
    DATA lr_sub  TYPE RANGE OF balhdr-subobject.
    DATA lr_ext  TYPE RANGE OF balhdr-extnumber.
    DATA lr_user TYPE RANGE OF balhdr-aluser.
    DATA lr_date TYPE RANGE OF balhdr-aldate.
    DATA lr_num  TYPE RANGE OF balhdr-lognumber.
    " Not balhdr_t: that one is sorted by lognumber and would undo ORDER BY.
    DATA lt_hdr  TYPE STANDARD TABLE OF balhdr WITH DEFAULT KEY.
    DATA lt_logh TYPE bal_t_logh.
    DATA lt_msgh TYPE bal_t_msgh.
    DATA ls_msg  TYPE bal_s_msg.
    DATA lv_txt  TYPE c LENGTH 512.
    DATA lt_out  TYPE string_table.
    DATA lv_n    TYPE i.
    DATA(lv_ext) = free_text( ).
    IF mv_object IS NOT INITIAL.
      APPEND VALUE #( sign = 'I' option = COND #( WHEN mv_object CA '*' THEN 'CP' ELSE 'EQ' )
                      low = mv_object ) TO lr_obj.
    ENDIF.
    IF mv_subobj IS NOT INITIAL.
      APPEND VALUE #( sign = 'I' option = COND #( WHEN mv_subobj CA '*' THEN 'CP' ELSE 'EQ' )
                      low = mv_subobj ) TO lr_sub.
    ENDIF.
    IF lv_ext IS NOT INITIAL.
      APPEND VALUE #( sign = 'I' option = COND #( WHEN lv_ext CA '*' THEN 'CP' ELSE 'EQ' )
                      low = lv_ext ) TO lr_ext.
    ENDIF.
    IF mv_user IS NOT INITIAL.
      APPEND VALUE #( sign = 'I' option = COND #( WHEN mv_user CA '*' THEN 'CP' ELSE 'EQ' )
                      low = mv_user ) TO lr_user.
    ENDIF.
    IF mv_from IS NOT INITIAL OR mv_to IS NOT INITIAL.
      APPEND VALUE #( sign = 'I' option = 'BT' low = mv_from
                      high = COND #( WHEN mv_to IS INITIAL THEN '99991231' ELSE mv_to ) )
             TO lr_date.
    ENDIF.
    IF mv_lognum IS NOT INITIAL.
      APPEND VALUE #( sign = 'I' option = 'EQ' low = mv_lognum ) TO lr_num.
    ENDIF.
    DATA(lv_cond) = COND string(
      WHEN mv_probs = 'X'
      THEN `( msg_cnt_e > '000000' OR msg_cnt_a > '000000' OR msg_cnt_w > '000000' )`
      ELSE `lognumber <> ' '` ).
    SELECT * FROM balhdr
      WHERE object IN @lr_obj AND subobject IN @lr_sub AND extnumber IN @lr_ext
        AND aluser IN @lr_user AND aldate IN @lr_date AND lognumber IN @lr_num
        AND (lv_cond)
      ORDER BY aldate DESCENDING, altime DESCENDING, lognumber DESCENDING
      INTO TABLE @lt_hdr
      UP TO @mv_max ROWS.
    io_out->write( '@OK@' ).
    LOOP AT lt_hdr INTO DATA(ls_hdr).
      CLEAR: lt_logh, lt_msgh, lt_out, lv_n.
      CALL FUNCTION 'BAL_DB_LOAD'
        EXPORTING
          i_t_log_header = VALUE balhdr_t( ( ls_hdr ) )
        IMPORTING
          e_t_log_handle = lt_logh
          e_t_msg_handle = lt_msgh
        EXCEPTIONS
          OTHERS         = 1.
      IF sy-subrc <> 0.
        APPEND |ERR\\tBAL_DB_LOAD failed, subrc { sy-subrc }| TO lt_out.
      ENDIF.
      LOOP AT lt_msgh INTO DATA(ls_mh).
        CLEAR: ls_msg, lv_txt.
        CALL FUNCTION 'BAL_LOG_MSG_READ'
          EXPORTING
            i_s_msg_handle = ls_mh
          IMPORTING
            e_s_msg        = ls_msg
            e_txt_msg      = lv_txt
          EXCEPTIONS
            OTHERS         = 1.
        IF sy-subrc <> 0 OR ( mv_probs = 'X' AND ls_msg-msgty NA 'EAXW' ).
          CONTINUE.
        ENDIF.
        lv_n = lv_n + 1.
        IF lv_n <= mv_cap.
          APPEND |MSG\\t{ ls_msg-msgty }\\t{ ls_msg-msgid }\\t{ ls_msg-msgno }\\t{ cell( lv_txt ) }|
                 TO lt_out.
        ENDIF.
      ENDLOOP.
      io_out->write( |LOG\\t{ ls_hdr-lognumber }\\t{ ls_hdr-object }\\t{ ls_hdr-subobject }|
                  && |\\t{ cell( ls_hdr-extnumber ) }\\t{ ls_hdr-aldate }\\t{ ls_hdr-altime }|
                  && |\\t{ ls_hdr-aluser }\\t{ ls_hdr-altcode }\\t{ ls_hdr-alprog }|
                  && |\\t{ ls_hdr-msg_cnt_al }\\t{ ls_hdr-msg_cnt_e }\\t{ ls_hdr-msg_cnt_w }|
                  && |\\t{ lv_n }| ).
      LOOP AT lt_out INTO DATA(lv_out).
        io_out->write( lv_out ).
      ENDLOOP.
      LOOP AT lt_logh INTO DATA(lv_logh).
        CALL FUNCTION 'BAL_LOG_REFRESH'
          EXPORTING
            i_log_handle = lv_logh
          EXCEPTIONS
            OTHERS       = 1.
      ENDLOOP.
    ENDLOOP.
  ENDMETHOD.

  METHOD job_log.
    " Newest first: started jobs by start time; not yet started ones last.
    DATA lr_name  TYPE RANGE OF tbtco-jobname.
    DATA lr_count TYPE RANGE OF tbtco-jobcount.
    DATA lr_user  TYPE RANGE OF tbtco-sdluname.
    DATA lt_log   TYPE STANDARD TABLE OF tbtc5 WITH DEFAULT KEY.
    DATA(lv_name) = free_text( ).
    IF lv_name IS INITIAL.
      io_out->write( '@ERROR@ job name is missing' ).
      RETURN.
    ENDIF.
    APPEND VALUE #( sign = 'I' option = COND #( WHEN lv_name CA '*' THEN 'CP' ELSE 'EQ' )
                    low = lv_name ) TO lr_name.
    IF mv_jobcnt IS NOT INITIAL.
      APPEND VALUE #( sign = 'I' option = 'EQ' low = mv_jobcnt ) TO lr_count.
    ENDIF.
    IF mv_user IS NOT INITIAL.
      APPEND VALUE #( sign = 'I' option = COND #( WHEN mv_user CA '*' THEN 'CP' ELSE 'EQ' )
                      low = mv_user ) TO lr_user.
    ENDIF.
    SELECT jobname, jobcount, status, strtdate, strttime, enddate, endtime, sdluname,
           sdlstrtdt, sdlstrttm
      FROM tbtco
      WHERE jobname IN @lr_name AND jobcount IN @lr_count AND sdluname IN @lr_user
      ORDER BY strtdate DESCENDING, strttime DESCENDING,
               sdlstrtdt DESCENDING, sdlstrttm DESCENDING
      INTO TABLE @DATA(lt_job)
      UP TO @mv_max ROWS.
    io_out->write( '@OK@' ).
    LOOP AT lt_job INTO DATA(ls_job).
      io_out->write( |JOB\\t{ ls_job-jobname }\\t{ ls_job-jobcount }\\t{ ls_job-status }|
                  && |\\t{ ls_job-strtdate }\\t{ ls_job-strttime }\\t{ ls_job-enddate }|
                  && |\\t{ ls_job-endtime }\\t{ ls_job-sdluname }\\t{ ls_job-sdlstrtdt }|
                  && |\\t{ ls_job-sdlstrttm }| ).
    ENDLOOP.
    READ TABLE lt_job INTO ls_job INDEX 1.
    IF sy-subrc <> 0.
      RETURN.
    ENDIF.
    CALL FUNCTION 'BP_JOBLOG_READ'
      EXPORTING
        jobname               = ls_job-jobname
        jobcount              = ls_job-jobcount
      TABLES
        joblogtbl             = lt_log
      EXCEPTIONS
        cant_read_joblog      = 1
        jobcount_missing      = 2
        joblog_does_not_exist = 3
        joblog_is_empty       = 4
        joblog_name_missing   = 5
        jobname_missing       = 6
        job_does_not_exist    = 7
        OTHERS                = 8.
    IF sy-subrc <> 0.
      io_out->write( |LOGERR\\t{ ls_job-jobname }\\t{ ls_job-jobcount }\\t|
                  && SWITCH string( sy-subrc WHEN 1 THEN 'CANT_READ_JOBLOG'
                                             WHEN 3 THEN 'JOBLOG_DOES_NOT_EXIST'
                                             WHEN 4 THEN 'JOBLOG_IS_EMPTY'
                                             WHEN 7 THEN 'JOB_DOES_NOT_EXIST'
                                             ELSE |subrc { sy-subrc }| ) ).
      RETURN.
    ENDIF.
    io_out->write( |LOG\\t{ ls_job-jobname }\\t{ ls_job-jobcount }\\t{ lines( lt_log ) }| ).
    " Keep the last mv_cap lines: the end of a job log says why it stopped.
    DATA(lv_first) = nmax( val1 = 1 val2 = lines( lt_log ) - mv_cap + 1 ).
    LOOP AT lt_log INTO DATA(ls_log) FROM lv_first.
      io_out->write( |LINE\\t{ ls_log-enterdate }\\t{ ls_log-entertime }\\t{ ls_log-msgtype }|
                  && |\\t{ ls_log-msgid }\\t{ ls_log-msgno }\\t{ cell( ls_log-text ) }| ).
    ENDLOOP.
  ENDMETHOD.

  METHOD check_target.
    " SUBMIT of a missing program or variant is an uncatchable dump (HTTP 500).
    DATA lv_rc TYPE sy-subrc.
    SELECT SINGLE subc FROM trdir WHERE name = @mv_report INTO @DATA(lv_subc).
    IF sy-subrc <> 0.
      rv_error = |report { mv_report } does not exist|.
      RETURN.
    ENDIF.
    IF lv_subc <> '1'.
      rv_error = |{ mv_report } is not an executable report (program type { lv_subc })|.
      RETURN.
    ENDIF.
    IF mv_variant IS INITIAL.
      RETURN.
    ENDIF.
    CALL FUNCTION 'RS_VARIANT_EXISTS'
      EXPORTING
        report  = mv_report
        variant = mv_variant
      IMPORTING
        r_c     = lv_rc
      EXCEPTIONS
        OTHERS  = 1.
    IF sy-subrc = 0 AND lv_rc = 0.
      RETURN.
    ENDIF.
    SELECT variant FROM varid WHERE report = @mv_report
      ORDER BY variant INTO TABLE @DATA(lt_var) UP TO 30 ROWS.
    rv_error = |variant { mv_variant } does not exist for report { mv_report }.|.
    IF lt_var IS INITIAL.
      rv_error = rv_error && | The report has no variants in this client.|.
    ELSE.
      rv_error = rv_error && | Existing variants:|.
      LOOP AT lt_var INTO DATA(ls_var).
        rv_error = |{ rv_error } { ls_var-variant }|.
      ENDLOOP.
    ENDIF.
  ENDMETHOD.

  METHOD run_target.
    " LIST TO MEMORY: a classic WRITE list would otherwise try to send screen
    " SAPMSSY0 0120 and dump in this external session.
    IF mv_variant IS NOT INITIAL.
      SUBMIT (mv_report) USING SELECTION-SET mv_variant
             EXPORTING LIST TO MEMORY AND RETURN.
    ELSEIF mt_sel IS NOT INITIAL.
      SUBMIT (mv_report) WITH SELECTION-TABLE mt_sel
             EXPORTING LIST TO MEMORY AND RETURN.
    ELSE.
      SUBMIT (mv_report) EXPORTING LIST TO MEMORY AND RETURN.
    ENDIF.
  ENDMETHOD.

  METHOD write_noalv.
    DATA lt_list TYPE STANDARD TABLE OF abaplist WITH DEFAULT KEY.
    DATA lt_txt  TYPE STANDARD TABLE OF ty_wide WITH DEFAULT KEY.
    CALL FUNCTION 'LIST_FROM_MEMORY'
      TABLES
        listobject = lt_list
      EXCEPTIONS
        not_found  = 1
        OTHERS     = 2.
    IF sy-subrc = 0.
      CALL FUNCTION 'LIST_TO_ASCI'
        TABLES
          listasci           = lt_txt
          listobject         = lt_list
        EXCEPTIONS
          empty_list         = 1
          list_index_invalid = 2
          OTHERS             = 3.
    ENDIF.
    CALL FUNCTION 'LIST_FREE_MEMORY'.
    IF lt_txt IS INITIAL.
      RETURN.
    ENDIF.
    io_out->write( |LIST\\t{ lines( lt_txt ) }| ).
    LOOP AT lt_txt INTO DATA(lv_txt) FROM 1 TO mv_max.
      io_out->write( cell( lv_txt ) ).
    ENDLOOP.
  ENDMETHOD.

  METHOD write_table.
    DATA lv_n     TYPE i.
    DATA lv_line  TYPE string.
    DATA lv_first TYPE abap_bool.
    DATA lv_col   TYPE string.
    DATA ls_fcat  TYPE lvc_s_fcat.
    FIELD-SYMBOLS <lt_alv> TYPE ANY TABLE.
    FIELD-SYMBOLS <ls_row> TYPE any.
    FIELD-SYMBOLS <lv_fld> TYPE any.

    ASSIGN ir_data->* TO <lt_alv>.
    DATA(lo_tab) = CAST cl_abap_tabledescr(
                     cl_abap_typedescr=>describe_by_data_ref( ir_data ) ).
    DATA(lo_str) = CAST cl_abap_structdescr( lo_tab->get_table_line_type( ) ).

    io_out->write( |@ROWS@ { lines( <lt_alv> ) }| ).

    lv_first = abap_true.
    " Moi o tieu de: TEN, hoac 'TEN tieu de' (ten khong bao gio co dau cach).
    LOOP AT lo_str->components INTO DATA(ls_comp).
      lv_col = ls_comp-name.
      CLEAR ls_fcat.
      READ TABLE mt_fcat INTO ls_fcat WITH KEY fieldname = ls_comp-name.
      IF ls_fcat-coltext IS INITIAL.
        ls_fcat-coltext = COND #( WHEN ls_fcat-scrtext_l IS NOT INITIAL THEN ls_fcat-scrtext_l
                                  WHEN ls_fcat-scrtext_m IS NOT INITIAL THEN ls_fcat-scrtext_m
                                  WHEN ls_fcat-scrtext_s IS NOT INITIAL THEN ls_fcat-scrtext_s
                                  ELSE ls_fcat-reptext ).
      ENDIF.
      IF ls_fcat-coltext IS NOT INITIAL.
        lv_col = |{ lv_col } { ls_fcat-coltext }|.
      ENDIF.
      IF lv_first = abap_true.
        lv_line  = lv_col.
        lv_first = abap_false.
      ELSE.
        lv_line = |{ lv_line }| && cl_abap_char_utilities=>horizontal_tab
                  && |{ lv_col }|.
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
                         ("@ERROR@", OUT_ERROR), ("@SCREEN@", OUT_SCREEN),
                         ("@OK@", OUT_OK)):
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
        raise ValueError(f"invalid parameter name: {name!r}")
    return ident


def _value(value, what: str) -> str:
    """Giá trị đi vào một dòng tham số. Không bao giờ thành mã ABAP.

    Chỉ hai thứ thật sự cấm: xuống dòng (đẻ ra một dòng tham số giả) và dài
    quá sức chứa của RSPARAMS. Dấu nháy, dấu cách, ký tự lạ đều vô hại vì
    chúng là dữ liệu chứ không phải cú pháp.
    """
    text = "" if value is None else str(value)
    if "\n" in text or "\r" in text:
        raise ValueError(f"{what} must not contain line breaks")
    if len(text) > VALUE_MAX:
        raise ValueError(
            f"{what} is {len(text)} characters long, more than RSPARAMS can "
            f"hold ({VALUE_MAX}); SAP would truncate it and filter incorrectly")
    return text


def build_args(token: str, report: str, parameters: dict | None = None,
               variant: str = "", max_rows: int = DEFAULT_MAX_ROWS) -> str:
    """Source của ZMCP_RUNNER_ARGS: chỉ chú thích, không một câu lệnh nào."""
    uri_mod.root_path("PROG", report)      # chặn tên bậy ngay từ đây
    name = report.strip().upper()
    if not re.fullmatch(r"[A-Z_/][A-Z0-9_/]{0,39}", name):
        raise ValueError(f"invalid report name: {report!r}")
    if not re.fullmatch(r"[0-9a-f]{4,32}", token):
        raise ValueError(f"invalid token: {token!r}")
    rows = max(1, min(int(max_rows), _MAX_ROWS_CAP))

    body = [f"{MARK} TOKEN {token}",
            f"{MARK} REPORT {name}",
            f"{MARK} MAX {rows}"]

    if variant.strip():
        # Từ chối thay vì bỏ im lặng: trả về dữ liệu lọc SAI mà không ai biết
        # là hỏng nặng hơn báo lỗi.
        if parameters:
            raise ValueError(
                "variant and parameters cannot be used together: the variant "
                "already holds the selection screen values; pass only one")
        var = variant.strip().upper()
        if not re.fullmatch(r"[A-Z0-9_/]{1,14}", var):
            raise ValueError(f"invalid variant name: {variant!r}")
        body.append(f"{MARK} VARIANT {var}")

    for raw_name, value in (parameters or {}).items():
        selname = _selname(raw_name)
        # Only a first guess: the runner class replaces it with the KIND from
        # the real selection screen (check_sel), and rejects unknown names.
        kind = "S" if selname.startswith("S_") else "P"
        if isinstance(value, (list, tuple)):
            low, high = (list(value) + ["", ""])[:2]
        else:
            low, high = value, ""
        # Same as the selection screen: '*' or '+' in a single value is a pattern.
        option = ("BT" if high else
                  "CP" if any(ch in str(low) for ch in "*+") else "EQ")
        body.append(f"{MARK} SEL {selname} {kind} I {option}")
        body.append(f"{MARK} LOW {_value(low, f'value of {selname}')}")
        body.append(f"{MARK} HIGH {_value(high, f'upper bound of {selname}')}")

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
                "error": f"unrecognized output from {CLASS_NAME}: "
                         f"{body[:200]}"}
    got = lines[0][len(OUT_TOKEN):].strip()
    if token and got != token:
        # Ghi tham số hỏng mà vẫn chạy tiếp thì report chạy với THAM SỐ CŨ, rồi
        # kết quả được gắn nhãn của lần hỏi mới. Sai lặng lẽ, phải chặn.
        return {**empty,
                "error": f"{CLASS_NAME} ran with the parameters of another run "
                         f"(token {got!r}, expected {token!r}); writing "
                         f"{ARGS_NAME} may have failed"}
    body = "\n".join(lines[1:]).strip()
    lines = body.splitlines()

    if body.startswith(OUT_ERROR):
        # Giải escape cả thông điệp lỗi: ngoại lệ ABAP có '&' sẽ tới agent
        # dưới dạng '&amp;' nếu bỏ sót, lệch với nhánh dữ liệu.
        return {**empty, "error": html.unescape(body[len(OUT_ERROR):].strip())}
    if body.startswith(OUT_NOALV):
        # No ALV: maybe a classic WRITE list (LIST header, then its lines).
        out = {**empty, "list": [], "list_total": 0}
        rest = lines[1:]
        if rest and rest[0].startswith("LIST\t"):
            try:
                out["list_total"] = int(rest[0][5:].strip())
            except ValueError:
                out["list_total"] = len(rest) - 1
            out["list"] = [html.unescape(ln) for ln in rest[1:]]
        return out
    if not body.startswith(OUT_ROWS):
        return {**empty,
                "error": f"unrecognized output from {CLASS_NAME}: "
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
                "error": f"{CLASS_NAME} returned an unreadable row count: "
                         f"{raw_total!r}"}

    # Header cells are 'NAME' or 'NAME heading': ABAP names have no spaces.
    heads = [html.unescape(c).partition(" ")
             for c in lines[1].split("\t")] if len(lines) > 1 else []
    rows = [[html.unescape(c) for c in ln.split("\t")] for ln in lines[2:]]
    return {"total": total, "columns": [h[0] for h in heads],
            "headings": [h[2] for h in heads], "rows": rows,
            "truncated": len(rows) < total, "error": ""}


def _must_succeed(outcome: str, what: str) -> None:
    """Ném nếu một lệnh ghi của lớp edit thất bại.

    edit.write_source TRẢ CHUỖI và không bao giờ ném. Bỏ qua giá trị trả về
    nghĩa là ghi hỏng vẫn đi tiếp và chạy với THAM SỐ CŨ còn nằm trên hệ, rồi
    gắn nhãn report mới lên kết quả.
    """
    if not (outcome or "").startswith("OK"):
        raise ValueError(f"{what} failed: {outcome}")


# In an HTTP session SAP drops I/S/W messages and turns E/A/X into a dump whose
# 500 page reads "... <text> (Message E 00 398) ...".
_ABORT = re.compile(r"Internal Server Error\s*(.*?)\s*\(Message ([AEX]) (\S+) (\d{1,3})\)")


def _message_abort(err: AdtError) -> dict | None:
    m = _ABORT.search(err.message or "") if err.status == 500 else None
    if not m:
        return None
    msg = {"type": m.group(2), "id": m.group(3), "number": m.group(4),
           "text": html.unescape(m.group(1))}
    return {"total": 0, "columns": [], "rows": [], "truncated": False,
            "message": msg,
            "error": (f"the report stopped with message {msg['type']} {msg['id']} "
                      f"{msg['number']}: {msg['text']}")}


# A report that builds its own screen or GUI control (CALL SCREEN with a custom
# container, CL_GUI_ALV_GRID) needs SAP GUI; this session has none, so the
# control constructor raises CNTL_ERROR and the run dumps (measured on 758).
_NEEDS_GUI = re.compile(r"CL_GUI_|CNTL_(SYSTEM_)?ERROR|DYNPRO_SEND_IN_BACKGROUND"
                        r"|DYNP_|SAPGUI|CALL_SCREEN")


def _dump_hint(session: AdtSession, err: AdtError) -> str:
    """Name the short dump behind a 500 and say what it means. Never raises.

    The 500 page (HTTP) and the RFC failure text both carry the dump's short
    text, which is also the title of the dump in the ST22 feed: match on that,
    not on time, because the feed's time stamps are not in one time zone.
    """
    from . import diagnostics

    text = " ".join((err.message or "").split())
    if err.status != 500 or not text:
        return ""
    try:
        rows = diagnostics.list_dumps(session, limit=20)["rows"]
    except Exception:  # noqa: BLE001 — a hint must not hide the real error
        return ""
    user = session.system.username.upper()
    hits = [r for r in rows if r["title"] and r["title"] in text]
    hits.sort(key=lambda r: user not in r["user"].upper())  # own dumps first
    if not hits:
        return ""
    dump = hits[0]
    hint = (f" Short dump {dump['error']} in {dump['program']}; read it with "
            f"GetDump(dump_id={dump['id']!r}).")
    if _NEEDS_GUI.search(" ".join((dump["error"], dump["program"],
                                   dump["title"]))):
        hint += (" The report opens its own screen or a GUI control (custom "
                 "container, ALV grid on a dynpro). RunReport runs without SAP "
                 "GUI, so such a report cannot run here: run it in SAP GUI, or "
                 "query its data with RunQuery.")
    return hint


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
                      f"installing {CLASS_NAME}")
    _must_succeed(edit.write_source(session, "PROG", ARGS_NAME, args,
                                    package=PACKAGE),
                  f"writing parameters to {ARGS_NAME}")
    requests = []
    if trace:
        # Giới hạn phép đo vào ĐÚNG report này. Yêu cầu trace không giới hạn
        # sẽ tóm chính lời gọi tạo ra nó, và trả về một bảng toàn ICFSERVICE
        # trông như thật — xem diagnostics.start_trace.
        from . import diagnostics
        requests = diagnostics.start_trace(session, report,
                                           object_type="report")["created"]
    try:
        try:
            result = parse_output(
                execute.run_class(session, CLASS_NAME, timeout=timeout), token)
        except AdtError as e:
            result = _message_abort(e)
            if result is None:
                hint = _dump_hint(session, e)
                if not hint:
                    raise
                raise AdtError(e.status, e.code, f"{e.message}.{hint}",
                               e.system, e.action) from e
    finally:
        # A used request stays listed on 758; drop ours, the trace is kept.
        for req in requests:
            try:
                diagnostics.delete_trace_request(session, req["id"])
            except Exception:  # noqa: BLE001 — cleanup must not hide the run
                pass
    result["report"] = report.upper()
    return result


DATA_CHUNK = 200


def build_action_args(token: str, action: str, values: dict[str, str],
                      payload: bytes = b"") -> str:
    """ZMCP_RUNNER_ARGS cho một ACTION khác REPORT (vd SCREEN_READ).

    payload đi dưới dạng base64 cắt thành dòng DATA: không dấu cách, không
    xuống dòng, nên READ REPORT trả lại đúng từng byte.
    """
    import base64
    if not re.fullmatch(r"[0-9a-f]{4,32}", token):
        raise ValueError(f"invalid token: {token!r}")
    body = [f"{MARK} TOKEN {token}", f"{MARK} ACTION {action}"]
    for key, value in values.items():
        text = _value(value, key)
        if " " in text:
            raise ValueError(f"{key} must not contain spaces: {text!r}")
        body.append(f"{MARK} {key} {text}")
    encoded = base64.b64encode(payload).decode("ascii")
    body += [f"{MARK} DATA {encoded[i:i + DATA_CHUNK]}"
             for i in range(0, len(encoded), DATA_CHUNK)]
    header = [f"REPORT {ARGS_NAME.lower()}.", "",
              "* Tham so cua lan chay hien tai, do SAP-MCP ghi truoc moi lan.",
              f"* Chi la chu thich. Doc boi {CLASS_NAME} bang READ REPORT.", ""]
    return "\n".join(header + body) + "\n"


def run_action(session: AdtSession, action: str, values: dict[str, str],
               payload: bytes = b"", timeout: float | None = None) -> str:
    """Chạy một ACTION của class trung gian; trả phần output sau token.

    Ném ValueError với thông điệp của SAP khi class báo @ERROR@.
    """
    from . import edit, execute

    token = uuid.uuid4().hex[:16]
    args = build_action_args(token, action, values, payload)
    if needs_install(session):
        _must_succeed(edit.write_source(session, "CLAS", CLASS_NAME,
                                        template(), package=PACKAGE),
                      f"installing {CLASS_NAME}")
    _must_succeed(edit.write_source(session, "PROG", ARGS_NAME, args,
                                    package=PACKAGE),
                  f"writing parameters to {ARGS_NAME}")
    lines = (execute.run_class(session, CLASS_NAME, timeout=timeout)
             or "").strip().splitlines()
    if not lines or not lines[0].startswith(OUT_TOKEN):
        raise ValueError(f"unrecognized output from {CLASS_NAME}: "
                         f"{' '.join(lines)[:200]}")
    got = lines[0][len(OUT_TOKEN):].strip()
    if got != token:
        raise ValueError(f"{CLASS_NAME} ran with the parameters of another run "
                         f"(token {got!r}, expected {token!r})")
    body = "\n".join(lines[1:]).strip()
    if body.startswith(OUT_ERROR):
        raise ValueError(html.unescape(body[len(OUT_ERROR):].strip()))
    return body
