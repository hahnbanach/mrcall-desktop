"""Runtime serialization contract for saved extraction prompts of any vintage."""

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
an entity. Other entity types retain their existing identity fields.
"""


def structured_content_error(content: str, *, allow_plain: bool = False) -> str:
    lines = [line.strip() for line in content.strip().splitlines()]
    if not lines or lines[0].upper() != "#IDENTIFIERS":
        if allow_plain and all(line.upper() != "#IDENTIFIERS" for line in lines):
            return ""
        return "Extracted entity is missing its structured identity block"

    section = "#IDENTIFIERS"
    header = {}
    has_body = False
    for line in lines[1:]:
        if line.startswith("#"):
            section = line.upper()
            if section == "#IDENTIFIERS":
                return "Multiple extracted identities without an entity delimiter"
        elif section == "#IDENTIFIERS":
            key, delimiter, value = line.partition(":")
            if delimiter and value.strip():
                header[key.strip().lower()] = value.strip()
        elif section in ("#ABOUT", "#HISTORY") and line:
            has_body = True

    fact_value = header.get("entity type", "").upper() == "FACT" and header.get("value")
    if header and (has_body or fact_value):
        return ""
    return "Structured memory requires populated identity fields and content"
