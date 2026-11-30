"""L3 token check against vLLM's context limit, with Qwen's own tokenizer (P4-04).

For every version in slots.csv and every level, build the context exactly as
exp/run.py does, wrap it in the D2 prompt and chat template, and count:
- ``cl100k``: the context as build_context counts it (the caps are in these units);
- ``qwen``: the full prompt the cheap detector receives (system + user + template).

vLLM rejects a request when prompt tokens + max_tokens > --max-model-len, so the
check is ``qwen + max_tokens <= max_model_len``.

Writes data/token_check.csv and prints per-level p50 / p95 / max and the verdict.

    python scripts/token_check.py
"""

from __future__ import annotations

import argparse
import csv
import statistics
from pathlib import Path

import yaml

from originscan.context.tokens import create_counter
from originscan.exp.corpus import CorpusResolver, read_slots
from originscan.exp.llm import LLMDetector
from originscan.exp.run import LEVELS, GitCheckouts, _context, _version_source


def pct(values: list[int], q: float) -> int:
    s = sorted(values)
    return s[min(len(s) - 1, round(q * (len(s) - 1)))]


def main(argv: list[str] | None = None) -> int:
    from transformers import AutoTokenizer

    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", type=Path, default=Path("config/experiment.yaml"))
    ap.add_argument("--out", type=Path, default=Path("data/token_check.csv"))
    args = ap.parse_args(argv)

    cfg = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    cheap = cfg["detectors"]["cheap"]
    limit = int(cheap["serve"]["max_model_len"])
    max_out = int(cheap.get("max_tokens", 2048))
    tok = AutoTokenizer.from_pretrained(cheap["model_id"])
    counter = create_counter(cfg.get("tokenizer") or "cl100k_base")
    caps = {k: int(v) for k, v in cfg["caps"].items()}
    checkout = GitCheckouts(Path(cfg["paths"]["repos"]))
    data_dir = Path(cfg["paths"]["bodies"]).parent

    rows: list[dict[str, object]] = []
    graphs: dict = {}
    for slot in sorted(read_slots(Path(cfg["paths"]["slots"])),
                       key=lambda s: (s.repo, s.commit, s.version_id)):
        tree = checkout(slot.repo, slot.commit)
        with CorpusResolver({slot.version_id: _version_source(slot, tree, data_dir)}) as r:
            for level in LEVELS:
                ctx = _context(slot, level, r, tree, counter, caps, graphs)
                text = tok.apply_chat_template(LLMDetector.messages(ctx), tokenize=False,
                                               add_generation_prompt=True)
                qwen = len(tok(text, add_special_tokens=False)["input_ids"])
                rows.append({"version_id": slot.version_id, "level": level,
                             "cl100k": ctx["tokens"], "qwen": qwen,
                             "fits": qwen + max_out <= limit})

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)

    print(f"limit: prompt + max_tokens ({max_out}) <= max_model_len ({limit})"
          f" -> prompt <= {limit - max_out}\n")
    print("| level | cl100k p50 | cl100k p95 | cl100k max | qwen p50 | qwen p95 | qwen max |"
          " over limit |")
    print("| --- | --- | --- | --- | --- | --- | --- | --- |")
    for level in LEVELS:
        lv = [r for r in rows if r["level"] == level]
        c = [int(r["cl100k"]) for r in lv]
        q = [int(r["qwen"]) for r in lv]
        over = sum(not r["fits"] for r in lv)
        print(f"| {level} | {int(statistics.median(c))} | {pct(c, .95)} | {max(c)} | "
              f"{int(statistics.median(q))} | {pct(q, .95)} | {max(q)} | {over}/{len(lv)} |")
    ratio = [int(r["qwen"]) / max(1, int(r["cl100k"])) for r in rows if r["level"] == "L3"]
    print(f"\nqwen/cl100k on L3 (prompt incl. template): median {statistics.median(ratio):.2f},"
          f" max {max(ratio):.2f}")
    print(f"needed max_model_len for the biggest L3: {max(int(r['qwen']) for r in rows) + max_out}")
    print(f"-> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
