"""Tests for the demo data scripts: pick_demo_slots (P2-01), make_slots (P5-02) and
corpus.extract_body. Offline: a throwaway git repo stands in for the real clones."""

from __future__ import annotations

import csv
import importlib.util
import shutil
import subprocess
from pathlib import Path

import pandas as pd
import pytest

from originscan.exp.corpus import extract_body, read_slots

ROOT = Path(__file__).resolve().parents[1]
MULTIFILE = Path(__file__).parent / "fixtures" / "multifile"
needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


pick = load("pick_demo_slots")
make_slots = load("make_slots")


# ---------------------------------------------------------------------------
# extract_body
# ---------------------------------------------------------------------------


def test_extract_body_is_the_brace_block() -> None:
    body = extract_body((MULTIFILE / "utils.c").read_bytes(), "utils.c", "compute_hash")
    assert body.startswith("{") and body.endswith("}")
    assert "compute_hash" not in body  # signature not included


def test_extract_body_normalises_crlf_and_rejects_missing() -> None:
    src = (MULTIFILE / "utils.c").read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    assert "\r" not in extract_body(src, "utils.c", "compute_hash")
    with pytest.raises(ValueError, match="expected one definition"):
        extract_body(src, "utils.c", "no_such_function")


# ---------------------------------------------------------------------------
# pick_demo_slots
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(("sig", "name"), [
    ("static int file_regexec(struct magic_set *ms, int x)\n", "file_regexec"),
    ("void* CMSEXPORT cmsReadTag(cmsHPROFILE h, cmsTagSignature s)\n", "cmsReadTag"),
    ("int __attribute__((unused)) f(void)\n", "f"),
    ("no call here\n", None),
])
def test_function_name(sig: str, name: str | None) -> None:
    assert pick.function_name(sig + "{\n  return 0;\n}") == name


def task(i: int, repo: str, cwe: float | None, func: str, lines: int = 5) -> dict:
    body = "\n".join(["  x;"] * lines)
    return {"id": str(i), "project_name": "p", "repo_addr": f"https://github.com/{repo}.git",
            "fixing_commit": "f" * 40, "changed_file": "a.c", "CWE_ID": cwe,
            "masked_func": f"int {func}(int a)\n{{\n{body}\n}}"}


def test_pick_rule() -> None:
    split = {"mm2/little-cms": "dev", "file/file": "dev", "blosc/c-blosc2": "dev",
             "libredwg/libredwg": "dev", "php/php-src": "dev", "acme/other": "test"}
    tasks = pd.DataFrame([
        task(1, "mm2/little-cms", 122.0, "a"),
        task(2, "mm2/little-cms", 416.0, "b"),
        task(3, "file/file", 122.0, "c"),
        task(4, "file/file", 457.0, "d"),
        task(5, "blosc/c-blosc2", None, "e"),            # no CWE
        task(6, "blosc/c-blosc2", 122.0, "f", lines=500),  # too long
        task(7, "php/php-src", 787.0, "g"),              # not a small repo
        task(910, "mm2/little-cms", 787.0, "cmsReadTag"),  # excluded
    ])
    rows = pick.pick(pick.candidates(tasks, split), n=10)
    assert [r["task_id"] for r in rows] == ["1", "4", "2", "3"]
    assert {r["cwe"] for r in rows} == {"CWE-122", "CWE-416", "CWE-457"}
    assert set(rows[0]) == set(pick.COLUMNS)


@pytest.mark.skipif(not (ROOT / "data/raw/secrepobench/code_completion.parquet").exists()
                    or not (ROOT / "data/split.csv").exists(), reason="SecRepoBench not here")
def test_pick_on_real_secrepobench_is_stable(tmp_path: Path) -> None:
    out = tmp_path / "demo.csv"
    pick.main(["--tasks", str(ROOT / "data/raw/secrepobench/code_completion.parquet"),
               "--split", str(ROOT / "data/split.csv"), "--out", str(out)])
    rows = list(csv.DictReader(out.open(encoding="utf-8")))
    assert len(rows) == 10 and len({r["repo"] for r in rows}) == 4
    assert not {r["task_id"] for r in rows} & set(pick.EXCLUDED)


# ---------------------------------------------------------------------------
# make_slots
# ---------------------------------------------------------------------------


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false",
         "-C", str(cwd), *args], capture_output=True, text=True, check=True).stdout.strip()


@needs_git
def test_make_slots_writes_rows_and_bodies(tmp_path: Path) -> None:
    base = tmp_path / "repos" / "acme__widgets"
    shutil.copytree(MULTIFILE, base)
    git(base, "init", "-q")
    git(base, "add", "-A")
    git(base, "commit", "-q", "-m", "pre")
    parent = git(base, "rev-parse", "HEAD")
    utils = base / "utils.c"
    utils.write_text(utils.read_text(encoding="utf-8").replace(
        "compute_hash(Record* r) {", "compute_hash(Record* r) {\n    /* fixed */"),
        encoding="utf-8")
    git(base, "commit", "-q", "-am", "fix")
    fixing = git(base, "rev-parse", "HEAD")

    demo = tmp_path / "demo_slots.csv"
    demo.write_text("task_id,repo,cwe,file,function\n1,acme/widgets,CWE-416,utils.c,"
                    "compute_hash\n", encoding="utf-8")
    commits = tmp_path / "demo_commits.csv"
    commits.write_text(f"slot_id,repo,fixing_commit,parent_commit\n"
                       f"srb-1,acme/widgets,{fixing},{parent}\n", encoding="utf-8")
    out = tmp_path / "slots.csv"
    # An AI row from exp/generate.py must survive a rerun.
    out.write_text("slot_id,version_id,origin,generator,repo,commit,file,function,cwe,"
                   f"cwe_family,code_path\nsrb-1,srb-1.ai-g2,ai,g2,acme/widgets,{fixing},"
                   "utils.c,compute_hash,CWE-416,lifetime,bodies/srb-1/ai-g2.c\n",
                   encoding="utf-8")

    args = ["--demo-slots", str(demo), "--commits", str(commits), "--repos",
            str(tmp_path / "repos"), "--data", str(tmp_path), "--out", str(out)]
    assert make_slots.main(args) == 0
    rows = {r.version_id: r for r in read_slots(out)}
    assert set(rows) == {"srb-1.human-pre", "srb-1.human-post", "srb-1.ai-g2"}
    assert rows["srb-1.human-pre"].commit == parent
    assert rows["srb-1.human-post"].commit == fixing
    assert rows["srb-1.human-pre"].cwe_family == "lifetime"
    pre = (tmp_path / "bodies/srb-1/human-pre.c").read_text(encoding="utf-8")
    post = (tmp_path / "bodies/srb-1/human-post.c").read_text(encoding="utf-8")
    assert "/* fixed */" in post and "/* fixed */" not in pre
    assert pre.startswith("{") and pre.rstrip().endswith("}")

    assert make_slots.main(args) == 0  # rerun is idempotent
    assert len(read_slots(out)) == 3
