"""Runtime serialization contract for saved extraction prompts of any vintage."""

from zylch.services.facts_store import parse_value


SERIALIZATION_CONTRACT = """

OUTPUT SERIALIZATION CONTRACT (format only):
Keep all preceding business rules, evidence requirements, exclusions and SKIP
rules. If nothing qualifies, output SKIP. Otherwise EVERY entity, including
FACT, must contain #IDENTIFIERS, #ABOUT and #HISTORY sections. Separate entities
with ---ENTITY---. This format overrides any earlier flat FACT example; it does
not authorize extracting additional information or relaxing any business rule.
For a FACT use this structure, filling only supported information:
#IDENTIFIERS
Entity type: FACT
Category: <category>
Key: <key>
#ABOUT
Value: <supported value>
#HISTORY
<source and date supported by the input>
Do not output unsectioned Category/Key/Value records or explanatory prose outside
an entity. In a PERSON header, use Email, Phone and LID for the individual's own
contacts. Use Shared email, Shared phone and Shared lid for routes explicitly
shared by multiple people, such as a team mailbox or switchboard. Leave contacts
whose owner is unclear out of the identity header.
"""


def structured_content_error(content: str, *, allow_plain: bool = False, entity_type: str = "") -> str:
    lines = [line.strip() for line in content.strip().splitlines()]
    if not lines or lines[0].upper() != "#IDENTIFIERS":
        if allow_plain and all(line.upper() != "#IDENTIFIERS" for line in lines):
            return ""
        return "Extracted entity is missing its structured identity block"

    section = "#IDENTIFIERS"
    header = {}
    about_lines = []
    has_history = False
    for line in lines[1:]:
        if line.startswith("#"):
            section = line.upper()
            if section == "#IDENTIFIERS":
                return "Multiple extracted identities without an entity delimiter"
        elif section == "#IDENTIFIERS":
            key, delimiter, value = line.partition(":")
            if delimiter and value.strip():
                header[key.strip().lower()] = value.strip()
        elif section == "#ABOUT" and line:
            about_lines.append(line)
        elif section == "#HISTORY" and line:
            has_history = True

    if (header.get("entity type") or entity_type or "").upper() == "FACT":
        about = "\n".join(about_lines)
        labelled = any(line.lower().startswith("value:") for line in about_lines)
        value = parse_value(about) if labelled else about
        if not (header.get("category") and header.get("key") and (header.get("value") or value)):
            return "Structured FACT requires a populated Category, Key and current value"
        return ""
    if header and (about_lines or has_history):
        return ""
    return "Structured memory requires populated identity fields and content"
