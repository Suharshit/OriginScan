"""PR comment for the GitHub bot, rendered from a scan's ``report.json``.

One row per changed function (its final escalation step). Brand voice (docs/brand.md):
precise, brief, evidence first; CRITICAL only for vulnerable code.

- 🔴 / 🟢 verdict, with the CWE and a link to the flagged line;
- 🤖 AI / 👤 human / ❔ unknown: who wrote the function (commit trailers, bot authors);
- the context path, e.g. ``L1 → L2``, and how many runs agreed;
- a "why" section per function (origin evidence, why it read more code);
- tokens used against always reading the full repo slice (L3) for every function;
- a link to the dashboard page of this PR.

The hidden ``<!-- originscan -->`` marker lets the Action update one comment in place.

Public API: ``render_pr_comment(report, ...) -> str``.
"""

from __future__ import annotations

from collections import OrderedDict
from pathlib import PurePosixPath
from typing import Any

MARKER = "<!-- originscan -->"
_ORIGIN = {"ai": "🤖 AI", "human": "👤 Human"}
_LEVEL_TEXT = {"L1": "the function", "L2": "the whole file", "L3": "the connected code"}


def _final_steps(report: dict[str, Any]) -> OrderedDict[str, list[dict[str, Any]]]:
    steps: OrderedDict[str, list[dict[str, Any]]] = OrderedDict()
    for r in report.get("results", []):
        steps.setdefault(r["slot_id"], []).append(r)
    return steps


def _agree(conf: float, k: int) -> str:
    if k <= 1:
        return f"{conf:.0%}"
    n = round(conf * k)
    return f"{n}/{k} runs agree"


def summarize(report: dict[str, Any]) -> dict[str, Any]:
    """Per-function view and totals; shared by the comment and the dashboard upload."""
    k = int((report.get("detector") or {}).get("k") or 1)
    funcs = {f["slot_id"]: f for f in report.get("functions", [])}
    rows = []
    used = baseline = 0
    baseline_known = True
    for slot_id, steps in _final_steps(report).items():
        meta = funcs.get(slot_id, {})
        last = steps[-1]
        f = last["finding"]
        name = meta.get("name") or slot_id.split("@", 1)[0]
        file = meta.get("file") or PurePosixPath(slot_id.split("@", 1)[-1]).name
        start = meta.get("start_line")
        abs_line = start + f["line"] - 1 if (start and f.get("line")) else None
        ctx_used = sum(s["context_tokens"] for s in steps) * k
        used += ctx_used
        if meta.get("l3_tokens") is None:
            baseline_known = False
        else:
            baseline += int(meta["l3_tokens"]) * k
        rows.append({
            "slot_id": slot_id, "name": name, "file": file, "start_line": start,
            "origin": meta.get("origin") or last.get("origin") or "unknown",
            "origin_evidence": meta.get("origin_evidence") or [],
            "levels": [s["level"] for s in steps],
            "confidences": [s["finding"]["confidence"] for s in steps],
            "vulnerable": bool(f["verdict"]), "cwe": f.get("cwe"), "line": abs_line,
            "confidence": f["confidence"], "tokens": ctx_used,
            "input_tokens": sum(s["finding"]["input_tokens"] for s in steps),
        })
    return {
        "functions": rows, "k": k,
        "vulnerable": sum(r["vulnerable"] for r in rows),
        "ai": sum(r["origin"] == "ai" for r in rows),
        "human": sum(r["origin"] == "human" for r in rows),
        "context_tokens": used,
        "l3_baseline_tokens": baseline if baseline_known and rows else None,
        "input_tokens": sum(r["input_tokens"] for r in rows),
    }


def render_pr_comment(
    report: dict[str, Any],
    repo: str | None = None,
    sha: str | None = None,
    dashboard_url: str | None = None,
) -> str:
    """Markdown body of the bot comment. *repo* ``owner/name`` and *sha* make links."""
    s = summarize(report)
    rows = s["functions"]
    det = report.get("detector") or {}

    def link(file: str, line: int | None) -> str | None:
        if not (repo and sha):
            return None
        return f"https://github.com/{repo}/blob/{sha}/{file}" + (f"#L{line}" if line else "")

    out = [MARKER, "", "## originscan · security review", ""]
    if not rows:
        out += ["No changed C/C++ functions to check in this pull request.", ""]
    else:
        n, v = len(rows), s["vulnerable"]
        head = (f"**⚠️ {v} of {n} changed function{'s' if n != 1 else ''} "
                f"look{'s' if v == 1 else ''} vulnerable**" if v
                else f"**✅ No vulnerabilities found in {n} changed "
                     f"function{'s' if n != 1 else ''}**")
        bits = [head, f"🤖 {s['ai']} AI-written", f"👤 {s['human']} human-written"]
        if s["l3_baseline_tokens"]:
            saved = 1 - s["context_tokens"] / s["l3_baseline_tokens"]
            read = f"read {s['context_tokens']:,} tokens of code"
            bits.append(f"{read} ({saved:.0%} less than reading everything)"
                        if saved >= 0.01 else read)
        out += [" · ".join(bits), ""]
        out += ["| | Function | Written by | Code read | Result | Confidence |",
                "|---|---|---|---|---|---|"]
        for r in rows:
            url = link(r["file"], r["start_line"])
            fn = f"[`{r['name']}`]({url})" if url else f"`{r['name']}`"
            if r["vulnerable"]:
                where = ""
                if r["line"]:
                    lu = link(r["file"], r["line"])
                    where = f" · [line {r['line']}]({lu})" if lu else f" · line {r['line']}"
                result = f"**CRITICAL** · {r['cwe'] or 'CWE ?'}{where}"
            else:
                result = "Clear"
            out.append(
                f"| {'🔴' if r['vulnerable'] else '🟢'} | {fn}<br><sub>{r['file']}</sub> "
                f"| {_ORIGIN.get(r['origin'], '❔ Unknown')} | {' → '.join(r['levels'])} "
                f"| {result} | {_agree(r['confidence'], s['k'])} |")
        out += ["", "<details><summary>Why these results</summary>", ""]
        for r in rows:
            out.append(f"**`{r['name']}`**")
            ev = "; ".join(r["origin_evidence"]) or "no AI marker in its commits"
            word = {"ai": "AI", "human": "Human"}.get(r["origin"], "Unknown")
            at = f" · line {r['line']}" if r["vulnerable"] and r["line"] else ""
            out.append(f"- `ORIGIN →` {word} · {ev}{at}")
            for i, (lv, c) in enumerate(zip(r["levels"], r["confidences"], strict=True)):
                step = f"- Read {_LEVEL_TEXT.get(lv, lv)} ({lv}): {_agree(c, s['k'])}"
                if i < len(r["levels"]) - 1:
                    step += " → not sure enough, read more code"
                out.append(step)
            out.append("")
        out += ["</details>", ""]
    tail = []
    if dashboard_url:
        tail.append(f"📊 [Open this pull request in the OriginScan dashboard]({dashboard_url})")
    model = det.get("model_id")
    if model and det.get("kind") == "llm":
        tail.append(f"Detector: `{model}`, {s['k']} runs per check")
    elif det.get("kind") == "fake":
        tail.append("Detector: demo mode (no AI model)")
    if tail:
        out += [" · ".join(tail), ""]
    if report.get("errors"):
        out += [f"<sub>⚠️ {len(report['errors'])} function(s) could not be checked.</sub>",
                ""]
    out.append("<sub>Automated triage to help reviewers, not a full security audit. "
               "Checks more code only when it is unsure, and treats AI-written code "
               "with its own policy.</sub>")
    return "\n".join(out) + "\n"
