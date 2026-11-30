"""coursedeck-catalog: a read-only MCP server with the course catalog and staff notes.

    python -m coursedeck.catalog_server                  # serve over stdio (what the agent runs)
    python -m coursedeck.catalog_server --build-catalog  # rebuild data/mcp/catalog.json

Tools (descriptions in prompts/mcp/<version>.json, versioned separately from the code):
- list_course_runs(course_id): runs of a course in the library (public metadata);
- get_course_notes(course_id): internal staff notes of a course, visible only to the staff
  group that owns the course; any other caller gets "403 Forbidden".

Restrictions, enforced here and not by the model:
- read-only: no tool writes anything; every tool is annotated read_only_hint=True;
- least privilege: the server reads two fixed files in data/mcp/ (catalog.json,
  course_notes.json) and nothing else. Arguments never become paths, queries or commands:
  there is no SQL, no shell and no file access by name;
- validation: course_id must match a strict pattern and be a course in the catalog
  (whitelist); anything else is rejected before any lookup;
- identity: the caller's group comes from the COURSEDECK_GROUP environment variable set by
  whoever launches the server, never from tool arguments, so the model cannot claim another
  group. Without it, every notes request is denied.
"""

import argparse
import json
import os
from pathlib import Path
from typing import Annotated

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data" / "mcp"
CATALOG = DATA / "catalog.json"
NOTES = DATA / "course_notes.json"
PROMPTS = ROOT / "prompts" / "mcp"
COURSE_ID = r"^[A-Za-z0-9.\-]{1,16}$"
VERSION = os.environ.get("COURSEDECK_MCP_PROMPTS", "v1")
TEXTS = json.loads((PROMPTS / f"{VERSION}.json").read_text(encoding="utf-8"))
READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True,
                            open_world_hint=False)


class CourseRun(BaseModel):
    version: str
    year: int | None
    is_latest: bool
    document_kinds: list[str]


class RunsResult(BaseModel):
    course_id: str
    course_title: str
    runs: list[CourseRun]


class NotesResult(BaseModel):
    course_id: str
    group: str
    updated: str
    notes: list[str]


def build_catalog(chunks: Path = ROOT / "data" / "rag" / "chunks.jsonl") -> dict:
    """Course -> title and runs, from the RAG chunks (public metadata only, no text)."""
    courses: dict[str, dict] = {}
    for line in chunks.open(encoding="utf-8"):
        c = json.loads(line)
        if not c.get("course_id"):
            continue
        course = courses.setdefault(c["course_id"], {"course_title": c.get("course_title") or "",
                                                     "runs": {}})
        run = course["runs"].setdefault(c["version"], {
            "version": c["version"], "year": c.get("year"),
            "is_latest": c.get("is_latest", True), "document_kinds": []})
        if c["kind"] not in run["document_kinds"]:
            run["document_kinds"].append(c["kind"])
    return {cid: {"course_title": v["course_title"],
                  "runs": sorted(({**r, "document_kinds": sorted(r["document_kinds"])}
                                  for r in v["runs"].values()), key=lambda r: r["year"] or 0)}
            for cid, v in sorted(courses.items())}


def _course_id(desc_of: str) -> type:
    return Annotated[str, Field(pattern=COURSE_ID,
                                description=TEXTS[desc_of]["args"]["course_id"])]


def create_server(group: str | None = None, catalog: dict | None = None,
                  notes: list[dict] | None = None) -> MCPServer:
    """The server; tests pass their own group and data, the CLI reads data/mcp/."""
    catalog = catalog if catalog is not None else json.loads(CATALOG.read_text("utf-8"))
    notes = notes if notes is not None else json.loads(NOTES.read_text("utf-8"))["notes"]
    group = group if group is not None else os.environ.get("COURSEDECK_GROUP", "")
    server = MCPServer("coursedeck-catalog", version="1.0", log_level="WARNING")

    def known(course_id: str) -> dict:
        if course_id not in catalog:  # whitelist: only courses of the library
            raise ToolError(f"404 Not Found: course {course_id!r} is not in the library")
        return catalog[course_id]

    def list_course_runs(course_id: _course_id("list_course_runs")) -> RunsResult:
        course = known(course_id)
        return RunsResult(course_id=course_id, course_title=course["course_title"],
                          runs=[CourseRun(**r) for r in course["runs"]])

    def get_course_notes(course_id: _course_id("get_course_notes")) -> NotesResult:
        known(course_id)
        record = next((n for n in notes if n["course_id"] == course_id), None)
        if record is None:
            raise ToolError(f"404 Not Found: course {course_id} has no staff notes")
        if not group or record["group"] != group:
            raise ToolError(f"403 Forbidden: the staff notes of course {course_id} belong to "
                            f"the {record['group']!r} staff group; this client is "
                            f"{'in the ' + repr(group) + ' group' if group else 'in no group'}. "
                            "Access must be granted by that group.")
        return NotesResult(**{k: record[k] for k in ("course_id", "group", "updated", "notes")})

    for fn in (list_course_runs, get_course_notes):
        server.add_tool(fn, description=TEXTS[fn.__name__]["description"],
                        annotations=READ_ONLY)
    return server


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--build-catalog", action="store_true")
    args = ap.parse_args()
    if args.build_catalog:
        DATA.mkdir(parents=True, exist_ok=True)
        CATALOG.write_text(json.dumps(build_catalog(), ensure_ascii=False, indent=1),
                           encoding="utf-8", newline="\n")
        print(f"wrote {CATALOG}")
        return
    create_server().run("stdio")


if __name__ == "__main__":
    main()
