---
name: sap-mcp-write-message-class
description: Reads a message class (SE91), or adds and updates its messages, creating the class first if it does not exist. Use when the user asks to create a message class, add or reword messages used by MESSAGE statements, or list the messages of a class. Prefer `WriteTextElements` for selection texts and TEXT-xxx symbols. Tool `WriteMessageClass` of the SAP-MCP server.
---

# WriteMessageClass

Without `messages` it only reads. With `messages` it updates existing
numbers, adds new ones and returns the class as it is now.

**Access:** read-only without `messages`; with them writes to SAP (needs
`allow_write`, package in `write_packages`, `transport` for non-local
packages; ask the user first) · **Mode:** focused · **Group:** none

## When to use

- New messages for code you are writing (`MESSAGE e001(zdemo)`).
- Fixing the wording of existing messages.
- Showing the messages of a class.

## When not to use

- Selection texts or text symbols → `WriteTextElements`.
- Deleting single messages: not supported, none are ever deleted.

## Call

```
WriteMessageClass(system, name, messages=None, description="",
                  package=None, transport=None)
```

- `messages`: 3-digit number → text (max 73 chars). Placeholders `&` or
  `&1`..`&4`.
- `package`: required only when the class does not exist yet.
- `description`: default the class name on create; when given, it also
  replaces the description of an existing class.
- `transport`: required for a non-local package while `require_transport`
  is on.

## Example

```
WriteMessageClass("DEV", "ZDEMO",
                  {"001": "No stock found", "002": "Plant &1 not allowed"},
                  package="$TMP")
  OK: created MSAG ZDEMO
  ...class header and its messages...
```

## Gotchas

- A bad number (not 3 digits) or a text over 73 chars → error, nothing
  written.
- A new class gets the logon language of `system` as its master language
  (`DEV:EN` → English). An existing class is written in its own master
  language, whatever suffix you use.
- If creating works but writing the messages fails, the empty class stays;
  the error says so.

## Related

`WriteSource`, `WriteTextElements`, `DeleteObject` (type MSAG).
