"""Which model answers when the primary one fails: a fallback chain and a circuit breaker.

The chain (the API: Haiku, then Sonnet) is tried in order, per model call:
- an error that another model may not have goes to the next model: overloaded (529), a
  server error (5xx), a rate limit (429), a timeout, or the model not found (404, retired);
- an error every model would share ends the chain at once: the provider unreachable
  (a connection error: the same host serves every model), a bad or missing API key
  (401, 403), a malformed request (400, a bug). The run then stops with `error`, and the
  API degrades further (api/service.py: search only).

The breaker stops sending calls to a model that keeps failing: after `threshold`
consecutive failures the model is skipped for `cooldown_s`, so a provider outage costs
each request nothing instead of the SDK's retries (about 1.3 s) per model. After the
cooldown the next call tries the model again; a success closes the breaker, a failure
opens it again at once. One breaker per process (the API makes it in the lifespan).

Fault injection (drills and demos, like FAULTS for tools): LLM_FAULTS is a comma list of
`model:status` or `model:connection`, e.g. `haiku:529`. A call to that model fails before
it leaves the process, so the drill pays only for the models that do answer.
"""

import os
import time
from collections.abc import Callable
from dataclasses import dataclass, field

import anthropic
import httpx

# statuses another model (or the same one a little later) may not return
SWITCH_STATUSES = {404, 408, 429, 500, 502, 503, 504, 529}


class ModelsUnavailable(Exception):
    """Every model of the chain is skipped: their breakers are open."""


def parse_llm_faults(spec: str | None = None) -> dict[str, str]:
    """`haiku:529,sonnet:connection` -> {"haiku": "529", "sonnet": "connection"}."""
    spec = os.environ.get("LLM_FAULTS", "") if spec is None else spec
    out = {}
    for item in filter(None, (s.strip() for s in spec.split(","))):
        model, _, kind = item.partition(":")
        if not (kind == "connection" or kind.isdigit()):
            raise ValueError(f"LLM_FAULTS: {item!r} is not model:status or model:connection")
        out[model] = kind
    return out


def injected_error(model: str, kind: str) -> anthropic.APIError:
    request = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    if kind == "connection":
        return anthropic.APIConnectionError(message=f"injected: {model} unreachable",
                                            request=request)
    return anthropic.APIStatusError(f"injected: {model} returned {kind}",
                                    response=httpx.Response(int(kind), request=request),
                                    body=None)


def switchable(e: Exception) -> bool:
    """Whether the next model of the chain may succeed where this call failed."""
    if isinstance(e, anthropic.APITimeoutError):  # before APIConnectionError: a subclass
        return True
    if isinstance(e, anthropic.APIStatusError):
        return e.status_code in SWITCH_STATUSES
    return False  # connection refused or reset, DNS: the provider, not the model


def error_kind(e: Exception) -> str:
    """A bounded label for metrics and the trace: the status, `timeout` or `connection`."""
    if isinstance(e, anthropic.APITimeoutError):
        return "timeout"
    if isinstance(e, anthropic.APIStatusError):
        return str(e.status_code)
    if isinstance(e, anthropic.APIConnectionError):
        return "connection"
    if isinstance(e, ModelsUnavailable):
        return "circuit_open"
    return "other"


@dataclass
class Breaker:
    threshold: int = 3
    cooldown_s: float = 60.0
    clock: Callable[[], float] = time.monotonic
    # called with (model, is_open) when a breaker opens or closes (the API's metric)
    on_change: Callable[[str, bool], None] | None = None
    failures: dict[str, int] = field(default_factory=dict)
    open_until: dict[str, float] = field(default_factory=dict)

    def allow(self, model: str) -> bool:
        """False while open; after the cooldown, True again (a trial call)."""
        return self.clock() >= self.open_until.get(model, 0.0)

    def success(self, model: str) -> None:
        self.failures.pop(model, None)
        if self.open_until.pop(model, None) is not None and self.on_change:
            self.on_change(model, False)

    def failure(self, model: str) -> bool:
        """Count a failure; True if the breaker of this model opened now (it stays open,
        for the metric, until a call succeeds)."""
        n = self.failures[model] = self.failures.get(model, 0) + 1
        if n >= self.threshold:
            self.open_until[model] = self.clock() + self.cooldown_s
            if self.on_change:
                self.on_change(model, True)
            return True
        return False

    def is_open(self, model: str) -> bool:
        return not self.allow(model)

    @classmethod
    def for_settings(cls, settings, on_change=None) -> "Breaker":
        return cls(settings.breaker_threshold, settings.breaker_cooldown_s,
                   on_change=on_change)
