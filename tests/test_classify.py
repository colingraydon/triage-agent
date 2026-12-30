import json
import subprocess
from pathlib import Path

import pytest

from tests.test_triage import CONFIG, issue, rating
from triage import classify as c


def test_every_issue_lands_in_a_batch_and_agents_are_locked_down(monkeypatch):
    issues = [issue(n) for n in range(CONFIG["claude"]["batch_size"] + 1)]
    seen = {}

    def fake_run(cmd, cwd, env, **kwargs):
        seen["cmd"], seen["files"] = cmd, sorted(Path(cwd).iterdir())
        ids = [d["id"] for f in seen["files"] for d in json.loads(f.read_text())]
        ratings = [{"id": i, **vars(rating())} for i in ids]
        return subprocess.CompletedProcess(cmd, 0, json.dumps({"structured_output": {"ratings": ratings}}), "")

    monkeypatch.setattr(c.subprocess, "run", fake_run)
    assert set(c.classify(issues, CONFIG)) == {i.key for i in issues}
    cmd = seen["cmd"]
    assert len(seen["files"]) == 2 and all(str(f) in cmd[2] for f in seen["files"])
    assert {"--restricted", "--strict-mcp-config"} <= set(cmd)
    assert cmd[cmd.index("--tools") + 1] == "Agent,Read"
    assert json.loads(cmd[cmd.index("--agents") + 1])["classifier"]["tools"] == ["Read"]


def test_no_issues_means_no_claude_call(monkeypatch):
    monkeypatch.setattr(c.subprocess, "run", lambda *a, **k: pytest.fail("called claude"))
    assert c.classify([], CONFIG) == {}


def test_dossier_cuts_long_text():
    long = issue(body="x" * 10_000, linked_prs=["CLOSED", "CLOSED"],
                 comments=[{"author": "a", "role": "NONE", "date": "2026-12-20", "text": "y" * 5_000}])
    d = c.dossier(long)
    assert len(d["body"]) < c.BODY_CHARS + 10
    assert len(d["latest_comments"][0]["text"]) < c.COMMENT_CHARS + 10
    assert c.dossier(issue(body="x" * 10_000 + "I can send a PR"))["body"].endswith("I can send a PR")
    assert d["earlier_prs_closed_without_merging"] == 2
