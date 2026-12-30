"""Runs Claude Code headless: one orchestrator that hands batches of issues to
parallel classifier subagents and returns their ratings as validated JSON.

Signed in with CLAUDE_CODE_OAUTH_TOKEN (from `claude setup-token`), or with this
machine's Claude login, so it uses the subscription and never an API key.

Issue text is untrusted. The agents can therefore only read files in a temporary
directory that holds nothing else, they can't run commands or reach the network,
and their environment has no GitHub or email credentials in it."""

import json
import logging
import os
import subprocess
import tempfile
from pathlib import Path

from .models import Issue, Rating

log = logging.getLogger(__name__)
PROMPTS = Path(__file__).parent / "prompts"
BODY_CHARS, COMMENT_CHARS, TEXT_CHARS = 6000, 1000, 400

SCHEMA = {
    "type": "object",
    "required": ["ratings"],
    "properties": {"ratings": {"type": "array", "items": {
        "type": "object",
        "required": ["id", "confidence", "mergeability", "kind", "reproducible", "needs_buy_in",
                     "claimed", "claim_evidence", "effort", "summary", "why", "risks"],
        "properties": {
            "id": {"type": "string"},
            "confidence": {"type": "integer", "minimum": 0, "maximum": 100},
            "mergeability": {"type": "integer", "minimum": 0, "maximum": 100},
            "kind": {"type": "string"},
            "reproducible": {"type": "string", "enum": ["yes", "no", "not_applicable"]},
            "needs_buy_in": {"type": "boolean"},
            "claimed": {"type": "boolean"},
            "claim_evidence": {"type": "string"},
            "effort": {"type": "string"},
            "summary": {"type": "string"},
            "why": {"type": "string"},
            "risks": {"type": "string"},
        },
    }}},
}


def classify(issues: list[Issue], config: dict) -> dict[str, Rating]:
    """Rate the issues. Returns ratings by issue key; an issue can be missing if
    its subagent failed, and then it should be tried again on another day."""
    if not issues:
        return {}
    cfg = config["claude"]
    with tempfile.TemporaryDirectory() as tmp:
        cwd = Path(tmp).resolve()
        size = cfg["batch_size"]
        files = []
        for n, start in enumerate(range(0, len(issues), size), 1):
            path = cwd / f"batch-{n:02d}.json"
            path.write_text(json.dumps([dossier(i) for i in issues[start:start + size]], indent=1))
            files.append(path)
        proc = subprocess.run(_command(files, cfg), capture_output=True, text=True, cwd=cwd,
                              env=_environment(), timeout=cfg["timeout_seconds"])
    ratings = parse(proc.stdout, proc.stderr, proc.returncode, {i.key for i in issues})
    log.info("Claude rated %d of %d issues", len(ratings), len(issues))
    return ratings


def dossier(issue: Issue) -> dict:
    return {
        "id": issue.key,
        "title": issue.title,
        "age_days": round(issue.age_days(), 1),
        "labels": issue.labels,
        "author": f"{issue.author} ({issue.author_role})",
        "earlier_prs_closed_without_merging": issue.linked_prs.count("CLOSED"),
        "body": _clip(issue.body, BODY_CHARS),
        "total_comments": issue.comment_count,
        "latest_comments": [
            {"by": f"{c['author']} ({c['role']})", "date": c["date"], "text": _clip(c["text"], COMMENT_CHARS)}
            for c in issue.comments
        ],
    }


def _command(files: list[Path], cfg: dict) -> list[str]:
    agents = {"classifier": {
        "description": "Rates one batch file of GitHub issues.",
        "prompt": (PROMPTS / "classifier.md").read_text(),
        "tools": ["Read"],
        "model": cfg["classifier_model"],
    }}
    prompt = (PROMPTS / "orchestrator.md").read_text().format(batches="\n".join(f"- {f}" for f in files))
    return ["claude", "-p", prompt,
            "--model", cfg["orchestrator_model"],
            "--agents", json.dumps(agents),
            "--restricted", "--strict-mcp-config",
            "--tools", "Agent,Read",
            "--allowedTools", "Agent(classifier)",
            "--permission-prompts", "none",
            "--no-session-persistence",
            "--output-format", "json",
            "--json-schema", json.dumps(SCHEMA)]


def _environment() -> dict[str, str]:
    keep = ("PATH", "HOME", "USER", "LANG", "TMPDIR", "SHELL", "CLAUDE_CODE_OAUTH_TOKEN")
    return {k: os.environ[k] for k in keep if os.environ.get(k)}


def parse(stdout: str, stderr: str, returncode: int, expected: set[str]) -> dict[str, Rating]:
    try:
        envelope = json.loads(stdout)
    except ValueError:
        raise RuntimeError(f"claude exited with {returncode}: {(stderr or stdout).strip()[-300:]}") from None
    if returncode != 0 or envelope.get("is_error"):
        raise RuntimeError(f"claude failed: {str(envelope.get('result') or envelope.get('subtype'))[:300]}")
    for model, use in (envelope.get("modelUsage") or {}).items():
        log.info("%s: %d input, %d cached, %d output tokens", model,
                 use.get("inputTokens", 0) + use.get("cacheCreationInputTokens", 0),
                 use.get("cacheReadInputTokens", 0), use.get("outputTokens", 0))
    ratings = {}
    for item in (envelope.get("structured_output") or {}).get("ratings", []):
        item = dict(item)
        key = item.pop("id")
        if key not in expected:
            continue
        for name in ("summary", "why", "risks", "kind", "effort", "claim_evidence"):
            item[name] = _clip(" ".join(item[name].split()), TEXT_CHARS)
        ratings[key] = Rating(**{name: item[name] for name in Rating.__dataclass_fields__})
    if not ratings:
        raise RuntimeError("claude returned no usable ratings")
    return ratings


def _clip(text: str, limit: int) -> str:
    """Cut the middle out of long text. Offers to send a PR are usually at the end."""
    if len(text) <= limit:
        return text
    tail = limit // 3
    return text[:limit - tail] + " [cut] " + text[-tail:]
