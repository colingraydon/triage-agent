# triage-agent

Every day this finds new open source issues that would make an easy first PR, and emails the ones that pass a strict bar. If nothing passes, it sends nothing. It only rates issues; it never tries to solve them.

## How it works

1. **List** (`triage/github.py`): reads recent open issues from the repositories in `config.yaml`.
2. **Filter** (`triage/filters.py`): drops issues that are assigned, old, debated, already have a PR or a `/assign`-style claim, or were examined before. This uses no Claude usage.
3. **Rate** (`triage/classify.py`): a Claude Code orchestrator starts one subagent per batch of issues. Each issue gets two scores: `confidence` (is it small, clear and doable?) and `mergeability` (would an outsider's PR merge without a fight?). The instructions are in `triage/prompts/`.
4. **Decide** (`triage/scoring.py`): averages the two and adds a small bonus for newer issues and better-known repositories. An issue that someone has claimed or been invited to fix, needs maintainer buy-in or can't be reproduced is never emailed.
5. **Record** (`triage/store.py`): saves every examined issue to `state.json` on the `state` branch, before the email goes out, so an issue is never emailed twice.
6. **Email** (`triage/emailer.py`): SMTP.

A rejected issue is looked at again only if a maintainer later gives it a beginner label.

## Schedule

It runs once a day, at noon New York time or as soon after as GitHub allows, with the aim of emailing by 6pm. GitHub can start scheduled workflows hours late, so the workflow asks to be woken every half hour, and the first wake-up after noon does the work (`triage/schedule.py`). One that comes after 9am waits for noon. The others stop after a few seconds.

## Cost

GitHub Actions is free for public repositories. Claude Code signs in with a Claude subscription token, so there is no API bill, but each run uses some of the subscription's limits. `max_issues_per_run` in `config.yaml` controls how much.

## Setup

Add these repository secrets (Settings > Secrets and variables > Actions):

| Secret | Value |
| --- | --- |
| `CLAUDE_CODE_OAUTH_TOKEN` | from `claude setup-token`; lasts one year |
| `SMTP_HOST`, `SMTP_PORT` | `smtp.gmail.com`, `587` |
| `SMTP_USER`, `SMTP_PASSWORD` | Gmail address and an [app password](https://myaccount.google.com/apppasswords) |
| `EMAIL_TO` | where to send the digest |

Then run **Daily triage** from the Actions tab with mode `test-email`.

## Run it locally

Needs `gh` and `claude`, both signed in.

```sh
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m triage run --limit 12   # writes out/digest.html, sends nothing
.venv/bin/python -m pytest
```

## Tuning

Everything is in `config.yaml`. For more emails, lower `thresholds`. The run's log lists every issue with its scores and the reason it was ruled out.
