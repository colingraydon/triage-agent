from dataclasses import dataclass, field
from datetime import datetime, timezone


@dataclass
class Issue:
    node_id: str
    repo: str
    number: int
    title: str
    created_at: datetime
    labels: list[str]
    comment_count: int
    assigned: bool
    tier: int
    beginner: bool = False      # has a label inviting newcomers
    # Filled in by the second, more expensive fetch:
    body: str = ""
    author: str = ""
    author_role: str = ""
    comments: list[dict] = field(default_factory=list)
    linked_prs: list[str] = field(default_factory=list)  # OPEN, MERGED or CLOSED

    @property
    def key(self) -> str:
        return f"{self.repo}#{self.number}"

    @property
    def url(self) -> str:
        return f"https://github.com/{self.repo}/issues/{self.number}"

    def age_days(self, now: datetime | None = None) -> float:
        return ((now or datetime.now(timezone.utc)) - self.created_at).total_seconds() / 86400


@dataclass
class Rating:
    """One subagent's verdict on one issue."""
    confidence: int
    mergeability: int
    kind: str
    reproducible: str           # yes, no or not_applicable
    needs_buy_in: bool
    claimed: bool
    claim_evidence: str
    effort: str
    summary: str
    why: str
    risks: str
