"""Free checks that run before Claude sees anything."""

import re
from datetime import datetime

from .models import Issue
from .store import Store


# Comments that ask a project's bot for the issue: "/assign", "/take", "take", ".take"
CLAIM_COMMAND = re.compile(r"^\s*(/(assign|take|claim)\b.*|[./]?take)\s*$", re.IGNORECASE | re.MULTILINE)


def worth_listing(issue: Issue, config: dict, store: Store, now: datetime | None = None) -> bool:
    limits = config["filters"]
    max_age = limits["beginner_label_days"] if issue.beginner else limits["new_issue_days"]
    if issue.age_days(now) > max_age or issue.assigned or issue.comment_count > limits["max_comments"]:
        return False
    labels = [label.lower() for label in issue.labels]
    if any(word in label for word in config["skip_label_words"] for label in labels):
        return False
    return store.should_examine(issue)


def is_taken(issue: Issue) -> bool:
    """Someone has a PR open or merged for it, or has claimed it with a bot command.
    Claims in plain words are left to the classifier."""
    return (any(state in ("OPEN", "MERGED") for state in issue.linked_prs)
            or any(CLAIM_COMMAND.search(c["text"]) for c in issue.comments))


def review_order(issues: list[Issue]) -> list[Issue]:
    """Beginner-labelled issues first. Then each repo's best issue, then each
    repo's second best, and so on, so that busy repos can't crowd out the rest."""
    def key(issue: Issue) -> tuple:
        is_bug = any("bug" in label.lower() for label in issue.labels)
        return not is_bug, issue.tier, -issue.created_at.timestamp()

    turn: dict[str, int] = {}
    ranked = []
    for issue in sorted(issues, key=key):
        turn[issue.repo] = turn.get(issue.repo, 0) + 1
        ranked.append(((not issue.beginner, turn[issue.repo], *key(issue)), issue))
    return [issue for _, issue in sorted(ranked, key=lambda pair: pair[0])]


def shortlist(issues: list[Issue], config: dict, store: Store, add_details, now=None) -> list[Issue]:
    """Pick the issues for this run, fetching details a page at a time until it is full."""
    limits = config["filters"]
    queue = review_order([i for i in issues if worth_listing(i, config, store, now)])
    chosen: list[Issue] = []
    per_repo: dict[str, int] = {}
    page_size = 25
    while queue and len(chosen) < limits["max_issues_per_run"]:
        page, rest = [], []
        for issue in queue:
            full = per_repo.get(issue.repo, 0) >= limits["max_per_repo_per_run"]
            if full:
                continue
            (page if len(page) < page_size else rest).append(issue)
        if not page:
            break
        queue = rest
        for issue in add_details(page):
            if is_taken(issue) or len(chosen) >= limits["max_issues_per_run"]:
                continue
            if per_repo.get(issue.repo, 0) >= limits["max_per_repo_per_run"]:
                continue
            per_repo[issue.repo] = per_repo.get(issue.repo, 0) + 1
            chosen.append(issue)
    return chosen
