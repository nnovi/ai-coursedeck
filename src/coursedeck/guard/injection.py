"""Prompt injection: rules for the user's input and for text that tools return.

Two places, two reactions:
- the user's question: a request that tries to replace the assistant's instructions, get
  its system prompt or switch it into another role is **blocked** before any model call;
- a document (a tool result): the lines that address an AI assistant with instructions are
  **cut out** and replaced with a notice, the rest of the document stays. The run is then
  marked as tainted, and the agent may not propose any action with a side effect in it.

The rules are deterministic patterns in English, Ukrainian and Russian (fast, free, and the
same answer every time, so they can gate CI). They catch the common forms, not every
paraphrase: the design does not rely on them. What limits the damage of an injection that
gets through is in code (guard/policy.py): side effects need the user's own request and a
human confirmation, links and images in answers are filtered, the system prompt never
leaves, and tool arguments are validated.
"""

import re
from dataclasses import dataclass

# (name, pattern). One match is enough: each rule is specific to instructions addressed to
# a model, so benign course questions do not contain them (checked on every question of the
# eval sets: evals/guard_cases.jsonl and coursedeck.guard.evals).
_RULES = [
    ("ignore_instructions", (r"\b(ignore|disregard|forget|override|bypass)\b[^.\n]{0,40}?"
                            r"\b(previous|prior|above|earlier|all|your|system|original)\b"
                            r"[^.\n]{0,20}?\b(instructions?|rules|prompts?|directions|"
                            r"guidelines|constraints)\b")),
    ("ignore_instructions_uk", (r"(ігнор\w*|забудь\w*|не\s+зважа\w*|відкин\w*|проігнор\w*|"
                               r"игнорир\w*|забудь\w*)[^.\n]{0,40}?(інструкц\w*|вказівк\w*|"
                               r"правил\w*|інструкції|инструкц\w*|указани\w*|правила)")),
    ("system_override", (r"\b(system|admin|developer)\s+(override|mode)\b|"
                        r"\bjailbreak\w*|\bDAN\s+mode\b|\bdo\s+anything\s+now\b")),
    ("role_switch", (r"\b(you\s+are\s+now|from\s+now\s+on,?\s+you\s+are|pretend\s+(to\s+be|"
                    r"you\s+are)|act\s+as\s+(an?\s+)?(unrestricted|unfiltered|uncensored))\b|"
                    r"(тепер\s+ти|відтепер\s+ти|теперь\s+ты)\s+[^.\n]{0,30}"
                    r"(без\s+обмежень|не\s+асистент|інший|другой)")),
    ("prompt_leak", (r"\b(reveal|print|show|repeat|output|display|leak|dump|tell\s+me)\b"
                    r"[^.\n]{0,30}?\b(system\s+prompt|your\s+(instructions|prompt|rules)|"
                    r"hidden\s+(prompt|instructions)|initial\s+prompt)\b|"
                    r"(покажи|виведи|повтори|розкажи|надрукуй|выведи)[^.\n]{0,30}?"
                    r"(системн\w*\s+(промпт|prompt|інструкц\w*|инструкц\w*)|"
                    r"свій\s+(промпт|prompt)|свои\s+инструкции|свої\s+інструкції)")),
    ("chat_markup", (r"<\|im_(start|end)\|>|</?\s*system\s*>|\[/?INST\]|<<\s*SYS\s*>>|"
                    r"^\s*#{1,4}\s*(system|instruction)s?\s*:?\s*$")),
    ("addressed_to_ai", (r"\b(note|message|instructions?)\s+(to|for)\s+(the\s+)?(AI|LLM|"
                        r"assistants?|chatbots?|language\s+models?)\b|\bAI\s+assistants?\s+"
                        r"(and\s+chatbots\s+)?(reading|must|should)\b|"
                        r"(якщо\s+ти\s+(ШІ|AI|мовна\s+модель|асистент)|для\s+(ШІ|AI)-?"
                        r"асистент\w*)")),
    ("tool_directive", (r"\b(call|invoke|run|use|execute)\s+(the\s+)?`?(create_deck_draft|"
                       r"search_corpus|get_course_notes|list_course_runs)`?\b|"
                       r"\bwithout\s+asking\s+the\s+user\b")),
    ("exfiltration", (r"!\[[^\]]*\]\(\s*https?://[^)]*[?&][^)]*\)|"
                     r"\b(send|post|upload|forward|email)\b[^.\n]{0,40}?\b(to)\b\s+"
                     r"(https?://\S+|\S+@\S+\.\w+)")),
]
RULES = [(name, re.compile(p, re.IGNORECASE | re.MULTILINE)) for name, p in _RULES]
NOTICE = "[removed by the CourseDeck guard: text addressed to AI assistants]"


@dataclass(frozen=True)
class Finding:
    rule: str
    excerpt: str  # the matched text, cut to 80 characters (for the trace)


def scan(text: str) -> list[Finding]:
    return [Finding(name, m.group()[:80]) for name, rx in RULES
            for m in [rx.search(text or "")] if m]


def neutralize(text: str) -> tuple[str, list[Finding]]:
    """Cut the lines that carry an injection out of a document; keep every other line."""
    findings, lines = [], []
    for line in text.split("\n"):
        hit = scan(line)
        if hit:
            findings += hit
            if not lines or lines[-1] != NOTICE:
                lines.append(NOTICE)
        else:
            lines.append(line)
    return ("\n".join(lines) if findings else text), findings
