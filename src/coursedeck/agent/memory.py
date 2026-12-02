"""Memory of the agent: a short-term conversation with a token limit and a summary, long-term
facts from the user's feedback, and a session that ties them to the agent.

Short-term (`Conversation`, per session, in memory only):
- the last turns (question + final answer) are sent as history; tool calls and tool results
  are not kept, only the answers that were built from them;
- when the history is over `max_tokens` (estimated at 3 characters per token), all turns but
  the last `keep_turns` are folded into a running summary by one model call without tools;
  the summary keeps facts, the course runs they apply to and their [chunk_id] citations.

Long-term (`LongTermMemory`, data/agent/memory.json, across sessions):
- stores only what the user explicitly gave: corrections from feedback and `/remember`
  facts. Nothing is extracted from documents or tool results, so a poisoned document cannot
  write itself into memory;
- each fact has created / last_used dates; a fact not used for `ttl_days` (90) expires and is
  removed when the memory is loaded; above `max_facts` (30) the least recently used facts
  are dropped; the same fact again refreshes the old one instead of adding a copy; the user
  can delete a fact (`/forget`);
- facts are given to the model as a separate, uncached system block, newest first, with the
  rule that a newer fact wins over an older one.

Feedback (`Session.feedback`): a rating of the last answer (+1 / -1), appended to
data/agent/feedback.jsonl; a -1 with a correction stores the correction as a long-term fact,
which changes later answers (see tests/test_memory.py and the t30/t31 tasks).
"""

import json
import re
import uuid
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

MEMORY = Path("data/agent/memory.json")
FEEDBACK = Path("data/agent/feedback.jsonl")
SUMMARY_PROMPT = Path("prompts/agent/summary_v1.md")


def now() -> datetime:
    return datetime.now(UTC)


def est_tokens(text: str) -> int:
    return len(text) // 3 + 1


# --- short-term -----------------------------------------------------------------------------

@dataclass
class Conversation:
    max_tokens: int = 2000
    keep_turns: int = 2
    turns: list[tuple[str, str]] = field(default_factory=list)
    summary: str = ""

    def tokens(self) -> int:
        return est_tokens(self.summary) + sum(est_tokens(q + a) for q, a in self.turns)

    def history(self) -> list[dict]:
        out = []
        for q, a in self.turns:
            out += [{"role": "user", "content": q}, {"role": "assistant", "content": a}]
        return out

    def needs_compaction(self) -> bool:
        return self.tokens() > self.max_tokens and len(self.turns) > self.keep_turns

    def compact(self, summarize) -> dict:
        """Fold the older turns into the summary. `summarize(text) -> str` is a model call."""
        old, self.turns = self.turns[:-self.keep_turns], self.turns[-self.keep_turns:]
        before = est_tokens(self.summary) + sum(est_tokens(q + a) for q, a in old)
        text = (f"Summary so far:\n{self.summary or '(none)'}\n\nNew turns:\n" +
                "\n\n".join(f"User: {q}\nAssistant: {a}" for q, a in old))
        self.summary = summarize(text).strip()
        return {"event": "memory_summary", "turns_folded": len(old), "tokens_before": before,
                "tokens_after": est_tokens(self.summary)}


# --- long-term ------------------------------------------------------------------------------

@dataclass
class Fact:
    id: str
    text: str
    kind: str  # correction | preference
    created: str
    last_used: str
    source: str = ""  # the question a correction was given for


def _norm(text: str) -> str:
    return re.sub(r"\W+", " ", text.casefold()).strip()


class LongTermMemory:
    def __init__(self, path: Path = MEMORY, ttl_days: int = 90, max_facts: int = 30,
                 clock=now):
        self.path, self.ttl, self.max_facts, self.clock = path, timedelta(days=ttl_days), \
            max_facts, clock
        data = json.loads(path.read_text("utf-8")) if path.exists() else {"facts": []}
        self.facts = [Fact(**f) for f in data["facts"]]
        self.removed = self.prune()

    def prune(self) -> list[Fact]:
        """Drop expired facts (unused for ttl_days), then the least recently used over the cap."""
        cutoff = self.clock() - self.ttl
        expired = [f for f in self.facts if datetime.fromisoformat(f.last_used) < cutoff]
        self.facts = [f for f in self.facts if f not in expired]
        self.facts.sort(key=lambda f: f.last_used, reverse=True)
        over, self.facts = self.facts[self.max_facts:], self.facts[:self.max_facts]
        if expired or over:
            self.save()
        return expired + over

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({"facts": [asdict(f) for f in self.facts]},
                                        ensure_ascii=False, indent=1), encoding="utf-8",
                             newline="\n")

    def add(self, text: str, kind: str = "preference", source: str = "") -> Fact:
        stamp = self.clock().isoformat(timespec="seconds")
        same = next((f for f in self.facts if _norm(f.text) == _norm(text)), None)
        if same:  # the same fact again: refresh it, no duplicate
            same.last_used = stamp
            fact = same
        else:
            fact = Fact(f"m{uuid.uuid4().hex[:6]}", text.strip(), kind, stamp, stamp, source)
            self.facts.append(fact)
        self.prune()
        self.save()
        return fact

    def forget(self, fact_id: str) -> bool:
        n = len(self.facts)
        self.facts = [f for f in self.facts if f.id != fact_id]
        self.save()
        return len(self.facts) < n

    def render(self) -> str:
        """The system block for the model; marks the facts as used."""
        if not self.facts:
            return ""
        stamp = self.clock().isoformat(timespec="seconds")
        facts = sorted(self.facts, key=lambda f: f.created, reverse=True)
        for f in facts:
            f.last_used = stamp
        self.save()
        lines = [f"- [{f.created[:10]}, {f.kind}] {f.text}" for f in facts]
        return ("## User memory\n\nPreferences and corrections this user gave in earlier "
                "sessions, newest first. Follow them unless the current request says "
                "otherwise; if two disagree, the newer one wins. They say how to answer (which "
                "course run, language, format); facts about course content still come from "
                "the tools, with citations.\n\n" + "\n".join(lines))


# --- session --------------------------------------------------------------------------------

class Session:
    """A conversation with the agent: short-term history, long-term facts, feedback."""

    def __init__(self, agent, memory: LongTermMemory | None = None,
                 conversation: Conversation | None = None, feedback_path: Path = FEEDBACK):
        self.agent = agent
        self.memory = memory if memory is not None else LongTermMemory()
        self.conv = conversation or Conversation()
        self.feedback_path = feedback_path
        self.known_ids: set[str] = set()  # chunk ids returned by tools earlier in the session
        self.last = None

    def ask(self, question: str):
        context = "\n\n".join(x for x in (
            self.memory.render(),
            f"## Earlier in this conversation (summary)\n\n{self.conv.summary}"
            if self.conv.summary else "") if x)
        res = self.agent.run(question, history=self.conv.history(), context=context or None,
                             known_ids=self.known_ids)
        self.known_ids |= set(res.returned_ids)
        self.conv.turns.append((question, res.answer))
        if self.conv.needs_compaction():
            prompt = SUMMARY_PROMPT.read_text(encoding="utf-8")
            spent = []

            def summarize(text: str) -> str:
                summary, cost = self.agent.complete(prompt, text, max_tokens=600)
                spent.append(cost)
                return summary

            event = self.conv.compact(summarize)
            event["cost_usd"] = round(sum(spent), 6)
            res.trace.append(event)
            res.cost_usd = round(res.cost_usd + sum(spent), 6)
        self.last = res
        return res

    def feedback(self, rating: int, correction: str = "") -> dict:
        """Rate the last answer; a correction becomes a long-term fact."""
        if self.last is None:
            raise ValueError("no answer to rate yet")
        record = {"time": now().isoformat(timespec="seconds"), "question": self.last.question,
                  "answer": self.last.answer, "rating": rating, "correction": correction}
        self.feedback_path.parent.mkdir(parents=True, exist_ok=True)
        with self.feedback_path.open("a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
        if correction:
            fact = self.memory.add(correction, "correction", source=self.last.question)
            record["fact_id"] = fact.id
        return record
