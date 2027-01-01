import json

import pytest

from triage.github import GitHub

LABELS = ["good first issue"]


def listed(number, labels=(), locked=False, assignees=0):
    return {"id": f"id{number}", "number": number, "title": "t", "createdAt": "2026-12-20T10:00:00Z",
            "locked": locked, "labels": {"nodes": [{"name": n} for n in labels]},
            "assignees": {"totalCount": assignees}, "comments": {"totalCount": 2}}


@pytest.fixture
def github():
    return GitHub(token="fake")


def answer(github, monkeypatch, data):
    monkeypatch.setattr(github, "_query", lambda query, variables: data)


def test_listing_merges_both_lists_and_skips_locked(github, monkeypatch):
    answer(github, monkeypatch, {"repository": {
        "recent": {"nodes": [listed(1, assignees=1), listed(2, ["Good First Issue"]), listed(3, locked=True)]},
        "beginner": {"nodes": [listed(2, ["Good First Issue"])]},
    }})
    issues = {i.number: i for i in github.list_issues("a/b", 2, LABELS, beginner_only=False)}
    assert set(issues) == {1, 2}
    assert issues[1].assigned and not issues[1].beginner
    assert issues[2].beginner and issues[2].tier == 2
    assert issues[2].url == "https://github.com/a/b/issues/2"
    assert [i.number for i in github.list_issues("a/b", 2, LABELS, beginner_only=True)] == [2]


def test_details_cover_linked_prs_and_deleted_users(github, monkeypatch):
    answer(github, monkeypatch, {"repository": {"recent": {"nodes": [listed(1), listed(2)]},
                                                "beginner": {"nodes": []}}})
    issues = github.list_issues("a/b", 1, LABELS, beginner_only=False)

    def event(state, repo):
        return {"source": {"state": state, "repository": {"nameWithOwner": repo}}}

    answer(github, monkeypatch, {"nodes": [None, {
        "id": "id1", "body": None, "author": None, "authorAssociation": "NONE",
        "comments": {"nodes": [{"author": None, "authorAssociation": "MEMBER",
                                "createdAt": "2026-12-21T00:00:00Z", "body": "PR welcome"}]},
        "closedByPullRequestsReferences": {"nodes": [{"state": "CLOSED"}]},
        # A PR in the same repo counts. One in a fork, or a mention from an issue, doesn't.
        "timelineItems": {"nodes": [event("OPEN", "a/b"), event("MERGED", "fork/b"), {"source": {}}]},
        "repository": {"nameWithOwner": "a/b"},
    }]})
    [detailed] = github.add_details(issues)
    assert detailed.number == 1 and detailed.body == "" and detailed.author == "ghost"
    assert detailed.linked_prs == ["CLOSED", "OPEN"]
    assert detailed.comments == [{"author": "ghost", "role": "MEMBER", "date": "2026-12-21", "text": "PR welcome"}]


def config(*repos):
    return {"repos": {1: list(repos)}, "beginner_labels": LABELS}


def test_one_broken_repo_is_reported_but_most_broken_stops_the_run(github, monkeypatch):
    def fetch(repo, *args):
        if repo.startswith("bad"):
            raise RuntimeError("boom")
        return [repo]

    monkeypatch.setattr(github, "list_issues", fetch)
    assert github.list_all(config("a/b", "c/d", "bad/x")) == (["a/b", "c/d"], ["bad/x"])
    with pytest.raises(RuntimeError, match="2 of 3"):
        github.list_all(config("a/b", "bad/x", "bad/y"))


class Reply:
    def __init__(self, status, text="{}", headers=None):
        self.status_code, self.text, self.headers, self.ok = status, text, headers or {}, status < 400

    def json(self):
        return json.loads(self.text)


@pytest.fixture
def replies(github, monkeypatch):
    """Queue up HTTP replies. Returns (queue, list of waits)."""
    queue, waits = [], []
    monkeypatch.setattr(github.session, "post", lambda *a, **k: queue.pop(0))
    monkeypatch.setattr("triage.github.time.sleep", waits.append)
    return queue, waits


def test_throttled_requests_are_retried(github, replies):
    queue, waits = replies
    queue += [Reply(403), Reply(200, '{"errors": [{"message": "You have exceeded a secondary rate limit"}]}'),
              Reply(429, headers={"Retry-After": "300"}), Reply(200, '{"data": 1}')]
    assert github._query("q", {}) == 1
    assert waits == [60, 120, 300]


def test_giving_up_says_what_github_said(github, replies):
    queue, waits = replies
    queue += [Reply(403, "slow down")] * 4
    with pytest.raises(RuntimeError, match="403: slow down"):
        github._query("q", {})
    assert len(waits) == 3


def test_other_errors_are_not_retried(github, replies):
    queue, waits = replies
    queue.append(Reply(401, "bad credentials"))
    with pytest.raises(RuntimeError, match="401"):
        github._query("q", {})
    assert waits == []
