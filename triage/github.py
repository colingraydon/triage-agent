"""Reads issues from GitHub's GraphQL API, in two steps to stay within the
1,000 points an hour that a workflow's own token gets: a cheap listing of every
repository, then the full text of only the issues worth a look."""

import logging
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from .models import Issue

log = logging.getLogger(__name__)
API = "https://api.github.com/graphql"

LIST_QUERY = """
query($owner: String!, $name: String!, $labels: [String!]) {
  repository(owner: $owner, name: $name) {
    recent: issues(first: 50, states: OPEN, orderBy: {field: CREATED_AT, direction: DESC}) { nodes { ...f } }
    beginner: issues(first: 30, states: OPEN, labels: $labels, orderBy: {field: CREATED_AT, direction: DESC}) { nodes { ...f } }
  }
}
fragment f on Issue {
  id number title createdAt locked
  labels(first: 20) { nodes { name } }
  assignees { totalCount }
  comments { totalCount }
}"""

DETAIL_QUERY = """
query($ids: [ID!]!) {
  nodes(ids: $ids) {
    ... on Issue {
      id body authorAssociation author { login }
      comments(last: 12) { nodes { author { login } authorAssociation createdAt body } }
      closedByPullRequestsReferences(first: 10, includeClosedPrs: true) { nodes { state } }
      timelineItems(last: 30, itemTypes: [CROSS_REFERENCED_EVENT]) {
        nodes { ... on CrossReferencedEvent { source { ... on PullRequest { state repository { nameWithOwner } } } } }
      }
      repository { nameWithOwner }
    }
  }
}"""


class GitHub:
    def __init__(self, token: str | None = None):
        token = token or os.environ.get("GITHUB_TOKEN") or _gh_cli_token()
        self.session = requests.Session()
        retry = Retry(total=3, backoff_factor=2, status_forcelist=[502, 503, 504], allowed_methods=["POST"])
        self.session.mount("https://", HTTPAdapter(max_retries=retry))
        self.session.headers.update({"Authorization": f"bearer {token}", "User-Agent": "triage-agent"})

    def _query(self, query: str, variables: dict) -> dict:
        resp = self.session.post(API, json={"query": query, "variables": variables}, timeout=60)
        resp.raise_for_status()
        payload = resp.json()
        if payload.get("errors"):
            raise RuntimeError(payload["errors"][0].get("message", "GraphQL error"))
        return payload["data"]

    def list_issues(self, repo: str, tier: int, beginner_labels: list[str], beginner_only: bool) -> list[Issue]:
        owner, name = repo.split("/")
        data = self._query(LIST_QUERY, {"owner": owner, "name": name, "labels": beginner_labels})["repository"]
        nodes = data["beginner"]["nodes"] + ([] if beginner_only else data["recent"]["nodes"])
        wanted = {label.lower() for label in beginner_labels}
        issues = {}
        for n in nodes:
            if n["locked"]:
                continue
            labels = [label["name"] for label in n["labels"]["nodes"]]
            issues[n["number"]] = Issue(
                node_id=n["id"], repo=repo, number=n["number"], title=n["title"],
                created_at=datetime.fromisoformat(n["createdAt"].replace("Z", "+00:00")),
                labels=labels, comment_count=n["comments"]["totalCount"],
                assigned=n["assignees"]["totalCount"] > 0, tier=tier,
                beginner=any(label.lower() in wanted for label in labels),
            )
        return list(issues.values())

    def list_all(self, config: dict) -> tuple[list[Issue], list[str]]:
        """List every configured repo. Returns the issues and the repos that failed."""
        repos = [(repo, int(tier)) for tier, names in config["repos"].items() for repo in names]
        beginner_only = set(config.get("beginner_label_only", []))

        def fetch(item):
            repo, tier = item
            try:
                return repo, self.list_issues(repo, tier, config["beginner_labels"], repo in beginner_only)
            except Exception as exc:  # noqa: BLE001 - one broken repo must not stop the rest
                log.warning("%s: %s", repo, exc)
                return repo, None

        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(fetch, repos))
        failed = [repo for repo, found in results if found is None]
        if len(failed) > len(repos) / 2:
            raise RuntimeError(f"{len(failed)} of {len(repos)} repositories could not be read")
        return [issue for _, found in results for issue in found or []], failed

    def add_details(self, issues: list[Issue]) -> list[Issue]:
        """Fill in text, comments and linked PRs. Returns the issues that still exist."""
        by_id = {issue.node_id: issue for issue in issues}
        done = []
        for node in self._query(DETAIL_QUERY, {"ids": list(by_id)})["nodes"]:
            if not node:
                continue
            issue = by_id[node["id"]]
            issue.body = node["body"] or ""
            issue.author = (node["author"] or {}).get("login", "ghost")
            issue.author_role = node["authorAssociation"]
            issue.comments = [
                {"author": (c["author"] or {}).get("login", "ghost"), "role": c["authorAssociation"],
                 "date": c["createdAt"][:10], "text": c["body"]}
                for c in node["comments"]["nodes"]
            ]
            issue.linked_prs = [pr["state"] for pr in node["closedByPullRequestsReferences"]["nodes"]]
            for event in node["timelineItems"]["nodes"]:
                source = event.get("source") or {}
                if source.get("repository", {}).get("nameWithOwner") == node["repository"]["nameWithOwner"]:
                    issue.linked_prs.append(source["state"])
            done.append(issue)
        return done


def _gh_cli_token() -> str:
    """For local runs: borrow the GitHub CLI's login."""
    return subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, check=True).stdout.strip()
