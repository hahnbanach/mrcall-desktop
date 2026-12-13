"""Limit consecutive misses within one ordinary chat turn."""

from dataclasses import dataclass

from ..tools.base import ToolStatus


@dataclass
class MemoryLookup:
    misses: int = 0

    @property
    def exhausted(self) -> bool:
        # One initial lookup and up to three variants.
        return self.misses >= 4

    def observe(self, calls, result):
        """Count only a single native query miss in an otherwise idle round."""
        if len(calls) == 1 and calls[0].name == "search_local_memory":
            args = calls[0].input or {}
            if self.exhausted and self.refuses(args):
                return
            if (
                isinstance(args.get("query"), str)
                and args["query"].strip()
                and not args.get("source_blob_id")
                and result is not None
                and result.status == ToolStatus.SUCCESS
                and isinstance(result.data, dict)
                and result.data.get("not_found") is True
                and result.data.get("query") == args["query"].strip()
            ):
                self.misses += 1
                return
        self.misses = 0

    def refuses(self, args):
        return self.exhausted and (bool(args.get("query")) or not args.get("source_blob_id"))

    @staticmethod
    def originals_only(tool):
        """Retain the existing card navigation contract without a fresh query."""
        if tool["name"] != "search_local_memory":
            return tool
        schema = tool["input_schema"]
        fields = {k: v for k, v in schema["properties"].items() if k in {"source_blob_id", "after_email_id"}}
        if "source_blob_id" not in fields:
            return None
        return {
            **tool,
            "description": (
                "Open original email references for an existing card ID only. "
                "Local queries are exhausted. For a requested new working rule "
                "with no match, use create_memory with entry_type=behavioral_rule. "
                "For a missing contact, check local email."
            ),
            "input_schema": {**schema, "properties": fields, "required": ["source_blob_id"],
                             "additionalProperties": False},
        }
