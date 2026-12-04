#!/usr/bin/env python3
"""Plan có khớp spec, đĩa và index codegraph không. Cổng sang build của state.py gọi tool này.

  plancheck.py [--root DIR] <feature>

Thoát 0 khi đạt, 1 khi có vi phạm. Kiểm trên task chưa bỏ:
  - task nào cũng khai --files;
  - file trong --files có thật, trừ file khai --new; file khai --new thì chưa được tồn tại;
  - mọi số yêu cầu trong spec.md (mục "Yêu cầu" và "Kịch bản lần hai") có task nhận qua --reqs;
  - symbol khai ở --symbols có trong index codegraph (không đọc được index → bỏ qua phần này).
"""
import argparse
import sqlite3
import sys
from pathlib import Path

if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import state  # noqa: E402
from cgdb import open_db  # noqa: E402

REQ_HEADINGS = state.SPEC_REQ_HEADINGS


def outside(root, rel):
    if Path(rel).is_absolute():
        return True
    base = Path(root).resolve()
    return base not in (base / rel).resolve().parents


def file_violations(root, task):
    tid, out = task["id"], []
    if not task["files"]:
        return [f"task #{tid}: chưa khai --files"]
    for rel in task["files"]:
        if outside(root, rel):
            out.append(f"task #{tid}: đường dẫn ngoài dự án: {rel}")
        elif rel in task["new"]:
            # task đã bắt đầu thì file có thể do chính nó tạo: lùi về plan rồi tiến lại không được kẹt ở đây
            if task["status"] == "todo" and (Path(root) / rel).exists():
                out.append(f"task #{tid}: --new {rel} đã tồn tại (sửa file có sẵn thì bỏ khỏi --new)")
        # task đã chạy có thể đã xoá file nó khai (gỡ code cũ): chỉ đòi file có thật khi task chưa bắt đầu
        elif task["status"] == "todo" and not (Path(root) / rel).exists():
            out.append(f"task #{tid}: file không tồn tại: {rel} (file sẽ tạo → khai --new)")
    return out


def unknown_symbols(root, names):
    """Tên không có trong index, hoặc None khi không đọc được index."""
    with open_db(root) as con:
        if con is None:
            return None
        try:
            return [n for n in names if not con.execute(
                "SELECT 1 FROM nodes WHERE name = ? AND kind NOT IN ('import', 'file') LIMIT 1", (n,)).fetchone()]
        except sqlite3.Error:
            return None


def check(root, name):
    """(vi phạm, ghi chú, số task, số yêu cầu)."""
    feature = state.get_feature(state.load_state(root), name)
    tasks = [t for t in feature["tasks"] if t["status"] != "dropped"]
    violations, notes = [], []
    for t in tasks:
        violations += file_violations(root, t)
    main, second = (state.requirement_ids(root, name, (h,)) for h in REQ_HEADINGS)
    if main is None:
        violations.append(f"chưa có {state.FEATURES_REL / name / 'spec.md'}")
    # đánh số lại từ 1 ở mục sau thì hai yêu cầu chung một số, một task nhận là cả hai được coi là có người làm
    violations += [f"số #{n} dùng ở cả mục \"{REQ_HEADINGS[0]}\" lẫn \"{REQ_HEADINGS[1]}\" — đánh số nối tiếp"
                   for n in sorted(set(main or []) & set(second or []))]
    reqs = set(main or []) | set(second or [])
    for t in tasks:
        violations += [f"task #{t['id']}: --reqs #{n} không có trong spec.md" for n in t["reqs"] if n not in reqs]
    taken = {n for t in tasks for n in t["reqs"]}
    violations += [f"yêu cầu #{n} chưa có task nào nhận (--reqs)" for n in sorted(reqs - taken)]
    declared = [(t["id"], s) for t in tasks for s in t["symbols"]]
    if declared:
        missing = unknown_symbols(root, sorted({s for _, s in declared}))
        if missing is None:
            notes.append("symbol: bỏ qua, không đọc được index codegraph")
        else:
            violations += [f"task #{tid}: symbol '{s}' không có trong index codegraph (sai tên, hoặc chạy codegraph sync)"
                           for tid, s in declared if s in missing]
    return violations, notes, len(tasks), len(reqs)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--root", default=".")
    p.add_argument("feature")
    a = p.parse_args(argv)
    violations, notes, n_tasks, n_reqs = check(a.root, a.feature)
    for line in violations + notes:
        print(line)
    if violations:
        print(f"plancheck: {len(violations)} vi phạm")
        sys.exit(1)
    print(f"plancheck: {n_tasks} task, {n_reqs} yêu cầu — đạt")


if __name__ == "__main__":
    main()
