from ..adt import ddicwrite
from ._registry import ToolContext, call


def register(mcp, ctx: ToolContext, tool) -> None:
    @tool("WriteDomain")
    def write_domain(system: str, name: str, description: str, data_type: str,
                     length: int, decimals: int = 0,
                     fixed_values: dict[str, str] | None = None,
                     lowercase: bool = False, package: str | None = None,
                     transport: str | None = None) -> str:
        """Create or update a DDIC domain, then activate it.

        data_type is a DDIC type such as CHAR, NUMC, DEC, INT4, DATS.
        fixed_values maps value -> text, e.g. {"A": "Active", "I": "Inactive"}.
        package is required when the domain does not exist yet. An update
        replaces the whole definition: settings not covered here (conversion
        exit, value table) are cleared.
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
        """Create or update a DDIC data element, then activate it.

        Give either domain or a predefined data_type with length (e.g. CHAR 30).
        labels sets the field labels: keys short (max 10), medium (20),
        long (40), heading (55); missing labels default to the description.
        package is required when the data element does not exist yet. An
        update replaces the whole definition: search help and parameter ID
        are cleared.
        Example: WriteDataElement("DEV", "ZDE_STATUS", "Status",
        domain="ZDO_STATUS", labels={"short": "Status"}, package="$TMP")
        """
        return call(ctx, system, lambda s: ddicwrite.write_data_element(
            s, name, description, domain, data_type, length, decimals, labels,
            package, transport))
