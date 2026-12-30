import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest
import yaml

from triage import digest
from triage.classify import _environment, parse
from triage.filters import is_taken, review_order, shortlist, worth_listing
from triage.models import Issue, Rating
from triage.scoring import final_score, should_email
from triage.store import Store

CONFIG = yaml.safe_load((Path(__file__).parent.parent / "config.yaml").read_text())
NOW = datetime.now(timezone.utc)


def issue(number=1, days=1, **kw):
    base = dict(node_id=str(number), repo="etcd-io/etcd", number=number, title="Bug", labels=[], tier=1,
                created_at=NOW - timedelta(days=days), comment_count=0, assigned=False)
    return Issue(**(base | kw))


def rating(**kw):
    base = dict(confidence=90, mergeability=90, kind="bug", reproducible="yes", needs_buy_in=False,
                claimed=False, claim_evidence="None found", effort="hours", summary="s", why="w", risks="r")
    return Rating(**(base | kw))


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "state.json")


def test_repo_list_is_well_formed():
    repos = [r for names in CONFIG["repos"].values() for r in names]
    assert len(repos) == len({r.lower() for r in repos})
    assert all(r.count("/") == 1 for r in repos)
    assert set(CONFIG["beginner_label_only"]) <= set(repos)


@pytest.mark.parametrize("kw,ok", [
    ({}, True), ({"days": 20}, False), ({"days": 20, "beginner": True}, True), ({"assigned": True}, False),
    ({"comment_count": 13}, False), ({"labels": ["kind/Proposal"]}, False),
])
def test_free_filters(kw, ok, store):
    assert worth_listing(issue(**kw), CONFIG, store) is ok


def test_emailed_issue_never_comes_back(store):
    store.record(issue(), 90, emailed=True)
    store.save(today=date.today() + timedelta(days=1000))
    assert not Store(store.path).should_examine(issue(beginner=True))


def test_rejected_issue_comes_back_only_with_a_new_beginner_label(store):
    store.record(issue(), 40, emailed=False)
    assert not store.should_examine(issue())
    assert store.should_examine(issue(beginner=True))
    store.record(issue(beginner=True), 40, emailed=False)
    assert not store.should_examine(issue(beginner=True))


def test_failed_email_is_retried(store):
    store.record(issue(), 90, emailed=True)
    store.unmark([issue().key])
    assert store.should_examine(issue())


def test_shortlist_respects_caps_and_skips_taken_issues(store):
    many = [issue(n) for n in range(30)] + [issue(n, repo="a/b") for n in range(100, 103)]
    many[-1].linked_prs = ["OPEN"]
    many[-2].linked_prs = ["CLOSED"]
    chosen = shortlist(many, CONFIG, store, lambda page: page)
    assert sum(i.repo == "etcd-io/etcd" for i in chosen) == CONFIG["filters"]["max_per_repo_per_run"]
    assert {i.number for i in chosen if i.repo == "a/b"} == {100, 101}


def test_busy_repos_do_not_crowd_out_the_rest():
    busy = [issue(n) for n in range(10)]
    order = review_order(busy + [issue(50, repo="a/b", tier=3)])
    assert order[1].repo == "a/b"


def test_newer_issues_score_higher():
    r = rating(confidence=80, mergeability=80)
    assert final_score(issue(days=1), r, CONFIG) > final_score(issue(days=5), r, CONFIG) \
        > final_score(issue(days=30), r, CONFIG)


@pytest.mark.parametrize("kw,ok", [
    ({}, True), ({"claimed": True}, False), ({"needs_buy_in": True}, False), ({"reproducible": "no"}, False),
    ({"mergeability": 60, "confidence": 100}, False), ({"confidence": 60, "mergeability": 100}, False),
])
def test_what_gets_emailed(kw, ok):
    r = rating(**kw)
    assert should_email(r, final_score(issue(), r, CONFIG), CONFIG) is ok


def test_parse_ignores_unknown_issues_and_reports_failures():
    items = [{"id": k, **vars(rating())} for k in ("a/b#1", "evil/repo#2")]
    out = json.dumps({"is_error": False, "structured_output": {"ratings": items}})
    assert list(parse(out, "", 0, {"a/b#1"})) == ["a/b#1"]
    for bad in ('{"is_error": true, "result": "limit reached"}', '{"structured_output": {"ratings": []}}', ""):
        with pytest.raises(RuntimeError):
            parse(bad, "", 0, {"a/b#1"})


def test_agents_get_no_other_credentials(monkeypatch):
    for name in ("GITHUB_TOKEN", "SMTP_PASSWORD", "ANTHROPIC_API_KEY"):
        monkeypatch.setenv(name, "secret")
    assert "secret" not in _environment().values()


def test_digest_escapes_html():
    html = digest.render_html([(issue(title="<script>"), rating(why="<b>"), 90)])
    assert "<script>" not in html and "&lt;script&gt;" in html and "&lt;b&gt;" in html


@pytest.mark.parametrize("text,taken", [
    ("/assign", True), ("I'd like this one.\n/assign @me", True), ("take", True), (".take", True),
    ("/unassign", False), ("I'll take a look at the logs", False), ("see src/assign", False),
])
def test_bot_command_claims(text, taken):
    comment = {"author": "a", "role": "NONE", "date": "2026-12-20", "text": text}
    assert is_taken(issue(comments=[comment])) is taken
