"""Provenance: real AI identities are AI, people's GitHub privacy emails are human."""

from __future__ import annotations

from pathlib import Path

import pytest

from originscan.config import load_agents_config
from originscan.provenance.git import CommitInfo
from originscan.provenance.reader import detect_origin

ROOT = Path(__file__).resolve().parents[1]
AGENTS = load_agents_config(ROOT / "config")
NAMES = [a.name for a in AGENTS.agents if a.name]
EMAILS = [e for a in AGENTS.agents for e in a.emails]


def commit(name: str, email: str, trailers: list[str] | None = None) -> CommitInfo:
    return CommitInfo(sha="abcdef123456", author_name=name, author_email=email,
                      message="change", trailers=trailers or [])


def origin(*commits: CommitInfo) -> str:
    return detect_origin(list(commits), agent_names=NAMES, agent_emails=EMAILS).origin


@pytest.mark.parametrize("email", [
    "125254345+Suharshit@users.noreply.github.com",  # GitHub privacy email (web-UI commits)
    "alice@example.com",
    "talbot@example.com",  # ends in "bot@" but is a person
])
def test_people_are_human(email: str) -> None:
    assert origin(commit("Alice", email)) == "human"


@pytest.mark.parametrize("trailer", [
    "Co-authored-by: Copilot <198982749+Copilot@users.noreply.github.com>",
    "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>",
    "Co-authored-by: Cursor Agent <cursoragent@cursor.com>",
    "Co-authored-by: copilot[bot] <copilot@github.com>",
    "Co-authored-by: Copilot <someone@example.com>",  # by name
])
def test_ai_co_authors_make_the_commit_ai(trailer: str) -> None:
    c = commit("Alice", "alice@example.com", [trailer])
    res = detect_origin([c], agent_names=NAMES, agent_emails=EMAILS)
    assert res.origin == "ai", res.evidence


def test_bot_accounts_and_agent_authors_are_ai() -> None:
    bot_email = "49699333+dependabot[bot]@users.noreply.github.com"
    assert origin(commit("dependabot[bot]", bot_email)) == "ai"
    assert origin(commit("Cursor Agent", "cursoragent@cursor.com")) == "ai"


def test_ai_function_later_edited_by_people_turns_human() -> None:
    ai = commit("Alice", "alice@example.com",
                ["Co-authored-by: Copilot <198982749+Copilot@users.noreply.github.com>"])
    people = [commit("Bob", "bob@example.com"), commit("Carol", "carol@example.com")]
    assert origin(ai, *people) == "human"  # 1 AI signal vs 3 human: majority human


def test_without_agents_list_copilot_noreply_is_no_longer_a_bot() -> None:
    # The old catch-all "noreply...github.com" rule is gone; identities come from agents.yaml.
    c = commit("Alice", "alice@example.com",
               ["Co-authored-by: Copilot <198982749+Copilot@users.noreply.github.com>"])
    assert detect_origin([c]).origin == "human"
    assert detect_origin([c], agent_names=NAMES, agent_emails=EMAILS).origin == "ai"
