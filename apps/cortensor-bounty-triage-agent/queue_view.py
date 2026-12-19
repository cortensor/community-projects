"""Render the validated queue as a portable HTML file without scripts."""

from collections import Counter
from html import escape
from pr_references import reference_status
from triage_queue import ACTIONS, ROOT, demo, rank


def sdk_script(row):
    """Link the project's own OpenMinion reports to the matching offline checks."""
    if row["repo"].casefold() != "openminion/openminion":
        return ""
    number = row["number"]
    if number in (1218, *range(1233, 1241), 1260):
        script = "repro_sdk_matrix.py"
    elif 1261 <= number <= 1270:
        script = "repro_pr_review.py"
    else:
        return ""
    return script


def sdk_check(row):
    script = sdk_script(row)
    if not script:
        return ""
    return (
        f"<p>Offline SDK check · <code>python {script}</code> · "
        f"Find <code>#{row['number']}</code> in the output.</p>"
    )


def render_queue(rows):
    cards = []
    counts = Counter()
    first = {}
    for i, row in enumerate(rows, 1):
        action = row["action"]
        counts[action] += 1
        first.setdefault(action, i)
        label = escape(action)
        url = escape(row["url"])
        if not url.startswith("https://github.com/"):
            raise ValueError("Expected a GitHub issue link")
        history = row["history"] + [row]
        trail = " → ".join(r["verdict"] for r in history)
        references = ""
        if "timeline" in row:
            audit = row["timeline"]
            links = [
                f'<a href="https://github.com/{escape(row["repo"])}/pull/{ref["number"]}">PR #{ref["number"]} · {escape(reference_status(ref))} ↗</a>'
                for ref in audit["references"]
            ]
            summary = " / ".join(links) or "No same-repository PR mention found"
            references = f"<p>{summary}<br><code>Timeline {escape(audit['checked_at'])} · External PRs excluded {audit['external_pr_count']}</code></p>"
        discussion = " · ".join(
            f'<a href="{escape(link["url"])}">{escape(link["label"])} ↗</a>'
            for link in row.get("discussion", [])
        )
        if discussion:
            discussion = f"<p>{discussion}</p>"
        change = ""
        if row["history"]:
            previous = row["history"][-1]
            change = (
                f'<p class="change"><b>Since previous capture</b><br>'
                f'Owners {len(previous["owners"])} → {len(row["owners"])} · '
                f'Comments {previous["comments"]} → {row["comments"]} · '
                f'Signals {previous["signals"]} → {row["signals"]}<br>'
                f'Model {escape(previous["verdict"])} → {escape(row["verdict"])} · '
                f'Action {escape(previous["action"])} → {label}</p>'
            )
        proof = []
        for r in reversed(history):
            owners = ", ".join("@" + x for x in r["owners"]) or "Unassigned"
            proof.append(f"""<section>
            <b>{escape(r["verdict"])}</b> · {escape(r["state"])} · {escape(owners)} · {r["comments"]} comments · {r["signals"]} signals
            <p>{escape(r["summary"])}</p>
            <code>{escape(r["captured"])} · Run {escape(r["run_id"])}</code></section>""")
        cards.append(f"""<article id="item-{i}" class="stage{list(ACTIONS).index(action)}">
        <div><span>{i:02d}</span><strong>{label}</strong></div>
        <div><a href="{url}">{escape(row["repo"])} #{row["number"]} ↗</a>
        <h2>{escape(row["title"])}</h2>
        <p><b>Rule</b> · {escape(row["rule_basis"])}</p>
        <p><b>Next step</b> · {escape(row["reason"])}</p>
        {discussion}{change}{sdk_check(row)}{references}<details><summary>Model evidence · {escape(trail)}</summary>{"".join(proof)}</details></div>
        </article>""")
    total = sum(len(row["history"]) + 1 for row in rows)
    jumps = "".join(
        f'<a href="#item-{first[action]}">{escape(action)} ({counts[action]})</a>'
        for action in ACTIONS
        if counts[action]
    )
    issues = "issue" if len(rows) == 1 else "issues"
    snapshots = "snapshot" if total == 1 else "snapshots"
    return (
        """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Contributor queue · Cortensor</title>
<style>
*{box-sizing:border-box}body{margin:0 auto;padding:44px 22px 70px;max-width:970px;background:#f4f6f3;color:#162c2c;font:16px/1.5 system-ui,sans-serif}
header{padding:30px 34px;background:#103836;color:#edf7ef;border-radius:18px;margin-bottom:20px}
small{color:#a1e1c1;font-weight:bold;letter-spacing:2px}h1{font-size:clamp(30px,5vw,46px);margin:10px 0;letter-spacing:-1.4px}
header p{max-width:680px;color:#d0e8df}article{display:grid;grid-template-columns:165px 1fr;gap:16px;background:white;border:1px solid #dce4dd;border-radius:15px;margin:12px 0;padding:24px;overflow-wrap:anywhere}
span{font:14px monospace;color:#5d706c;margin-right:10px}strong{font-size:13px;border-radius:6px;padding:6px 9px;background:#d5f4de;color:#145834}
.stage1 strong{color:#7c4b06;background:#fff0c7}.stage2 strong{color:#244794;background:#e6efff}.stage3 strong{color:#445360;background:#ecf0f3}
h2{font-size:18px;line-height:1.35;margin:7px 0}p{margin:8px 0 13px}a,summary{color:#12675e;font-size:14px;font-weight:600}summary{cursor:pointer}
.change{background:#eaf4f0;padding:12px 15px;border-radius:9px;font-size:14px}
section{border-left:3px solid #90bcac;padding:5px 14px;margin-top:15px;font-size:14px}code,footer{font-size:12px;color:#49665d}footer{padding:12px}
nav{display:flex;flex-wrap:wrap;gap:8px;margin-top:16px}
nav a{background:#22504c;color:#ecfff9;border:1px solid #62958a;border-radius:8px;padding:10px 13px;text-decoration:none}
nav a:hover,nav a:focus-visible{background:#346960;text-decoration:underline}
article{scroll-margin-top:16px}article:target{outline:3px solid #268571}
@media(max-width:660px){article{grid-template-columns:1fr;padding:18px}body{padding:16px}header{padding:22px}}
</style><header id="actions"><small>CORTENSOR &nbsp; / &nbsp; OPENMINION</small>
<h1>Contributor queue</h1>
<p>Choose an action to jump to its first issue. Expand model evidence to compare ownership and prior decisions. Confirm scope with maintainers before coding.</p>
"""
        + f"<b>{len(rows)} {issues} · {total} verified {snapshots} · Offline replay</b>"
        + f'<nav aria-label="Jump to action">{jumps}</nav></header>'
        + "".join(cards)
        + """
<footer><a href="#actions">Back to actions ↑</a><p>Actions use repository labels, optional PR references and a local priority rule. A reference alone does not prove ownership. Model verdicts cover competition only. Issue and PR links open GitHub. Replay checks consistency only.</p></footer></html>
"""
    )


if __name__ == "__main__":
    (ROOT / "queue.html").write_text(
        render_queue(rank(demo())), encoding="utf8", newline="\n"
    )
