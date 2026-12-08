"""The documents a reader follows: every relative link must lead to a file in the repository,
so nothing is broken when the repository is read on GitHub."""

import re
from pathlib import Path
from urllib.parse import unquote

import pytest

ROOT = Path(__file__).resolve().parent.parent
DOCS = ["README.md", "REPORT.md", "CLAUDE.md", "REFLECTION.md", "observability/README.md",
        *sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / "docs/pitch").glob("*.md"))]
LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
FENCE = re.compile(r"^(```|~~~).*?^\1", re.MULTILINE | re.DOTALL)


def relative_links(text: str) -> list[str]:
    text = FENCE.sub("", text)  # links in code blocks are examples, not links
    return [t for t in LINK.findall(text)
            if not re.match(r"^[a-z][a-z0-9+.-]*:", t, re.IGNORECASE) and not t.startswith("#")]


def test_link_parser_skips_urls_anchors_and_code():
    text = ("[a](REPORT.md#9-cost) [b](https://x.org) [c](#top) [d](mailto:x@y)\n"
            "```\n[e](nowhere.md)\n```\n[f](docs/pitch/demo.md \"title\")")
    assert relative_links(text) == ["REPORT.md#9-cost", "docs/pitch/demo.md"]


@pytest.mark.parametrize("doc", [d for d in DOCS if (ROOT / d).exists()])
def test_relative_links_resolve(doc):
    path = ROOT / doc
    broken = []
    for target in relative_links(path.read_text(encoding="utf-8")):
        file = unquote(target.split("#", 1)[0])
        if file and not (path.parent / file).exists():
            broken.append(target)
    assert not broken, f"{doc}: links to missing files: {broken}"
