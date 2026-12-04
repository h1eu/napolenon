#!/usr/bin/env python3
"""Hook PreToolUse: chặn bốn việc mà rule bằng chữ không chặn được.

1. Ghi file nguồn bằng Bash (`cat > a.dart`, `sed -i`, `python3 - <<EOF ... open(...,'w')`).
   Phải dùng Write/Edit để hook format/analyze (check.sh) chạy được.
   Kể cả script ghi qua biến (`python3 - "$f" <<EOF ... open(p,'w')`) khi phần shell nhắc file nguồn.
2. Sửa tay docs/napoleon/state.json — trạng thái chỉ đi qua state.py; `state.py task done` bị pipe
   (pipe che mã thoát, lệnh sau `&&` vẫn chạy khi task trượt).
3. grep/rg đệ quy (hoặc tool Grep) trong thư mục code tìm đúng một tên symbol đã có trong index codegraph.
   Lời chặn mang luôn đáp án (nơi định nghĩa, quan hệ trong graph, các dòng xuất hiện): bị chặn mà trắng tay
   thì lách rẻ hơn tuân thủ. Không có lối thoát cho việc này — mẫu regex hay grep một file vốn không bị chặn.
4. Write/Edit file code của dự án khi state.json có mà không task nào in_progress ở một feature đang ở bước build
   (`_quick` luôn ở build): sửa ngoài task thì không có
   mốc diff, không qua cổng conform + test, và vòng auto viết code ở bước spec/plan mà không ai thấy.

  guard.py           # PreToolUse: chặn (4 việc trên)
  guard.py --post    # PostToolUse: nhắc dùng codegraph cho các lần grep symbol còn lọt, không chặn
  guard.py --stats [--json] [--root DIR]   # đếm quyết định đã ghi ở reports/guard.jsonl

stdin: JSON của hook. stdout: JSON quyết định / additionalContext. Luôn exit 0.
Mở lối thoát: NAPOLEON_ALLOW_BASH_WRITES=1 (vd: script dựng fixture); NAPOLEON_ALLOW_UNTRACKED_EDITS=1 cho việc 4.
"""
import json
import os
import re
import shlex
import shutil
import sqlite3
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from cgdb import open_db  # noqa: E402
from imports import LANG_BY_EXT  # noqa: E402

STATE_REL = "docs/napoleon/state.json"
IMPL_REL = "docs/napoleon/implementation.md"
DENY_IMPL = "implementation.md do .claude/tools/implementation.py sinh — không sửa tay. Muốn đổi nội dung → sửa tool."
EXT = "|".join(re.escape(e[1:]) for e in LANG_BY_EXT)
PATH = r"[\w./@+-]*\.(?:" + EXT + r")"
TMP = re.compile(r"(^|/)(tmp|temp|scratchpad|\.git|build|node_modules)/")
SHELL_WRITERS = [
    (re.compile(r"(?<![\w>])>>?\s*['\"]?(" + PATH + r")"), "ghi đè bằng '>'"),
    (re.compile(r"\|\s*tee\s+(?:-a\s+)?['\"]?(" + PATH + r")"), "ghi bằng tee"),
    (re.compile(r"\bsed\s+(?:[^|;&]*\s)?-i(?:\.\w+)?\b[^|;&]*?['\"]?(" + PATH + r")"), "sửa tại chỗ bằng sed -i"),
    (re.compile(r"\bperl\s+[^|;&]*-i[^|;&]*?['\"]?(" + PATH + r")"), "sửa tại chỗ bằng perl -i"),
    (re.compile(r"\bcp\s+[^|;&]*\s(" + PATH + r")\s*$"), "chép đè bằng cp"),
    (re.compile(r"\bmv\s+[^|;&]*\s(" + PATH + r")\s*$"), "đổi tên đè bằng mv"),
]
# Trong thân heredoc chỉ soi lệnh ghi của python: chữ như "cat > a.dart" ở đó là nội dung, không phải lệnh.
SCRIPT_WRITERS = [
    (re.compile(r"\bopen\(\s*['\"](" + PATH + r")['\"]\s*,\s*['\"][wa]"), "ghi bằng open(...,'w') trong python"),
    (re.compile(r"['\"](" + PATH + r")['\"]\s*\)?\s*\.write_text\("), "ghi bằng Path.write_text"),
]
# Script ghi qua biến (`p = sys.argv[1]; open(p, 'w')`): đường dẫn nằm ở phần shell, không ở lời gọi open.
VAR_WRITE = re.compile(r"\bopen\(\s*[A-Za-z_]\w*\s*,\s*['\"][wa]|\b[A-Za-z_]\w*\.write_text\(")
SHELL_PATH = re.compile(r"(?<![\w./-])(" + PATH + r")")
# Pipe che mã thoát của `state.py task done`: lệnh sau `&&` (commit) vẫn chạy khi task trượt.
TASK_DONE_PIPE = re.compile(r"state\.py\s+task\s+done\b(?:(?!&&|;|\n).)*\|")
DENY_TASK_PIPE = ("`state.py task done` không được pipe (| tail, | head…): pipe che mã thoát nên lệnh sau "
                  "`&&` vẫn chạy khi task trượt conform/test. Chạy riêng, không pipe.")
HEREDOC = re.compile(r"<<-?\s*['\"]?(\w+)['\"]?")
QUOTED = re.compile(r"'[^']*'|\"[^\"]*\"")
DENY_BASH = ("Ghi file nguồn bằng Bash thì hook format/analyze không chạy và diff khó đọc.\n"
             "Dùng Write hoặc Edit cho {path} ({why}).\n"
             "Thật sự cần script: đặt NAPOLEON_ALLOW_BASH_WRITES=1 trước lệnh và nói rõ vì sao.")
UNTRACKED_SKIP = (".claude/", "docs/napoleon/", "docs/sources/", "reports/")   # harness, tài liệu, báo cáo
# cấu hình build viết bằng ngôn ngữ code (gradle kotlin, vite/jest…): /stack và thêm thư viện sửa nó ngoài task
CONFIG_FILE = re.compile(r"(\.gradle\.kts|\.config\.(?:js|cjs|mjs|ts))$")
DENY_UNTRACKED = ("Chưa có task nào đang làm, nên sửa {path} sẽ không có mốc diff và không qua cổng conform + test.\n"
                  "Việc nhỏ → python3 .claude/tools/state.py quick \"<việc>\" --files <file> (xem /quick).\n"
                  "Feature → sửa code ở bước build, sau state.py task start <feature> <id>.\n"
                  "Người dùng muốn sửa ngoài vòng: đặt NAPOLEON_ALLOW_UNTRACKED_EDITS=1.")
DENY_STATE = ("state.json chỉ sửa qua .claude/tools/state.py (feature/task/verify/human/followup).\n"
              "Xem: python3 .claude/tools/state.py --help")
# Chỉ khi grep là đầu một lệnh; gán biến đứng trước (`X=1 grep`) không làm nó thôi là lệnh grep.
GREP = re.compile(r"(?:^|[|;&]|\$\()\s*(?:[A-Za-z_]\w*=\S*\s+)*(grep|rg)\b")
GREP_SYMBOL = re.compile(r"(?<![\w-])['\"]?([A-Z][a-zA-Z0-9]*[a-z][A-Za-z0-9]*)['\"]?")
GREP_DIR = re.compile(r"(?:^|\s)(?:lib|src|app|main)(?:/|\s|$)")
NUDGE = ("napoleon: tìm symbol '{name}' thì dùng codegraph (codegraph_search / codegraph_callers / codegraph_impact) "
         "thay grep — grep chỉ cho chuỗi văn bản thuần. Xem skill using-codegraph.")
# Chỉ chặn tên chắc chắn là symbol (≥ 2 bướu): 'Future' hay 'Settings' có thể là chữ thường trong UI.
BARE_SYMBOL = re.compile(r"(?:[A-Z][a-z0-9]+(?:[A-Z][a-z0-9]*)+|[a-z][a-z0-9]*(?:[A-Z][a-z0-9]*)+)")
CODE_ROOTS = {"lib", "src", "app", "main", "test", "tests", "packages", "pkg", "cmd", "internal"}
GREP_VALUE_FLAGS = {"-A", "-B", "-C", "-m", "-f", "-g", "-t", "-T", "--include", "--exclude", "--exclude-dir",
                    "--glob", "--type", "--max-count", "--context"}
OLD_GREP_HATCH = "NAPOLEON_ALLOW_GREP"         # lối thoát đã bỏ; còn thấy trong lệnh thì ghi log để biết thói quen cũ
DENY_GREP = ("'{name}' là symbol đã index — kết quả ở ngay dưới, không cần grep lại.\n"
             "{answer}\n"
             "Ai gọi gián tiếp, sửa thì ảnh hưởng gì: codegraph_callers / codegraph_impact (chưa thấy tool → ToolSearch "
             "\"select:mcp__codegraph__codegraph_search,mcp__codegraph__codegraph_callers,"
             "mcp__codegraph__codegraph_impact\").\n"
             "Xem ngữ cảnh một chỗ: Read file tại dòng đó, hoặc grep -n trong đúng file đó.")
LOG_REL = Path("reports/guard.jsonl")
SCAN_SKIP = {".git", ".codegraph", "build", "node_modules", ".dart_tool", ".gradle", ".idea", "Pods"}
MAX_SCAN_FILES, MAX_FILE_BYTES = 5000, 1_000_000
MAX_DEFS, MAX_RELATIONS, MAX_HIT_FILES, MAX_HIT_LINES = 5, 12, 25, 8


def project_dir():
    return Path(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()).resolve()


def inside_project(path):
    try:
        return Path(path).resolve().is_relative_to(project_dir()) if hasattr(Path, "is_relative_to") \
            else str(Path(path).resolve()).startswith(str(project_dir()))
    except OSError:
        return False


def log(kind, detail="", tool=""):
    """Một dòng mỗi quyết định, để /retro và /report đọc số thay vì đào transcript. Ghi hỏng thì thôi."""
    try:
        p = project_dir() / LOG_REL
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"at": datetime.now().replace(microsecond=0).isoformat(), "kind": kind,
                                "detail": detail, "tool": tool}, ensure_ascii=False) + "\n")
    except OSError:
        pass


def stats(root):
    """{"kinds": {loại: số lần}, "symbols": [(tên, số lần grep bị chặn)], "first", "last"} từ log; chưa có log → rỗng."""
    kinds, symbols, first, last = Counter(), Counter(), "", ""
    try:
        lines = (Path(root) / LOG_REL).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        lines = []
    for line in lines:
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if not isinstance(e, dict) or not e.get("kind"):
            continue
        kinds[e["kind"]] += 1
        if e["kind"] == "grep-symbol" and e.get("detail"):
            symbols[e["detail"]] += 1
        at = str(e.get("at") or "")
        first, last = first or at, at or last
    return {"kinds": dict(sorted(kinds.items())), "symbols": symbols.most_common(5), "first": first, "last": last}


def deny(reason, kind="", detail="", tool=""):
    if kind:
        log(kind, detail, tool)
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                             "permissionDecisionReason": reason}}, ensure_ascii=False))
    sys.exit(0)


def split_heredocs(command):
    """(phần lệnh, [thân heredoc]). Thân heredoc là dữ liệu, soi bằng bộ luật riêng."""
    lines = command.split("\n")
    shell, bodies, marker, body = [], [], None, []
    for line in lines:
        if marker is None:
            shell.append(line)
            m = HEREDOC.search(line)
            if m:
                marker, body = m.group(1), []
        elif line.strip() == marker:
            bodies.append("\n".join(body)); marker, body = None, []
        else:
            body.append(line)
    if marker is not None:
        bodies.append("\n".join(body))
    return "\n".join(shell), bodies


def first_write(text, writers):
    for rx, why in writers:
        for m in rx.finditer(text):
            path = m.group(1)
            if TMP.search("/" + path) or (path.startswith("/") and not inside_project(path)):
                continue                       # thư mục tạm, hoặc file ngoài dự án: kệ
            return path, why
    return None


def bash_target(command):
    """(path, vì sao) của lần ghi file nguồn đầu tiên, hoặc None."""
    shell, bodies = split_heredocs(command)
    hit = first_write(QUOTED.sub(" ", shell), SHELL_WRITERS)   # chuỗi trong đối số là dữ liệu, không phải lệnh
    if hit:
        return hit
    for body in bodies:
        hit = first_write(body, SCRIPT_WRITERS)
        if hit:
            return hit
    if any(VAR_WRITE.search(body) for body in bodies):
        hit = first_write(shell, [(SHELL_PATH, "ghi bằng python qua biến đường dẫn")])
        if hit:
            return hit
    return first_write(shell, SCRIPT_WRITERS)


def piped_task_done(command):
    """Pipe sau `state.py task done` ở phần lệnh; chuỗi trong nháy và thân heredoc là dữ liệu, không tính."""
    shell, _ = split_heredocs(command)
    return TASK_DONE_PIPE.search(QUOTED.sub(" ", shell))


def nudge(command):
    """Câu nhắc codegraph, hoặc None. Chỉ xét đúng đoạn lệnh grep, bỏ qua script có heredoc."""
    if "<<" in command:
        return None
    for m in GREP.finditer(command):
        seg = re.split(r"[|;&]", command[m.end():], 1)[0]
        if not GREP_DIR.search(seg):
            continue
        sym = GREP_SYMBOL.search(seg)
        if sym:
            return NUDGE.format(name=sym.group(1))
    return None


def indexed(name):
    """Symbol do dự án định nghĩa và index đã có. API thư viện ngoài (showModalBottomSheet…) không có node:
    tìm nơi dùng nó thì grep mới đúng, nên không chặn."""
    if shutil.which("codegraph") is None:
        return False
    with open_db(project_dir()) as con:
        if con is None:
            return False
        try:
            return con.execute("SELECT 1 FROM nodes WHERE name = ? AND kind NOT IN ('import', 'file') LIMIT 1",
                               (name,)).fetchone() is not None
        except sqlite3.Error:
            return False


def graph_answer(name):
    """([dòng định nghĩa], [dòng quan hệ], tổng quan hệ) từ index. Schema thiếu cột → ([], [], 0), không ném lỗi."""
    with open_db(project_dir()) as con:
        if con is None:
            return [], [], 0
        try:
            nodes = con.execute("SELECT id, kind, file_path, start_line FROM nodes "
                                "WHERE name = ? AND kind NOT IN ('import', 'file') ORDER BY file_path", (name,)).fetchall()
        except sqlite3.Error:
            return [], [], 0
        defs = [f"{kind} {name} — {path}:{line}" for _, kind, path, line in nodes[:MAX_DEFS]]
        marks = ",".join("?" * len(nodes))
        try:
            rows = con.execute(
                f"SELECT e.kind, s.name, s.file_path, COALESCE(e.line, s.start_line) FROM edges e "
                f"JOIN nodes s ON s.id = e.source WHERE e.target IN ({marks}) AND e.kind != 'contains' "
                f"ORDER BY s.file_path, 4", [n[0] for n in nodes]).fetchall() if nodes else []
        except sqlite3.Error:
            rows = []
    return defs, [f"{kind} ← {src} {path}:{line}" for kind, src, path, line in rows[:MAX_RELATIONS]], len(rows)


def scan_roots(paths, cwd):
    """Thư mục thật ứng với đối số đường dẫn của grep (glob → phần đứng trước dấu *)."""
    out = []
    for raw in paths or ["."]:
        head = raw.split("*", 1)[0]
        head = head if head.endswith("/") or "*" not in raw else str(Path(head).parent)
        for base in (cwd, project_dir()):
            p = (Path(base) / (head or ".")).resolve()
            if p.is_dir() and inside_project(p) and p not in out:
                out.append(p)
                break
    return out


def occurrences(name, roots):
    """[(file tương đối, [dòng])] nơi tên xuất hiện nguyên từ, kèm cờ đã chạm trần số file quét."""
    word = re.compile(r"(?<![A-Za-z0-9_])" + re.escape(name) + r"(?![A-Za-z0-9_])")
    hits, seen, scanned = [], set(), 0
    for root in roots:
        for dirpath, dirs, files in os.walk(root):
            dirs[:] = sorted(d for d in dirs if d not in SCAN_SKIP)
            for fn in sorted(files):
                full = Path(dirpath) / fn
                if full.suffix not in LANG_BY_EXT or full in seen:
                    continue
                seen.add(full)
                scanned += 1
                if scanned > MAX_SCAN_FILES:
                    return hits, True
                try:
                    if full.stat().st_size > MAX_FILE_BYTES:
                        continue
                    text = full.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                if name not in text:
                    continue
                lines = [i for i, line in enumerate(text.splitlines(), 1) if word.search(line)]
                if lines:
                    hits.append((full.relative_to(project_dir()).as_posix(), lines))
    return hits, False


def answer(name, paths, cwd):
    """Thân lời chặn: thứ lệnh grep định tìm, gọn hơn output grep."""
    defs, relations, total = graph_answer(name)
    out = ["Định nghĩa:"] + [f"  {d}" for d in defs or [f"(index không có vị trí) — Bash `codegraph query {name}`"]]
    if relations:
        more = f", hiện {len(relations)}" if total > len(relations) else ""
        out += [f"Quan hệ trong graph ({total}{more}):"] + [f"  {r}" for r in relations]
    hits, capped = occurrences(name, scan_roots(paths, cwd))
    if hits:
        n = sum(len(lines) for _, lines in hits)
        more = f", hiện {MAX_HIT_FILES} file đầu" if len(hits) > MAX_HIT_FILES else ""
        out.append(f"Xuất hiện nguyên từ ({n} dòng, {len(hits)} file{more}{', quét chưa hết' if capped else ''}) — file: dòng")
        for path, lines in hits[:MAX_HIT_FILES]:
            tail = f", … (+{len(lines) - MAX_HIT_LINES})" if len(lines) > MAX_HIT_LINES else ""
            out.append(f"  {path}: {', '.join(map(str, lines[:MAX_HIT_LINES]))}{tail}")
    else:
        out.append("Xuất hiện nguyên từ: không thấy trong phạm vi lệnh grep nhắm tới.")
    return "\n".join(out)


def is_code_dir(path):
    """Thư mục code (hoặc glob trong đó). Một file cụ thể thì không: grep trong file là đọc, không phải tìm."""
    p = Path(path)
    if p.is_absolute():
        try:
            p = p.resolve().relative_to(project_dir())
        except (ValueError, OSError):
            return False
    parts = [x for x in p.parts if x != "."]
    if not parts:
        return True
    return parts[0] in CODE_ROOTS and ("*" in path or not p.suffix)


def grep_args(tokens):
    """(cờ ngắn gộp, mẫu tìm, [đường dẫn]) của một lệnh grep/rg đã tách token."""
    short, pattern, paths, skip = "", None, [], False
    for tok in tokens:
        if skip:
            skip = False
        elif tok == "-e":
            pattern, skip = "", False
        elif tok in GREP_VALUE_FLAGS:
            skip = True
        elif tok.startswith("--"):
            short += "r" if tok == "--recursive" else "i" if tok == "--ignore-case" else ""
        elif tok.startswith("-") and len(tok) > 1:
            short += tok[1:]
        elif not pattern:
            pattern = tok
        else:
            paths.append(tok)
    return short, pattern, paths


def bash_symbol_grep(command):
    """(tên symbol, [đường dẫn]) nếu lệnh là grep/rg đệ quy tìm đúng một tên symbol trong thư mục code, không thì None."""
    if "<<" in command:
        return None
    for m in GREP.finditer(command):
        head = command[:m.start() + 1].rstrip()
        if head.endswith("|") and not head.endswith("||"):
            continue                           # lọc output của lệnh khác, không phải tìm trong code
        lex = shlex.shlex(command[m.end():], posix=True, punctuation_chars=True)
        lex.whitespace_split = True
        tokens = []
        try:
            for tok in lex:
                if tok and set(tok) <= set(";|&()<>"):
                    break
                tokens.append(tok)
        except ValueError:
            continue
        short, pattern, paths = grep_args(tokens)
        is_rg = m.group(1) == "rg"
        recursive = is_rg or "r" in short or "R" in short
        if not recursive or "i" in short or not pattern or not BARE_SYMBOL.fullmatch(pattern):
            continue
        if not paths and not is_rg:
            continue
        if all(is_code_dir(p) for p in paths):
            return pattern, paths
    return None


def tool_symbol_grep(inp):
    pattern = inp.get("pattern") or ""
    if inp.get("-i") or not BARE_SYMBOL.fullmatch(pattern):
        return None
    path = inp.get("path") or "."
    return (pattern, [path]) if is_code_dir(path) else None


def untracked_code_edit(target):
    """Đường dẫn tương đối của file code dự án sắp bị sửa khi không task nào in_progress, hoặc None."""
    if not target:
        return None
    p = Path(target)
    full = p if p.is_absolute() else project_dir() / p
    if full.suffix not in LANG_BY_EXT or CONFIG_FILE.search(full.name):
        return None
    full, base = str(full.resolve()), str(project_dir()).rstrip("/") + "/"
    fold = str.lower if sys.platform == "darwin" else str   # ổ macOS mặc định không phân biệt hoa thường
    if not fold(full).startswith(fold(base)):
        return None                            # ngoài dự án
    rel = full[len(base):]
    if rel.startswith(UNTRACKED_SKIP) or TMP.search("/" + rel):
        return None
    try:
        data = json.loads((project_dir() / STATE_REL).read_text(encoding="utf-8"))
        # task bỏ dở của feature đã lùi về spec/plan không mở cửa cho viết code ở bước đó
        busy = any(f.get("step") == "build" and t.get("status") == "in_progress"
                   for f in (data.get("features") or {}).values() for t in f.get("tasks") or [])
    except (ValueError, OSError, AttributeError, TypeError):
        return None                            # chưa có state, hoặc hỏng: state.py tự báo khi được gọi
    return None if busy else rel


def print_stats(argv):
    root = Path(argv[argv.index("--root") + 1]) if "--root" in argv[:-1] else project_dir()
    d = stats(root)
    if "--json" in argv:
        print(json.dumps(d, ensure_ascii=False, indent=2))
    elif not d["kinds"]:
        print(f"chưa có log guard ({LOG_REL})")
    else:
        print(f"guard từ {d['first']} đến {d['last']} ({LOG_REL})")
        for kind, n in d["kinds"].items():
            print(f"- {kind}: {n}")
        if d["symbols"]:
            print("symbol bị grep nhiều nhất: " + ", ".join(f"{s}×{n}" for s, n in d["symbols"]))


def main():
    if "--stats" in sys.argv:
        print_stats(sys.argv)
        sys.exit(0)
    try:
        data = json.load(sys.stdin)
    except (ValueError, OSError):
        sys.exit(0)
    tool = data.get("tool_name", "")
    inp = data.get("tool_input") or {}
    if "--post" in sys.argv:
        text = nudge(inp.get("command", "")) if tool in ("Bash", "Grep") else None
        if text:
            log("grep-nudge", tool=tool)
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": text}},
                             ensure_ascii=False))
        sys.exit(0)
    if tool == "Bash":
        hit = bash_target(inp.get("command", ""))
        if hit and os.environ.get("NAPOLEON_ALLOW_BASH_WRITES"):
            log("bash-write-allowed", hit[0], tool)
        elif hit:
            deny(DENY_BASH.format(path=hit[0], why=hit[1]), "bash-write", hit[0], tool)
        if piped_task_done(inp.get("command", "")):
            deny(DENY_TASK_PIPE, "task-done-pipe", tool=tool)
        if OLD_GREP_HATCH in inp.get("command", ""):
            log("grep-allow-prefix", tool=tool)
    if tool in ("Bash", "Grep"):
        found = bash_symbol_grep(inp.get("command", "")) if tool == "Bash" else tool_symbol_grep(inp)
        if found and indexed(found[0]):
            name, paths = found
            body = answer(name, paths, data.get("cwd") or project_dir())
            deny(DENY_GREP.format(name=name, answer=body), "grep-symbol", name, tool)
    if tool in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
        target = Path(inp.get("file_path", "")).as_posix()
        if target.endswith(STATE_REL):
            deny(DENY_STATE, "state-edit", tool=tool)
        if target.endswith(IMPL_REL):
            deny(DENY_IMPL, "impl-edit", tool=tool)
        rel = untracked_code_edit(inp.get("file_path") or "")
        if rel and os.environ.get("NAPOLEON_ALLOW_UNTRACKED_EDITS"):
            log("untracked-edit-allowed", rel, tool)
        elif rel:
            deny(DENY_UNTRACKED.format(path=rel), "untracked-edit", rel, tool)
    sys.exit(0)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa: BLE001
        # Hook hỏng mà chặn thì khoá luôn mọi Bash/Edit của phiên: cho qua, nhưng để lại dấu cho --stats và /retro.
        log("crash", f"{type(e).__name__}: {e}"[:200])
        print(f"guard.py lỗi ({type(e).__name__}: {e}) — lệnh này không được kiểm; xem reports/guard.jsonl",
              file=sys.stderr)
        sys.exit(0)
