"""Regenerate the offline read-only preview from the validated API fixture."""

from pathlib import Path

from burrow.catalog import example, field_graph

Path("apps/web/src/example.json").write_text(example().model_dump_json(indent=2) + "\n")

Path("apps/web/src/field-guide.json").write_text(field_graph().model_dump_json(indent=2) + "\n")
