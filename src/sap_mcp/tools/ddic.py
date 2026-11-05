from ..adt import ddicwrite
from ._registry import ToolContext, call


def register(mcp, ctx: ToolContext, tool) -> None:
    @tool("WriteDomain")
    def write_domain(system: str, name: str, description: str, data_type: str,
                     length: int, decimals: int = 0,
                     fixed_values: dict[str, str] | None = None,
                     lowercase: bool = False, package: str | None = None,
                     transport: str | None = None) -> str:
        """Create or update a DDIC domain (data type, length, decimals, fixed values), then activate it.

        Use for a new domain or to change a domain's type or fixed values.
        Prefer WriteDataElement for the data element that uses the domain.

        data_type: DDIC type such as CHAR, NUMC, DEC, INT4, DATS.
        fixed_values: value -> text, e.g. {"A": "Active", "I": "Inactive"}.
        package is required for a new domain; transport for a non-local
        package. An update replaces the whole definition: conversion exit and
        value table are cleared.
        Example: WriteDomain("DEV", "ZDO_STATUS", "Status", "CHAR", 1,
        fixed_values={"A": "Active"}, package="$TMP")
        """
        return call(ctx, system, lambda s: ddicwrite.write_domain(
            s, name, description, data_type, length, decimals, fixed_values,
            lowercase, package, transport))

    @tool("WriteDataElement")
    def write_data_element(system: str, name: str, description: str,
                           domain: str | None = None,
                           data_type: str | None = None,
                           length: int | None = None, decimals: int = 0,
                           labels: dict[str, str] | None = None,
                           package: str | None = None,
                           transport: str | None = None) -> str:
        """Create or update a DDIC data element (type from a domain or a predefined type, field labels), then activate it.

        Use for a new data element or to change its type or labels. Prefer
        WriteDomain for fixed values or a reusable technical type.

        Give either domain or a predefined data_type with length (e.g. CHAR 30).
        labels: keys short (max 10), medium (20), long (40), heading (55);
        missing labels default to the description. package is required for a
        new data element; transport for a non-local package. An update
        replaces the whole definition: search help and parameter ID are
        cleared.
        Example: WriteDataElement("DEV", "ZDE_STATUS", "Status",
        domain="ZDO_STATUS", labels={"short": "Status"}, package="$TMP")
        """
        return call(ctx, system, lambda s: ddicwrite.write_data_element(
            s, name, description, domain, data_type, length, decimals, labels,
            package, transport))

    @tool("WriteTableType")
    def write_table_type(system: str, name: str, description: str,
                         row_type: str | None = None,
                         data_type: str | None = None,
                         length: int | None = None, decimals: int = 0,
                         access: str = "standard",
                         key_fields: list[str] | None = None,
                         unique: bool = False, package: str | None = None,
                         transport: str | None = None) -> str:
        """Create or update a DDIC table type (row type, standard/sorted/hashed, primary key), then activate it.

        Use when a method, function module or structure needs a global table
        type. Give either row_type (a DDIC structure, table or data element)
        or a predefined data_type with length.

        access: standard | sorted | hashed. key_fields: key columns of the row
        type; empty = standard key. unique: sorted only (hashed is always
        unique, standard never). package is required for a new table type;
        transport for a non-local package. An update replaces the whole
        definition: secondary keys are cleared.
        Example: WriteTableType("DEV", "ZTT_DEMO", "Demo rows",
        row_type="ZDEMO_TABLE", access="sorted", key_fields=["ID"],
        unique=True, package="$TMP")
        """
        return call(ctx, system, lambda s: ddicwrite.write_table_type(
            s, name, description, row_type, data_type, length, decimals,
            access, key_fields, unique, package, transport))

    @tool("WriteLockObject")
    def write_lock_object(system: str, name: str, description: str,
                          table: str, parameters: list[str] | None = None,
                          lock_mode: str = "E", allow_rfc: bool = False,
                          package: str | None = None,
                          transport: str | None = None) -> str:
        """Create or update a lock object (EZ*/EY*) on one table, then activate it; SAP generates ENQUEUE_<name> and DEQUEUE_<name>.

        Use when code must lock rows of a custom table before changing them
        (SE11 lock object). Lock parameters are the table's key fields,
        read from the table.

        parameters: key fields the lock modules expose (default all keys).
        lock_mode: E write lock (default), S read lock, X exclusive not
        cumulative, O optimistic. package is required for a new lock object;
        transport for a non-local package. Only the primary table is
        supported; an update clears secondary tables.
        Example: WriteLockObject("DEV", "EZDEMO", "Lock demo rows",
        "ZDEMO_TABLE", package="$TMP")
        """
        return call(ctx, system, lambda s: ddicwrite.write_lock_object(
            s, name, description, table, parameters, lock_mode, allow_rfc,
            package, transport))
