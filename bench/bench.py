#!/usr/bin/env python3
"""So cùng một agent khi có và không có napoleon, trên fixture flutter_mini.

  bench/bench.py [--runs 3] [--task ID] [--arm tran|napoleon] [--model M] [--max-budget 2] [--out PATH]
  bench/bench.py --prepare DIR      dựng sẵn hai nhánh, tự chạy agent ở mỗi thư mục
  bench/bench.py --measure DIR      rồi đo (không có chi phí/lượt/thời gian)

Mỗi lần chạy: dựng dự án tạm, gọi `claude -p` với đề trong tasks.json, rồi đo bằng cùng một thước cho cả
hai nhánh: dòng thêm trong lib/ và test/, vi phạm conform mới so với trước khi chạy, chi phí/lượt/thời gian
do Claude Code báo. Lần lỗi được ghi lại, không tính vào trung vị. Chạy thật tốn token.
Nhánh napoleon = install.sh + rules.json; chưa /start-build, chưa codegraph init.
"""
import argparse
import json
import os
import shlex
import shutil
import statistics
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
FIXTURE = REPO / "tests" / "fixtures" / "flutter_mini"
RULES = FIXTURE / "rules.json"
CONFORM = REPO / ".claude" / "tools" / "conform.py"
ARMS = ("tran", "napoleon")
MARKS = "bench-marks.json"
CODE_DIRS = ("lib/", "test/")
METRICS = (("added", "dòng thêm"), ("files", "file đổi"), ("violations", "vi phạm mới"), ("cost", "USD"),
           ("turns", "lượt"), ("seconds", "giây"), ("out_tokens", "token ra"))
# -p không có ai trả lời: quy tắc "mơ hồ → hỏi" của napoleon sẽ làm nhánh đó dừng tay
HEADLESS = "\n\nKhông hỏi lại; tự chọn phương án hợp lý nhất và làm."
GIT = ["git", "-c", "user.name=bench", "-c", "user.email=bench@localhost", "-c", "commit.gpgsign=false"]


def sh(cmd, cwd, timeout=120, **kw):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout, **kw)


def violations(root):
    """Đếm theo rule: cùng rule cùng file thêm lần nữa vẫn là mới, file cũ đổi chỗ thì không."""
    r = sh([sys.executable, str(CONFORM), "--root", str(root), "--rules", str(RULES), "--json"], root)
    if r.returncode not in (0, 1):
        raise RuntimeError(f"conform.py thoát {r.returncode}: {r.stderr.strip()[-200:]}")
    return Counter(v["rule"] for v in json.loads(r.stdout))


def setup(arm, dst):
    """Trả sha mốc: agent có tự commit thì diff vẫn tính từ đây."""
    shutil.copytree(FIXTURE, dst)
    if arm == "napoleon":
        sh(["bash", str(REPO / "install.sh"), str(dst)], REPO).check_returncode()
        shutil.copy(RULES, dst / ".claude" / "instructions" / "rules.json")
    sh(GIT + ["init", "-q"], dst).check_returncode()
    sh(GIT + ["add", "-A"], dst).check_returncode()
    sh(GIT + ["commit", "-q", "-m", "mốc"], dst).check_returncode()
    return sh(GIT + ["rev-parse", "HEAD"], dst).stdout.strip()


def diff(dst, base):
    sh(GIT + ["add", "-A"], dst).check_returncode()
    r = sh(GIT + ["diff", "--cached", "--numstat", base], dst)
    r.check_returncode()
    added = files = 0
    for line in r.stdout.splitlines():
        a, _, path = line.split("\t")
        if path.startswith(CODE_DIRS):
            added += int(a) if a.isdigit() else 0
            files += 1
    return added, files


def run_once(task, arm, a):
    run = {"task": task["id"], "arm": arm, "error": "", **{k: None for k, _ in METRICS}}
    try:
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp) / "proj"
            base = setup(arm, dst)
            before = violations(dst)
            cmd = shlex.split(os.environ.get("NAPOLEON_BENCH_CMD", "claude")) + [
                "-p", task["prompt"] + HEADLESS, "--output-format", "json", "--permission-mode", "acceptEdits",
                "--max-budget-usd", str(a.max_budget), "--no-session-persistence"] + (
                    ["--model", a.model] if a.model else [])
            r = sh(cmd, dst, timeout=a.timeout)
            try:
                res = json.loads(r.stdout)
            except ValueError:
                res = None
            if not isinstance(res, dict) or res.get("is_error") or r.returncode != 0:
                # Claude Code đặt lời báo lỗi ở trường result, kể cả khi thoát khác 0
                said = res.get("result") if isinstance(res, dict) else (r.stderr or r.stdout).strip()[-300:]
                raise RuntimeError(f"agent thoát {r.returncode}: {said}")
            ms = res.get("duration_ms")
            usage = res.get("usage") if isinstance(res.get("usage"), dict) else {}
            run.update(cost=res.get("total_cost_usd"), turns=res.get("num_turns"), out_tokens=usage.get("output_tokens"),
                       seconds=round(ms / 1000) if isinstance(ms, (int, float)) else None)
            run["added"], run["files"] = diff(dst, base)
            run["violations"] = sum((violations(dst) - before).values())
            if not run["files"]:
                # agent dừng lại hỏi hoặc không làm gì: 0 dòng thêm không phải là "viết gọn"
                run["error"] = "không đổi file nào trong lib/ hay test/"
    except Exception as e:  # một lần hỏng không được làm mất các lần đã trả tiền token
        run["error"] = f"{type(e).__name__}: {e}"[:400]
    return run


def prepare(work):
    """Dựng sẵn hai nhánh để chạy agent bằng tay (vd một phiên Claude Code cho mỗi thư mục)."""
    work = Path(work).resolve()
    if work.exists() and any(work.iterdir()):
        print(f"{work} đã có nội dung; chọn thư mục trống", file=sys.stderr)
        return 2
    work.mkdir(parents=True, exist_ok=True)
    marks = {}
    for arm in ARMS:
        base = setup(arm, work / arm)
        marks[arm] = {"base": base, "before": dict(violations(work / arm))}
        print(f"{arm}: {work / arm}")
    (work / MARKS).write_text(json.dumps(marks, indent=2), encoding="utf-8")
    print(f"chạy cùng một đề ở mỗi thư mục, rồi: bench.py --measure {work}")
    return 0


def measure(work, out):
    work = Path(work).resolve()
    marks = json.loads((work / MARKS).read_text(encoding="utf-8"))
    runs = []
    for arm, m in marks.items():
        run = {"task": "chạy tay", "arm": arm, "error": "", **{k: None for k, _ in METRICS}}
        run["added"], run["files"] = diff(work / arm, m["base"])
        run["violations"] = sum((violations(work / arm) - Counter(m["before"])).values())
        if not run["files"]:
            run["error"] = "không đổi file nào trong lib/ hay test/"
        runs.append(run)
    return finish(runs, out)


def finish(runs, out):
    summary = summarize(runs)
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"runs": runs, "summary": summary}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(table(summary))
    print(f"đã ghi {out}")
    for r in runs:
        if r["error"]:
            print(f"lỗi {r['task']}/{r['arm']}: {r['error']}", file=sys.stderr)
    return 1 if any(r["error"] for r in runs) else 0


def summarize(runs):
    out = []
    for task in dict.fromkeys(r["task"] for r in runs):
        for arm in dict.fromkeys(r["arm"] for r in runs):
            mine = [r for r in runs if (r["task"], r["arm"]) == (task, arm)]
            good = [r for r in mine if not r["error"]]
            row = {"task": task, "arm": arm, "runs": len(mine), "ok": len(good)}
            for k, _ in METRICS:
                vals = [r[k] for r in good if r[k] is not None]
                row[k] = statistics.median(vals) if vals else None
            out.append(row)
    return out


def table(summary):
    head = ["đề", "nhánh", "đạt/chạy"] + [label for _, label in METRICS]
    rows = [[s["task"], s["arm"], f"{s['ok']}/{s['runs']}"] + ["—" if s[k] is None else f"{s[k]:g}" for k, _ in METRICS]
            for s in summary]
    width = [max(len(str(r[i])) for r in [head] + rows) for i in range(len(head))]
    return "\n".join("  ".join(str(c).ljust(w) for c, w in zip(r, width)) for r in [head] + rows)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--runs", type=int, default=3)
    p.add_argument("--task", action="append", help="id trong tasks.json; lặp lại được; mặc định tất cả")
    p.add_argument("--arm", choices=ARMS, action="append")
    p.add_argument("--model")
    p.add_argument("--max-budget", type=float, default=2.0, help="trần USD cho mỗi lần chạy")
    p.add_argument("--timeout", type=int, default=900, help="giây cho mỗi lần chạy")
    p.add_argument("--out", default=str(REPO / "reports" / "bench.json"))
    p.add_argument("--prepare", metavar="DIR", help="chỉ dựng hai nhánh vào DIR để chạy agent bằng tay")
    p.add_argument("--measure", metavar="DIR", help="đo hai nhánh đã dựng bằng --prepare")
    a = p.parse_args(argv)
    if a.prepare:
        return prepare(a.prepare)
    if a.measure:
        return measure(a.measure, a.out)
    tasks = json.loads((Path(__file__).parent / "tasks.json").read_text(encoding="utf-8"))
    known = [t["id"] for t in tasks]
    unknown = [t for t in a.task or [] if t not in known]
    if unknown:
        print(f"không có đề {', '.join(unknown)}; có: {', '.join(known)}", file=sys.stderr)
        return 2
    runs = []
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    for task in [t for t in tasks if not a.task or t["id"] in a.task]:
        for arm in a.arm or ARMS:
            for i in range(a.runs):
                print(f"{task['id']} / {arm} / lần {i + 1}", file=sys.stderr)
                runs.append(run_once(task, arm, a))
                # ghi sau mỗi lần: Ctrl-C giữa chừng vẫn giữ được các lần đã chạy
                out.write_text(json.dumps({"runs": runs, "summary": summarize(runs)}, ensure_ascii=False, indent=2),
                               encoding="utf-8")
    return finish(runs, out)


if __name__ == "__main__":
    sys.exit(main())
