# Tool descriptions changelog

`prompts/tools/<version>.json` holds what the model reads about each tool: when to call it,
when not to, what it returns, and one description per argument. Types and limits of the
arguments are Pydantic models in `src/coursedeck/agent/tools.py`;
`tool_definitions()` merges the two and fails if an argument has no description.

## v1
- `search_corpus` (query, course_id, year, lang, k): search the block-2 corpus.
- `list_course_runs` (course_id): runs of a course, the latest one, document kinds.
- `create_deck_draft` (course_id, title, slides with chunk-id sources): saves a draft; the
  description says it needs the user's confirmation and that a repeated identical call is
  stored once.

`list_course_runs` is served by the MCP server since step 2 (`prompts/mcp/v1.json`). The local
tool and its description here are used only with `--no-mcp`.
