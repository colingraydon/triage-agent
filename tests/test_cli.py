"""The whole run, with GitHub, Claude and SMTP faked."""

import copy
import json

import pytest

from tests.test_triage import CONFIG, issue, rating
from triage import __main__ as cli
from triage import emailer
from triage.store import Store


@pytest.fixture
def world(tmp_path, monkeypatch):
    """Two issues, one good and one weak. Returns a function that does a run."""
    good, weak = issue(1), issue(2)
    asked = []

    class FakeGitHub:
        def list_all(self, config):
            return [good, weak], []

        def add_details(self, page):
            return page

    def fake_classify(chosen, config):
        asked.append([i.number for i in chosen])
        ratings = {good.key: rating(), weak.key: rating(confidence=20)}
        return {i.key: ratings[i.key] for i in chosen}

    monkeypatch.setattr(cli, "OUT", tmp_path / "out")
    monkeypatch.setattr(cli, "GitHub", FakeGitHub)
    monkeypatch.setattr(cli, "classify", fake_classify)

    def run(**overrides):
        cli.run(copy.deepcopy(CONFIG) | overrides, Store(tmp_path / "state.json"), None)
        return json.loads((tmp_path / "out" / "digest.json").read_text())["keys"], asked[-1]

    return run


def test_second_run_does_not_repeat_anything(world):
    assert world() == (["etcd-io/etcd#1"], [1, 2])
    assert world() == ([], [])


def test_good_issue_over_the_email_cap_waits_for_the_next_run(world):
    assert world(max_per_email=0) == ([], [1, 2])
    assert world() == (["etcd-io/etcd#1"], [1])


def test_nothing_good_sends_nothing_unless_testing(world, monkeypatch):
    sent = []
    monkeypatch.setattr(cli.emailer, "send", lambda subject, text, html: sent.append(subject))
    world()
    cli.send(test=False)
    world()
    cli.send(test=False)
    assert sent == ["Good first PRs: etcd-io/etcd#1"]
    cli.send(test=True)
    assert sent[1:] == ["[TEST] No low-hanging issues today"]


def test_email_is_encrypted_and_addressed(monkeypatch):
    calls = []

    class FakeSMTP:
        def __init__(self, host, port, timeout):
            calls.append((host, port))

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            pass

        def starttls(self):
            calls.append("tls")

        def login(self, user, password):
            calls.append("login")

        def send_message(self, msg):
            calls.append((msg["To"], msg["Subject"], msg.is_multipart()))

    monkeypatch.setattr(emailer.smtplib, "SMTP", FakeSMTP)
    for name, value in {"SMTP_HOST": "smtp.example.com", "SMTP_PORT": "", "SMTP_USER": "me@example.com",
                        "SMTP_PASSWORD": "pw", "EMAIL_TO": "you@example.com"}.items():
        monkeypatch.setenv(name, value)
    emailer.send("Hi", "text", "<p>html</p>")
    assert calls == [("smtp.example.com", 587), "tls", "login", ("you@example.com", "Hi", True)]
