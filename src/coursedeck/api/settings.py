"""API settings from the environment (.env locally, compose `env_file` in Docker).

API keys: COURSEDECK_API_KEYS is a comma list of `name:group:key`. The group is the staff
group of that client on the coursedeck-catalog MCP server (which staff notes it may read), so
access is decided by the key, never by the request. Keys are kept only as SHA-256 digests in
memory; Redis keys and logs use a short `key_id`, never the key itself.
"""

import hashlib
import os
from dataclasses import dataclass, field


@dataclass(frozen=True)
class ApiKey:
    key_id: str  # first 12 hex digits of the key's SHA-256
    name: str
    group: str


def digest(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def parse_keys(spec: str) -> dict[str, ApiKey]:
    """`name:group:key,...` -> {sha256(key): ApiKey}."""
    out = {}
    for item in filter(None, (s.strip() for s in spec.split(","))):
        name, group, key = item.split(":", 2)
        if len(key) < 16:
            raise ValueError(f"API key of {name!r} is shorter than 16 characters")
        d = digest(key)
        out[d] = ApiKey(key_id=d[:12], name=name, group=group)
    return out


def _env(name: str, default: str) -> str:
    return os.environ.get(name, default)


@dataclass
class Settings:
    api_keys: dict[str, ApiKey] = field(default_factory=dict)
    redis_url: str = "redis://localhost:6379/0"
    model: str = "haiku"
    prompt: str | None = None  # None: the agent's default prompt version
    use_mcp: bool = True
    tool_names: list[str] | None = None  # None: all tools (tests narrow it)
    # limits per API key
    rate_limit: int = 30  # requests per window
    rate_window_s: int = 60
    daily_budget_usd: float = 1.0
    request_max_usd: float = 0.05  # reserved per request; also the agent's cost limit
    # answer cache and other state
    cache_ttl_s: int = 24 * 3600
    pending_ttl_s: int = 15 * 60
    job_ttl_s: int = 7 * 24 * 3600
    job_max_questions: int = 20
    # the job queue is bounded: in all (a full queue gives 503) and per key (queued or
    # running; 429), so that one key cannot fill it and a burst cannot grow it forever
    job_queue_max: int = 100
    jobs_per_key: int = 3
    worker_id: str = "w1"
    # load the search and its models at start-up, before the first request (on outside the
    # tests: Settings.from_env)
    warm_up: bool = False
    # observability: how long a request's trace is kept; the internal port of /metrics
    # (0: no metrics server, as in the tests)
    trace_ttl_s: int = 7 * 24 * 3600
    metrics_port: int = 0
    # degradation (agent/fallback.py, api/service.py): the models tried after `model`
    # fails, the circuit breaker that skips a failing model, and search-only answers when
    # no model answers
    fallback_models: tuple[str, ...] = ("sonnet",)
    breaker_threshold: int = 3  # consecutive failures that open a model's breaker
    breaker_cooldown_s: float = 60.0
    degraded_search: bool = True
    # actions with a side effect (deck drafts): which keys (by name) may have the agent
    # propose them and confirm them, and how many each may confirm per UTC day. Nobody by
    # default: a key that only asks questions never gets the tool at all.
    action_keys: frozenset[str] = frozenset()
    actions_per_day: int = 10

    def can_act(self, key: ApiKey) -> bool:
        return "*" in self.action_keys or key.name in self.action_keys

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            api_keys=parse_keys(_env("COURSEDECK_API_KEYS", "")),
            redis_url=_env("REDIS_URL", cls.redis_url),
            model=_env("COURSEDECK_MODEL", cls.model),
            prompt=os.environ.get("COURSEDECK_PROMPT") or None,
            use_mcp=_env("COURSEDECK_USE_MCP", "1") != "0",
            rate_limit=int(_env("RATE_LIMIT_PER_WINDOW", str(cls.rate_limit))),
            rate_window_s=int(_env("RATE_LIMIT_WINDOW_S", str(cls.rate_window_s))),
            daily_budget_usd=float(_env("DAILY_BUDGET_USD", str(cls.daily_budget_usd))),
            request_max_usd=float(_env("REQUEST_MAX_USD", str(cls.request_max_usd))),
            cache_ttl_s=int(_env("ANSWER_CACHE_TTL_S", str(cls.cache_ttl_s))),
            job_queue_max=int(_env("JOB_QUEUE_MAX", str(cls.job_queue_max))),
            jobs_per_key=int(_env("JOBS_PER_KEY", str(cls.jobs_per_key))),
            worker_id=_env("WORKER_ID", cls.worker_id),
            warm_up=_env("COURSEDECK_WARMUP", "1") != "0",
            action_keys=frozenset(n.strip() for n in _env("COURSEDECK_ACTION_KEYS", "")
                                  .split(",") if n.strip()),
            actions_per_day=int(_env("ACTIONS_PER_DAY", str(cls.actions_per_day))),
            trace_ttl_s=int(_env("TRACE_TTL_S", str(cls.trace_ttl_s))),
            metrics_port=int(_env("METRICS_PORT", str(cls.metrics_port))),
            fallback_models=tuple(m.strip() for m in _env(
                "COURSEDECK_FALLBACK_MODELS", ",".join(cls.fallback_models)).split(",")
                if m.strip()),
            breaker_threshold=int(_env("BREAKER_THRESHOLD", str(cls.breaker_threshold))),
            breaker_cooldown_s=float(_env("BREAKER_COOLDOWN_S", str(cls.breaker_cooldown_s))),
            degraded_search=_env("COURSEDECK_DEGRADED_SEARCH", "1") != "0",
        )

    @property
    def groups(self) -> set[str]:
        return {k.group for k in self.api_keys.values() if k.group}
