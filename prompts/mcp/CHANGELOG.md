# MCP tool descriptions changelog

`prompts/mcp/<version>.json` holds the descriptions of the tools of the `coursedeck-catalog`
MCP server (`src/coursedeck/catalog_server.py`): one description per tool and per argument.
The server reads the version from `COURSEDECK_MCP_PROMPTS` (default `v1`) and publishes the
descriptions in `tools/list`. MCP clients, the agent among them, take them from there.

## v1
- `list_course_runs` (course_id): moved from the agent's local tools (`prompts/tools/v1.json`);
  same text.
- `get_course_notes` (course_id): internal staff notes; says that access is limited to the
  owning staff group and that other callers get "403 Forbidden".
