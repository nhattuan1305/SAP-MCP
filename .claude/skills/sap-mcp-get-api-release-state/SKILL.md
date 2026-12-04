---
name: sap-mcp-get-api-release-state
description: Returns the release contracts of one repository object (C0 extend, C1 use in ABAP Cloud and key user apps, C2 remote API, C3, C4) with their state (RELEASED, DEPRECATED, NOT_RELEASED, NOT_TO_BE_RELEASED), the released successors, the object's ABAP language version and a plain clean-core verdict. Use when writing or reviewing ABAP Cloud or clean-core code (S/4HANA Private Cloud, tier 1 extensions), when the user asks "is MARA released", "can I use this class in ABAP Cloud", "what replaces this deprecated API", or before choosing between a table and a CDS view. Prefer `RunATC` with an ABAP Cloud check variant to check every usage in a whole object at once. Tool `GetApiReleaseState` of the SAP-MCP server.
---

# GetApiReleaseState

Reads the API state that Eclipse shows on an object's "API State" tab and
says what it means for clean-core code.

**Access:** read-only · **Mode:** focused · **Group:** none

## When to use

- Before using a table, CDS view, class, interface or function module in
  ABAP for Cloud Development: only C1 `RELEASED` objects visible in ABAP
  Cloud compile there.
- Finding the released replacement of a classic object (`MARA` →
  `I_PRODUCT`) or of a deprecated API.
- Checking whether a CDS view is released for extension (C0), e.g. for
  custom fields.

## When not to use

- Checking all usages inside one object or package → `RunATC` with an
  ABAP Cloud variant.
- Reading the object's code or columns → `GetSource`, `GetTableStructure`.

## Call

```
GetApiReleaseState(system, object_type='', name='', parent=None, uri='')
```

- `object_type` + `name`: e.g. `TABL`/`MARA`, `DDLS`/`I_PRODUCT`,
  `CLAS`/`CL_SALV_TABLE`, `FUNC`/`BAPI_USER_GET_DETAIL`.
- `uri`: instead of type and name, the uri in [ ] from `SearchObject`
  (works for every object type ADT knows, e.g. a data element).
- `parent`: function group of a `FUNC`; empty = looked up.

## Example

```
GetApiReleaseState("DEV", "TABL", "MARA")
  API release state of TABL MARA (ABAP language version: standard)

    C0  NOT_RELEASED               extend (stable extension points, ...)
    C1  NOT_TO_BE_RELEASED         use system-internally (ABAP Cloud, key user apps)
        successor: DDLS I_PRODUCT  [/sap/bc/adt/ddic/ddl/sources/i_product]

  Not released for use (C1): ABAP for Cloud Development cannot use it; ...
  Successor: DDLS I_PRODUCT
```

## Gotchas

- Only the contracts the object type supports are listed; a missing C2
  means the type cannot be a remote API, not that the call failed.
- `DEPRECATED` still compiles but ATC reports it: move to the successor.
- C1 `RELEASED` without "visible in: ABAP Cloud" is for key user apps only.
- The verdict reads only the release state. Authorizations and the
  package's own language version still apply.

## Related

`RunATC`, `SearchObject`, `GetTableStructure`, `FindReferences`.
