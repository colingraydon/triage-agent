"""Remembers every issue examined, in one JSON file.

The file is public (it lives on a branch of a public repo), so it holds only
issue names, scores and dates."""

import json
from datetime import date, timedelta
from pathlib import Path

from .models import Issue

KEEP_DAYS = 120  # rejected issues are far outside the review window by then


class Store:
    def __init__(self, path: Path):
        self.path = path
        self.seen: dict[str, dict] = json.loads(path.read_text()) if path.exists() else {}

    def should_examine(self, issue: Issue) -> bool:
        """New to us, or rejected earlier and since given a beginner label.
        An issue that has been emailed never comes back."""
        entry = self.seen.get(issue.key)
        if entry is None:
            return True
        return not entry["emailed"] and issue.beginner and not entry["beginner"]

    def record(self, issue: Issue, score: int, emailed: bool, today: date | None = None) -> None:
        self.seen[issue.key] = {
            "examined": (today or date.today()).isoformat(), "score": score,
            "beginner": issue.beginner, "emailed": emailed,
        }

    def unmark(self, keys: list[str]) -> None:
        """Forget issues whose email failed, so that the next run tries again."""
        for key in keys:
            self.seen.pop(key, None)

    def save(self, today: date | None = None) -> None:
        cutoff = ((today or date.today()) - timedelta(days=KEEP_DAYS)).isoformat()
        kept = {k: v for k, v in self.seen.items() if v["emailed"] or v["examined"] >= cutoff}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # One issue per line keeps the branch's diffs readable.
        lines = ",\n".join(f"{json.dumps(k)}: {json.dumps(kept[k])}" for k in sorted(kept))
        self.path.write_text("{\n" + lines + "\n}\n" if kept else "{}\n")
