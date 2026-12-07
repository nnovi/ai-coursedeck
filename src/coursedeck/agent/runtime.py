"""Tool execution with guards: argument validation, human confirmation for side effects,
per-call timeout, retries with backoff for safe calls, result schema validation and fault
injection.

Nothing a tool does can crash the agent: every failure becomes a tool_result with
is_error=true and a message the model can act on, and an event in the trace.

Fault injection (for the eval tasks): FAULTS is a comma list of `[tool:]kind[xN]`:
- timeout: the call times out; slow: the handler sleeps past its timeout (real timeout);
- 503, 429: the service is unavailable / rate-limited;
- schema: the service changed its response format (a field renamed);
- drop: the call runs, then the connection drops before the reply arrives (the caller cannot
  tell whether it ran; for side effects the idempotency key prevents a duplicate);
- xN: only the first N calls of that tool fail (e.g. `search_corpus:503x1` recovers on
  retry); without it every call fails.
"""

import json
import os
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass, field

import jsonschema
from pydantic import ValidationError

from coursedeck.agent.tools import TIMINGS, TOOLS, ToolError, ToolSpec

# True: run it now (a person said yes); False: refused; a string: the id of an action kept
# pending until the person confirms it outside the conversation (the API).
Approver = Callable[[str, dict], bool | str]
FAULT_KINDS = {"timeout", "slow", "503", "429", "schema", "drop"}
# One pool for every runtime: the API makes a runtime per request, and a pool per runtime
# would leave its idle threads behind after each request.
POOL = ThreadPoolExecutor(max_workers=16, thread_name_prefix="tool")


class ToolUnavailable(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason  # "timeout" | "503" | "429"


@dataclass
class Fault:
    tool: str | None
    kind: str
    remaining: int | None  # None = every call

    def applies(self, tool: str) -> bool:
        return (self.tool in (None, tool)) and (self.remaining is None or self.remaining > 0)


def parse_faults(spec: str | None) -> list[Fault]:
    faults = []
    for item in filter(None, (s.strip() for s in (spec or "").split(","))):
        tool, _, kind = item.rpartition(":")
        kind, _, n = kind.partition("x")
        if kind not in FAULT_KINDS:
            raise ValueError(f"unknown fault kind {kind!r} in FAULTS={spec!r}")
        faults.append(Fault(tool or None, kind, int(n) if n else None))
    return faults


def break_schema(obj):
    """A format change: `text` renamed to `body`, else the first field of each object
    renamed (`results` -> `items`-like), recursively in lists."""
    if isinstance(obj, list):
        return [break_schema(x) for x in obj]
    if isinstance(obj, dict) and obj:
        key = "text" if "text" in obj else next(iter(obj))
        return {("body" if k == "text" else f"{k}_v2") if k == key else k: break_schema(v)
                for k, v in obj.items()}
    return obj


@dataclass
class RemoteTool:
    """A tool executed elsewhere (an MCP server). Its argument and result schemas are the
    server's JSON schemas; the runtime checks both, so a changed response format is caught
    here even though the code has no Pydantic model for it."""
    call: Callable[[dict], dict]
    input_schema: dict
    output_schema: dict | None = None
    read_only: bool = False  # only read-only remote tools are retried; others need approval
    timeout_s: float = 30.0


def _schema_errors(instance, schema: dict, root: str) -> list[str]:
    errors = jsonschema.Draft202012Validator(schema).iter_errors(instance)
    return sorted({(".".join(map(str, e.absolute_path)) or root) + ": " + e.message
                   for e in errors})


@dataclass
class Outcome:
    content: str
    is_error: bool
    events: list[dict] = field(default_factory=list)
    data: dict | None = None  # validated result


class ToolRuntime:
    def __init__(self, approver: Approver | None = None, faults: str | None = None,
                 max_retries: int = 2, backoff_s: float = 1.0,
                 specs: dict[str, ToolSpec] | None = None,
                 remote: dict[str, RemoteTool] | None = None):
        """`remote` maps tool names to tools executed elsewhere (MCP); they get the same
        validation, confirmation, timeout, retry and fault handling as local tools."""
        self.approver = approver or (lambda tool, args: False)  # deny unless wired up
        self.faults = parse_faults(faults if faults is not None else os.environ.get("FAULTS"))
        self.max_retries, self.backoff_s = max_retries, backoff_s
        self.specs = specs or TOOLS
        self.remote = remote or {}
        self.pool = POOL

    def has_side_effect(self, name: str) -> bool:
        if name in self.remote:
            return not self.remote[name].read_only
        spec = self.specs.get(name)
        return bool(spec and spec.side_effect)

    def _fault(self, tool: str) -> Fault | None:
        for f in self.faults:
            if f.applies(tool):
                if f.remaining is not None:
                    f.remaining -= 1
                return f
        return None

    def _call_once(self, name: str, run: Callable[[], dict],
                   timeout_s: float) -> tuple[dict, dict | None]:
        """The result and the stage timings the handler reported (taken out of the result
        before anything else sees it, the fault injection included)."""
        fault = self._fault(name)
        if fault and fault.kind in {"timeout", "503", "429"}:
            raise ToolUnavailable(fault.kind)
        if fault and fault.kind == "slow":
            inner = run

            def run():
                time.sleep(timeout_s + 0.5)
                return inner()
        future = self.pool.submit(run)
        try:
            result = future.result(timeout=timeout_s)
        except FutureTimeout:
            raise ToolUnavailable("timeout") from None
        timings = result.pop(TIMINGS, None) if isinstance(result, dict) else None
        if fault and fault.kind == "drop":
            raise ToolUnavailable("drop")
        return (break_schema(result) if fault and fault.kind == "schema" else result), timings

    def execute(self, name: str, raw_args: dict) -> Outcome:
        events: list[dict] = []
        spec = None if name in self.remote else self.specs.get(name)  # remote wins
        if spec is None and name not in self.remote:
            return Outcome(f"Unknown tool {name!r}. Available: "
                           f"{', '.join([*self.specs, *self.remote])}.", True,
                           [{"event": "unknown_tool", "tool": name}])
        if spec is not None:  # local tool: validate arguments
            try:
                args = spec.args_model.model_validate(raw_args)
            except ValidationError as e:
                msg = "; ".join(f"{'.'.join(map(str, err['loc'])) or 'arguments'}: {err['msg']}"
                                for err in e.errors())
                events.append({"event": "invalid_arguments", "tool": name, "error": msg})
                return Outcome(f"Invalid arguments for {name}: {msg}. Fix them and call "
                               "again, or ask the user for the missing information.", True,
                               events)
            payload = args.model_dump()
            run, timeout_s = (lambda: spec.handler(args)), spec.timeout_s
            side_effect, safe = spec.side_effect, spec.safe_to_retry
        else:  # remote tool: validate against the server's schema before sending
            tool = self.remote[name]
            problems = _schema_errors(raw_args, tool.input_schema, "arguments")
            if problems:
                msg = "; ".join(problems)
                events.append({"event": "invalid_arguments", "tool": name, "error": msg})
                return Outcome(f"Invalid arguments for {name}: {msg}. Fix them and call "
                               "again, or ask the user for the missing information.", True,
                               events)
            payload = raw_args
            run, timeout_s = (lambda: tool.call(raw_args)), tool.timeout_s
            side_effect, safe = not tool.read_only, tool.read_only

        if side_effect:
            decision = self.approver(name, payload)
            if isinstance(decision, str):  # pending: confirmed later, by a separate request
                events.append({"event": "confirmation", "tool": name, "approved": False,
                               "pending_action": decision})
                return Outcome(f"Not executed yet: the action is waiting for the user's "
                               f"confirmation (action id {decision}). Tell the user what it "
                               "will do and that it runs only after they confirm it. Do not "
                               "call it again.", False, events)
            approved = bool(decision)
            events.append({"event": "confirmation", "tool": name, "approved": approved})
            if not approved:
                return Outcome("Not executed: the user did not confirm this action. Do not "
                               "retry it unless the user asks again.", False, events)

        attempts = 1 + (self.max_retries if safe else 0)
        timings = None
        for attempt in range(1, attempts + 1):
            try:
                result, timings = self._call_once(name, run, timeout_s)
                break
            except ToolUnavailable as e:
                events.append({"event": "tool_unavailable", "tool": name, "reason": e.reason,
                               "attempt": attempt})
                if attempt == attempts:
                    what = {"timeout": "timed out", "503": "is unavailable (503)",
                            "429": "is rate-limited (429)",
                            "drop": "lost the connection after the request was sent (the "
                                    "action may or may not have run)"}[e.reason]
                    if e.reason == "drop" and side_effect:
                        return Outcome(f"The {name} service {what}. Calling {name} again with "
                                       "exactly the same arguments is safe: a repeated request "
                                       "is recognized and not executed twice.", True, events)
                    return Outcome(f"The {name} service {what}; gave up after {attempt} "
                                   f"attempt(s). Tell the user the service is unavailable now; "
                                   "do not answer from memory.", True, events)
                time.sleep(self.backoff_s * 2 ** (attempt - 1))
            except ToolError as e:
                events.append({"event": "tool_error", "tool": name, "error": str(e)})
                return Outcome(f"{name} failed: {e}", True, events)
            except Exception as e:  # noqa: BLE001 - a bug in a tool must not crash the agent
                events.append({"event": "tool_exception", "tool": name,
                               "error": f"{type(e).__name__}: {e}"})
                return Outcome(f"{name} failed with an internal error "
                               f"({type(e).__name__}). Tell the user it is unavailable.", True,
                               events)

        # check the response format before the model sees it
        fields: list[str] = []
        if spec is not None:
            try:
                data = spec.result_model.model_validate(result).model_dump()
            except ValidationError as e:
                fields = sorted({".".join(map(str, err["loc"])) for err in e.errors()})
        else:
            data, schema = result, self.remote[name].output_schema
            if schema:
                fields = _schema_errors(result, schema, "result")
        if fields:
            events.append({"event": "schema_error", "tool": name, "fields": fields[:5]})
            return Outcome(f"{name} returned data in an unexpected format (problem with "
                           f"fields: {', '.join(fields[:5])}). Tell the user the service is "
                           "unavailable now; do not guess its content.", True, events)
        ok = {"event": "tool_ok", "tool": name, "attempts": attempt}
        if timings:
            ok["timings"] = timings
        events.append(ok)
        return Outcome(json.dumps(data, ensure_ascii=False), False, events, data)
