from html import escape

from .models import Issue, Rating

Pick = tuple[Issue, Rating, int]


def subject(picks: list[Pick]) -> str:
    if not picks:
        return "No low-hanging issues today"
    top = picks[0][0]
    more = f" and {len(picks) - 1} more" if len(picks) > 1 else ""
    return f"Good first PRs: {top.key}{more}"


def _facts(issue: Issue, r: Rating) -> str:
    age = issue.age_days()
    opened = "opened today" if age < 1 else f"opened {int(age)}d ago"
    return f"{r.kind} · {r.effort} · {opened} · {issue.comment_count} comments"


def render_text(picks: list[Pick]) -> str:
    lines = []
    for issue, r, score in picks:
        lines += [f"[{score}] {issue.title}", f"  {issue.key} | {_facts(issue, r)}",
                  f"  Confidence {r.confidence}, mergeability {r.mergeability}",
                  f"  {r.summary}", f"  Why: {r.why}", f"  Risks: {r.risks}", f"  Claims: {r.claim_evidence}", f"  {issue.url}", ""]
    return "\n".join(lines) or "Nothing scored high enough.\n"


def render_html(picks: list[Pick]) -> str:
    parts = ['<div style="font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif;'
             'max-width:680px;margin:0 auto;color:#1a1a1a;font-size:14px;line-height:1.45;">']
    for issue, r, score in picks:
        parts.append(
            '<div style="margin:0 0 24px;">'
            f'<a href="{escape(issue.url, quote=True)}" style="font-size:16px;font-weight:600;color:#0b57d0;'
            f'text-decoration:none;">{escape(issue.title)}</a><br>'
            f'<span style="color:#555;font-size:13px;">{escape(issue.key)} · {escape(_facts(issue, r))}</span><br>'
            f'<span style="font-size:13px;"><b>Score {score}</b> · confidence {r.confidence} · '
            f'mergeability {r.mergeability}</span>'
            f'<div style="margin-top:6px;">{escape(r.summary)}</div>'
            f'<div style="margin-top:4px;"><b>Why:</b> {escape(r.why)}</div>'
            f'<div style="margin-top:4px;"><b>Risks:</b> {escape(r.risks)}</div>'
            f'<div style="margin-top:4px;"><b>Claims:</b> {escape(r.claim_evidence)}</div></div>'
        )
    if not picks:
        parts.append("<p>Nothing scored high enough.</p>")
    return "\n".join(parts + ["</div>"])
