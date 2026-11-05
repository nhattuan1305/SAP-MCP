from ..adt import msgclass, textelements
from ._registry import ToolContext, call


def register(mcp, ctx: ToolContext, tool) -> None:
    @tool("WriteTextElements")
    def write_text_elements(system: str, name: str,
                            selections: dict[str, str] | None = None,
                            symbols: dict[str, str] | None = None,
                            object_type: str = "PROG",
                            transport: str | None = None) -> str:
        """Read or change the text elements of a program, class or function group: selection texts and text symbols (TEXT-001), as in SE38 > Goto > Text elements.

        Use when selection-screen labels or TEXT-xxx symbols are missing or
        wrong. Prefer WriteMessageClass for MESSAGE texts (SE91).
        Without selections and symbols: read-only, returns the current texts.
        With them: only the given keys change, then the text elements are
        activated and the new state is returned. Texts use the logon language
        of `system` (e.g. 'DEV:EN').

        selections: parameter/select-option name -> text (max 30 chars), e.g.
          {"S_WERKS": "Plant", "S_MATNR": "Material"}. Only names that exist
          on the selection screen are accepted. "" clears the text.
        symbols: 3-character key -> text, e.g. {"001": "No stock found"} for
          TEXT-001. New keys are added.
        object_type: PROG, CLAS (symbols only) or FUGR.
        transport is required when the object is not in a local ($TMP) package.
        """
        if not selections and not symbols:
            return call(ctx, system, lambda s: textelements.show(
                s, object_type, name))
        return call(ctx, system, lambda s: textelements.write(
            s, object_type, name, selections, symbols, transport))

    @tool("WriteMessageClass")
    def write_message_class(system: str, name: str,
                            messages: dict[str, str] | None = None,
                            description: str = "",
                            package: str | None = None,
                            transport: str | None = None) -> str:
        """Read a message class (SE91), or add and update its messages; creates the class if missing.

        Use for texts shown by MESSAGE e001(zdemo) and similar. Prefer
        WriteTextElements for selection texts and TEXT-xxx symbols.
        Without messages: read-only, returns the class and its messages.
        With messages: given numbers are updated or added, none are deleted.
        For a new class package is required; description defaults to the
        class name.

        messages: 3-digit number -> text (max 73 chars), placeholders & or
          &1..&4, e.g. {"001": "No stock found", "002": "Plant &1 not allowed"}.
        transport is required when the package is not local ($TMP).
        """
        if not messages:
            return call(ctx, system, lambda s: msgclass.show(s, name))
        return call(ctx, system, lambda s: msgclass.write(
            s, name, messages, description, package, transport))
