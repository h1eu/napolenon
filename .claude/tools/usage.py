#!/usr/bin/env python3
"""Thời gian và token của một task, đọc từ quãng start/done trong state.json và transcript Claude Code.

  usage.py [--root DIR]      in bảng theo task

Transcript nằm ngoài repo (~/.claude/projects/<đường dẫn dự án>), chỉ có trên máy đã chạy phiên đó:
không thấy thư mục → None, không phải 0. Không quy ra tiền: bảng giá là số gõ tay.
Giới hạn: token gán theo khung giờ, nên phiên khác chạy cùng lúc trong dự án cũng được cộng; phiên mở từ
thư mục con của dự án không được tính; state.json mang sang máy khác thì token là của máy đang đọc.
"""
import argparse
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

STATE_REL = Path("docs/napoleon/state.json")
WORKTREE_MARK = "--claude-worktrees-"


def transcript_dir(root, config_dir=None):
    base = Path(config_dir or os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    return base / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(root))


def transcript_dirs(root, config_dir=None):
    """Thư mục của dự án và của các worktree Claude Code tạo dưới .claude/worktrees/."""
    main = transcript_dir(root, config_dir)
    if not main.parent.is_dir():
        return []
    return [d for d in main.parent.iterdir()
            if d.is_dir() and (d.name == main.name or d.name.startswith(main.name + WORKTREE_MARK))]


def parse(ts):
    """ISO → datetime UTC. Mốc không có múi giờ (state cũ) coi là giờ địa phương; transcript ghi UTC đuôi Z."""
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(timezone.utc)
    except (AttributeError, ValueError):
        return None


def windows(spans):
    """[(start, end|None)] từ spans; bỏ phần tử hỏng thay vì làm hỏng cả báo cáo."""
    out = []
    for s in spans or []:
        if isinstance(s, (list, tuple)) and len(s) == 2 and parse(s[0]):
            out.append((parse(s[0]), parse(s[1])))
    return out


def num(v):
    return v if isinstance(v, int) and not isinstance(v, bool) and v > 0 else 0


def load(dirs):
    """[(lúc, ra, vào, đọc cache)] mỗi message một dòng; kể cả transcript của subagent. Không có thư mục → None."""
    dirs = [Path(d) for d in ([dirs] if isinstance(dirs, (str, Path)) else dirs)]
    dirs = [d for d in dirs if d.is_dir()]
    if not dirs:
        return None
    seen = {}
    for f in (f for d in dirs for f in d.rglob("*.jsonl")):
        try:
            with f.open(encoding="utf-8", errors="replace") as fh:   # có file hàng trăm MB: đọc từng dòng
                for raw in fh:
                    if '"usage"' not in raw:
                        continue
                    try:
                        d = json.loads(raw)
                    except ValueError:
                        continue
                    if not isinstance(d, dict) or d.get("type") != "assistant":
                        continue
                    m = d.get("message") if isinstance(d.get("message"), dict) else {}
                    u, at = m.get("usage"), parse(d.get("timestamp"))
                    if not isinstance(u, dict) or at is None:
                        continue
                    row = (num(u.get("output_tokens")),
                           num(u.get("input_tokens")) + num(u.get("cache_creation_input_tokens")),
                           num(u.get("cache_read_input_tokens")))
                    key = m.get("id") or raw
                    # một message ghi nhiều dòng cùng usage; phiên fork chép lại nó với usage 0 → giữ bản lớn nhất
                    if key not in seen or row > seen[key][1]:
                        seen[key] = (at, row)
        except OSError:
            continue
    return sorted((at, *row) for at, row in seen.values())


def total(rows, spans):
    """Cộng token trong các quãng; spans=None → tất cả. Quãng còn mở tính tới hiện tại."""
    win = None
    if spans is not None:
        now = datetime.now(timezone.utc)
        win = [(a, b or now) for a, b in windows(spans)]
    out = {"out": 0, "in": 0, "cache": 0}
    for at, o, i, c in rows:
        if win is None or any(a <= at <= b for a, b in win):
            out["out"] += o; out["in"] += i; out["cache"] += c
    return out


def seconds(spans):
    """Chỉ quãng đã đóng: quãng đang mở chưa biết dài bao nhiêu."""
    return int(sum(max(0, (b - a).total_seconds()) for a, b in windows(spans) if b))


def fmt_duration(s):
    if s < 60:
        return f"{s}s"
    h, m = divmod(s // 60, 60)
    return f"{h}g {m:02d}p" if h else f"{m}p"


def by_task(root):
    """(rows, có_transcript): mỗi task có quãng một dòng {feature, id, title, seconds, tokens|None}."""
    root = Path(root).resolve()
    p = root / STATE_REL
    if not p.exists():
        return [], False
    state = json.loads(p.read_text(encoding="utf-8"))
    msgs = load(transcript_dirs(root))
    rows = []
    for name, f in state.get("features", {}).items():
        for t in f.get("tasks", []):
            spans = t.get("spans") or []
            if windows(spans):
                rows.append({"feature": name, "id": t["id"], "title": t["title"], "seconds": seconds(spans),
                             "tokens": total(msgs, spans) if msgs is not None else None})
    return rows, msgs is not None


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--root", default=".")
    a = p.parse_args(argv)
    rows, has = by_task(a.root)
    if not rows:
        print("không có dữ liệu: chưa task nào có quãng start/done")
        return
    for r in rows:
        tok = r["tokens"]
        tail = f"ra {tok['out']}, vào {tok['in']}, đọc cache {tok['cache']}" if tok else "token: không có dữ liệu"
        print(f"{r['feature']} #{r['id']} {r['title']}: {fmt_duration(r['seconds'])}, {tail}")
    if not has:
        print("ghi chú: không thấy transcript Claude Code của dự án trên máy này", file=sys.stderr)


if __name__ == "__main__":
    main()
