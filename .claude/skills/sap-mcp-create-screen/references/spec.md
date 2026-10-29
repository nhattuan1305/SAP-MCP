# CreateScreen spec

Full shape of the `spec` argument. Every check below runs before anything
is sent to SAP; a failing check names the element and position.

## Top level

| Key | Meaning |
| --- | --- |
| `program` | Existing program that owns the screen (required). |
| `screen` | Screen number, 1–4 digits, e.g. `"0100"` (required). |
| `description` | Short text, max 60 chars. Default: the program name. |
| `lines`, `columns` | Screen size. Default 24 × 83; limits 1–200 × 1–255. |
| `type` | `"N"` normal (default), `"I"` subscreen, `"M"` popup. |
| `next_screen` | Default: the screen itself. |
| `okcode` | Name of the OK-code field, e.g. `"OK_CODE"` (20 chars). |
| `flow_logic` | Multi-line text as in SE51. Must contain both `PROCESS BEFORE OUTPUT` and `PROCESS AFTER INPUT`. Lines over 72 chars are wrapped for you. |
| `header` | Header as returned by `GetScreen(as_json=True)`; explicit keys above win. |

## elements

Common keys: `type`, `name`, `line`, `column`.

| `type` | Extra keys |
| --- | --- |
| `text` | `text` (required). |
| `input`, `output` | `length` (required), `format` (`CHAR` default, `NUMC`, `DATS`…), `dict: true` when the name is `TABLE-FIELD` in the DDIC, `required: true`. |
| `checkbox` | `text` (label right of the box), `fcode` (fires PAI on change). |
| `button` | `text` and/or `icon` (e.g. `"ICON_DISPLAY"`), `fcode` (required), `length` (minimum width), `exit_command: true` (function type E). |
| `dropdown` | `length` (required), `fcode` (fires PAI on pick), `visible_length`. Values come from `VRM_SET_VALUES` in PBO. |
| `icon` | `length` (default 4), `visible_length`. Icon set in PBO, e.g. `ICON_CREATE`. |
| `frame` | `length` ≥ 4, `height` ≥ 3, `text` = title. A frame may enclose other elements. |

## radio_groups

`{line, column, fcode?, name?, buttons: [{name, text}]}` with at least 2
buttons, stacked downward. Each button name is a CHAR1 variable in the
program.

## table_controls

`{name, line, column, length, height, title?, selection_field?,
columns: [{name, heading, length, format?, dict?, input?: true}]}`

- `height` ≥ 4; `length` must hold all columns (sum of column lengths + 1
  each, + 3).
- Program: `CONTROLS <tc> TYPE TABLEVIEW USING SCREEN <nr>`.
- Flow logic: `LOOP ... WITH CONTROL <tc>` in PBO and a `LOOP` in PAI.

## tabstrips

`{name, line, column, length, height, area?, tabs: [{name?, text, fcode}]}`

- `length` ≥ 10, `height` ≥ 5. `area` (default `<name>_SUB`) is the
  subscreen area placed inside; each tab shows a subscreen (type I).
- Flow logic: `CALL SUBSCREEN <area>` in PBO and PAI.

## subscreens

`{name, line, column, length, height}`. Flow logic must `CALL SUBSCREEN`
the area in PBO (`... INCLUDING sy-repid <screen number variable>`) and PAI.

## custom_controls

`{name, line, column, length, height}`: an empty frame for an OOP control,
e.g. `NEW cl_gui_custom_container( container_name = 'CC_ALV' )`.

## raw_containers / raw_fields

Rows with SAP's own attribute names (RPY_DYCATT / RPY_DYFATC), as returned
by `GetScreen(as_json=True)`. Every row needs `TYPE` and `NAME`; unknown
attribute names are rejected. Use these for element kinds the typed keys
above do not cover.

## Layout checks

- Every element must fit inside `lines` × `columns`.
- Elements must not overlap (frames excepted).
- Non-dictionary fields must be declared globally in the program or its
  includes (`DATA`, `PARAMETERS`, `TABLES`…); fields with `dict: true` are
  not checked.
