"""Find new issues that would make an easy first PR.

    python -m triage run       find, rate and record issues; write the digest to out/
    python -m triage send      email the digest in out/, if it has anything in it
    python -m triage unmark    after a failed send, let those issues be tried again

They are separate so that the workflow can save the record of emailed issues
before it sends the email. That way no issue is ever emailed twice.
"""

import argparse
import json
import logging
from pathlib import Path

import yaml

from . import digest, emailer
from .classify import classify
from .filters import shortlist
from .github import GitHub
from .scoring import final_score, should_email, vetoes
from .store import Store

log = logging.getLogger("triage")
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "out"


def run(config: dict, store: Store, limit: int | None) -> None:
    if limit:
        config["filters"]["max_issues_per_run"] = limit
    github = GitHub()
    issues, failed = github.list_all(config)
    chosen = shortlist(issues, config, store, github.add_details)
    log.info("%d open issues listed, %d chosen for review, %d repos failed", len(issues), len(chosen), len(failed))

    rated = []
    for key, rating in classify(chosen, config).items():
        issue = next(i for i in chosen if i.key == key)
        rated.append((issue, rating, final_score(issue, rating, config)))
    rated.sort(key=lambda r: -r[2])

    good = [r for r in rated if should_email(r[1], r[2], config)]
    picks = good[:config["max_per_email"]]
    picked = {r[0].key for r in picks}
    held_back = {r[0].key for r in good} - picked
    for issue, rating, score in rated:
        note = "  <- email" if issue.key in picked else "".join(f"  [{v}]" for v in vetoes(rating))
        log.info("%3d  confidence %3d  mergeability %3d  %s%s", score, rating.confidence, rating.mergeability,
                 issue.key, note)
        if issue.key not in held_back:  # held back by the email cap: rate it again tomorrow
            store.record(issue, score, emailed=issue.key in picked)
    store.save()

    OUT.mkdir(exist_ok=True)
    (OUT / "digest.html").write_text(digest.render_html(picks))
    (OUT / "digest.txt").write_text(digest.render_text(picks))
    (OUT / "digest.json").write_text(json.dumps({"subject": digest.subject(picks), "keys": sorted(picked)}))
    log.info("%d of %d issues are worth an email", len(picks), len(rated))


def send(test: bool) -> None:
    meta = json.loads((OUT / "digest.json").read_text())
    if not meta["keys"] and not test:
        log.info("nothing scored high enough; no email sent")
        return
    emailer.send(("[TEST] " if test else "") + meta["subject"],
                 (OUT / "digest.txt").read_text(), (OUT / "digest.html").read_text())
    log.info("email sent")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["run", "send", "unmark"])
    parser.add_argument("--state", type=Path, default=ROOT / "data" / "state.json")
    parser.add_argument("--limit", type=int, help="run: review at most this many issues")
    parser.add_argument("--test", action="store_true", help="send: mark it [TEST], and send even if it is empty")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    if args.command == "send":
        return send(args.test)
    store = Store(args.state)
    if args.command == "unmark":
        store.unmark(json.loads((OUT / "digest.json").read_text())["keys"])
        return store.save()
    run(yaml.safe_load((ROOT / "config.yaml").read_text()), store, args.limit)


if __name__ == "__main__":
    main()
