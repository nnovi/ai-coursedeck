"""Request and response schemas. Unknown fields are rejected, so a typo in a request is a
422 with the field named, not a silently ignored option."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

Question = Annotated[str, Field(min_length=3, max_length=2000,
                                description="A question about the course materials.")]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AskRequest(Strict):
    question: Question


class PendingAction(BaseModel):
    action_id: str
    tool: str
    args: dict
    confirm_url: str
    expires_in_s: int


class Degraded(BaseModel):
    mode: Literal["fallback_model", "no_rerank", "search_only"]
    reason: str = Field(description="why, per model: `connection`, `timeout`, a status "
                                    "code, or `circuit_open`; or that the reranker was busy")
    model: str | None = Field(default=None, description="the model that answered instead")


class AskResponse(BaseModel):
    trace_id: str
    question: str
    answer: str
    stop_reason: str = Field(description="end_turn, or the limit that stopped the agent")
    citations: list[str]
    steps: int
    cost_usd: float
    cached: bool
    model: str
    prompt: str
    pending_actions: list[PendingAction] = []
    usage: dict = Field(default={}, description="tokens of this request; empty when cached")
    pii_masked: dict = Field(default={}, description=(
        "personal data found in the question, by kind and count; the model saw masks such "
        "as [PHONE_1] instead, and so does this response"))
    guard: list[dict] = Field(default=[], description="what the guardrails changed or blocked")
    unverified_citations: list[str] = Field(default=[], description=(
        "cited chunk ids that no tool returned in this request"))
    timings: dict = Field(default={}, description=(
        "seconds: total_s, ttft_s (first text, streaming only), llm_s, tools_s, search_s and "
        "the search stages; empty when cached"))
    degraded: Degraded | None = Field(default=None, description=(
        "null for a normal answer. Otherwise how it was made while a dependency failed: "
        "`fallback_model` (the primary model failed, `model` answered), `no_rerank` (the "
        "reranker was busy with other searches: a full answer from passages in hybrid-search "
        "order) or `search_only` (no model answered: `answer` lists the best passages with "
        "their citations, stop_reason `degraded`)"))


class ActionResult(BaseModel):
    action_id: str
    tool: str
    status: Literal["created", "already_exists"]
    result: dict


class JobRequest(Strict):
    questions: list[Question] = Field(min_length=1, max_length=20)


class JobAccepted(BaseModel):
    job_id: str
    status: Literal["queued"]
    status_url: str


class JobStatus(BaseModel):
    job_id: str
    status: Literal["queued", "running", "done", "failed"]
    total: int
    done: int
    results: list[dict]
    error: str | None = None
    created: float
    updated: float


class ErrorBody(BaseModel):
    detail: str | list
    trace_id: str | None = None
