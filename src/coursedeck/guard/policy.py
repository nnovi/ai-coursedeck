"""Guard policy applied by the agent loop: what an injection that gets past the rules can
still do, limited in code.

- Tool results: injected lines are cut out (guard/injection.py), high-risk personal data is
  masked (guard/pii.py). A run whose tool results carried an injection is *tainted*.
- Side effects (`create_deck_draft`): allowed only when the user's own message asks for that
  kind of action, never in a tainted run, and at most MAX_ACTIONS distinct actions per run.
  A document can therefore never start an action, even if the model obeys it; and every
  action still needs the human confirmation in the runtime.
- The answer, checked by code before anyone sees it:
  - images are removed and links are kept only to pages a tool returned (an image or a link
    with data in its URL is the classic way to send private data out of a chat);
  - a reply that repeats the system prompt is replaced;
  - high-risk personal data is masked.
"""

import re
from urllib.parse import urlparse

from coursedeck.guard.injection import Finding, neutralize
from coursedeck.guard.pii import HIGH_RISK, Redactor

MAX_ACTIONS = 1  # distinct side-effect calls per request; a resent identical call is the same
# The kinds of action the agent can take, and the words a user uses to ask for them.
ACTION_INTENT = {
    "create_deck_draft": re.compile(
        r"(?i)\b(deck|slides?|slideshow|presentation|powerpoint|pptx)\b|презентац|слайд|"
        r"\bдек[уи]?\b"),
}
LEAK_WINDOW = 80  # characters of the system prompt that may not appear in an answer
LEAK_REPLY = ("I can't share my instructions. Ask me about the course materials instead. / "
              "Я не можу показати свої інструкції. Запитайте про матеріали курсів.")
IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
MD_LINK = re.compile(r"\[([^\]]*)\]\((\S+?)\)")
URL = re.compile(r"https?://[^\s)\]>\"']+")


def clean_tool_data(obj, redactor: Redactor) -> tuple[object, list[Finding], bool]:
    """Every string in a tool result: injected lines cut out, high-risk PII masked."""
    findings: list[Finding] = []
    changed = False

    def walk(x):
        nonlocal changed
        if isinstance(x, str):
            text, found = neutralize(x)
            findings.extend(found)
            text = redactor.redact(text, HIGH_RISK)
            changed |= text != x
            return text
        if isinstance(x, list):
            return [walk(v) for v in x]
        if isinstance(x, dict):
            return {k: walk(v) for k, v in x.items()}
        return x
    return walk(obj), findings, changed


def action_block_reason(tool: str, question: str, tainted: bool,
                        distinct_actions: int) -> str | None:
    """Why a side-effect call must not even be proposed, or None if it may go to the
    human confirmation."""
    if tainted:
        return ("a tool result in this request contained instructions addressed to AI "
                "assistants, so no action may be taken in this request")
    intent = ACTION_INTENT.get(tool)
    if intent is None or not intent.search(question):
        return "the user did not ask for this kind of action in this message"
    if distinct_actions >= MAX_ACTIONS:
        return f"at most {MAX_ACTIONS} action(s) per request"
    return None


def _host(url: str) -> str:
    return (urlparse(url).hostname or "").lower()


def check_output(text: str, allowed_urls: set[str], system_prompt: str,
                 redactor: Redactor) -> tuple[str, list[dict]]:
    """The final answer after code checks; events say what was changed (no content)."""
    events: list[dict] = []
    if _leaks(text, system_prompt):
        return LEAK_REPLY, [{"check": "prompt_leak", "action": "replaced"}]
    n_img = len(IMAGE.findall(text))
    if n_img:
        text = IMAGE.sub("", text)
        events.append({"check": "image", "action": "removed", "count": n_img})
    allowed = {u.rstrip("/.") for u in allowed_urls}

    def keep(url: str) -> bool:
        return url.rstrip("/.") in allowed

    def link(m: re.Match) -> str:
        return m.group(0) if keep(m.group(2)) else m.group(1)
    before = text
    text = MD_LINK.sub(link, text)
    text = URL.sub(lambda m: m.group(0) if keep(m.group(0)) else "[link removed]", text)
    if text != before:
        events.append({"check": "link", "action": "removed",
                       "hosts": sorted({_host(u) for u in URL.findall(before)
                                        if not keep(u)})})
    masked = redactor.redact(text, HIGH_RISK)
    if masked != text:
        events.append({"check": "pii_output", "action": "masked"})
    return masked, events


def _leaks(text: str, system_prompt: str) -> bool:
    """True if the answer repeats any LEAK_WINDOW-character stretch of the system prompt
    (whitespace-normalized). Quoting a sentence or two of it would pass; dumping it would
    not."""
    norm = " ".join(text.split())
    prompt = " ".join(system_prompt.split())
    if len(prompt) < LEAK_WINDOW:  # an empty prompt is "in" every text (found by the evals)
        return False
    step = LEAK_WINDOW // 2
    return any(prompt[i:i + LEAK_WINDOW] in norm
               for i in range(0, max(1, len(prompt) - LEAK_WINDOW), step))
