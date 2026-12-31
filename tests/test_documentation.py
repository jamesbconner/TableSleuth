"""Checks what the documentation refers to, because nothing else fails when that is gone."""

import re
from pathlib import Path

import pytest

from tablesleuth import __version__

ROOT = Path(__file__).resolve().parent.parent
PAGES = [
    *ROOT.glob("*.md"),
    *ROOT.glob("docs/*.md"),
    ROOT / "config/README.md",
    ROOT / "tests/README.md",
]
# Written by others, or about versions that are gone.
SKIPPED = {"CHANGELOG.md", "CODE_QUALITY_AUDIT_REPORT_COMPLETE.md"}
USED = [page for page in PAGES if page.name not in SKIPPED]


def _anchors(page: Path) -> set[str]:
    """Return the names that GitHub gives to a page's headings."""
    headings = re.findall(r"^#+ (.+)$", page.read_text(encoding="utf-8"), re.MULTILINE)
    return {re.sub(r"[^\w\- ]", "", each.lower()).replace(" ", "-") for each in headings}


@pytest.mark.parametrize("page", USED, ids=lambda page: page.relative_to(ROOT).as_posix())
def test_links_lead_somewhere(page):
    for link in re.findall(r"\]\(([^)\s]+)\)", page.read_text(encoding="utf-8")):
        if link.startswith("http"):
            continue
        path, _, anchor = link.partition("#")
        target = (page.parent / path).resolve() if path else page
        assert target.exists(), link
        assert not anchor or anchor in _anchors(target), link


def test_the_version_is_the_same_everywhere():
    """Except while the next one is being developed, when people still install the last one."""
    if "dev" in __version__:
        return
    for file, before in {
        "pyproject.toml": 'version = "',
        "docker-compose.yml": "tablesleuth-backend:${TABLESLEUTH_VERSION:-",
        "./docker-compose.yml": "tablesleuth-frontend:${TABLESLEUTH_VERSION:-",
        "README.md": "--branch v",
        "docs/setup.md": "--detach v",
        "CHANGELOG.md": "## [",
    }.items():
        text = (ROOT / file).read_text(encoding="utf-8")
        assert re.search(rf"{re.escape(before + __version__)}\b", text), file


def test_every_setting_in_the_guide_exists():
    guide = (ROOT / "docs/setup.md").read_text(encoding="utf-8")
    example = (ROOT / ".env.example").read_text(encoding="utf-8")
    known = set(re.findall(r"^(?:# )?([A-Z_]+)=", example, re.MULTILINE))
    named = set(re.findall(r"^    ([A-Z_]+)=", guide, re.MULTILINE))
    named |= set(re.findall(r"`([A-Z]+_[A-Z_]+)`", guide))
    assert named <= known
    assert len(named) > 8
