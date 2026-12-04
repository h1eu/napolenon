#!/usr/bin/env python3
"""Trạng thái feature/task của dự án. Chỉ sửa state.json qua tool này.

  state.py [--root DIR] init
  state.py [--root DIR] show [--brief] [--json]
  state.py [--root DIR] feature add <tên> | step <tên> <bước> | show <tên>
  state.py [--root DIR] task add <feature> "<title>" [--files a,b] [--new c] [--reqs 1,3] [--symbols X,Y] [--routes /a,/b]
  state.py [--root DIR] task set <feature> <id> [--files] [--new] [--reqs] [--symbols]   # thay nguyên danh sách của cờ có mặt
  state.py [--root DIR] task start <feature> <id>
  state.py [--root DIR] task done <feature> <id> [--skip-tests] [--skip-conform] [--timeout S]
  state.py [--root DIR] task block <feature> <id> "<lý do>"
  state.py [--root DIR] task drop <feature> <id> "<lý do>"      # task không còn cần; không tính vào cổng, start lại được
  state.py [--root DIR] quick "<việc>" [--files a,b] [--new c]   # việc nhỏ không spec/plan: tạo và start task trong '_quick';
                                                                 # đóng bằng task done _quick <id> (cùng cổng)
  state.py [--root DIR] verify <feature> pass|fail [--issue tag ...] [--note "..."] [--override "<ai xác nhận>"]
  state.py [--root DIR] human <feature> list | tick <n> | tick-all
  state.py [--root DIR] followup add <feature> "<việc>" [--source ADR-012] [--severity vua|nhe] | list [--all] | done <id>
  state.py [--root DIR] session note <feature> "<ghi chú>"
  state.py [--root DIR] sources mark [--path F]... | show   # mốc đồng bộ docs/sources/ (dùng bởi sources.py)

Cổng bằng code (không qua được bằng lời):
  feature step → chỉ tiến một bước mỗi lần; lùi thì được. Sang plan: spec.md có yêu cầu đánh số dưới "## Yêu cầu",
                 không còn dòng giữ chỗ (<…>, TODO). Sang build: có plan.md, ít nhất một task, và plancheck.py đạt
                 (file có thật, mọi yêu cầu có task nhận). Sang verify: mọi task done (task đã drop không tính) và mọi
                 yêu cầu còn task nhận. Sang done: mọi task done, lần verify gần nhất (ghi từ lúc vào bước verify lần
                 này) là pass, và cổng verify.md bên dưới. Bước lạ trong state.json → chỉ cho về spec.
  task add    → không thêm vào feature đã done.
  task start/done/block → chỉ ở bước build; block không áp lên task đã done.
  task drop   → không bỏ task duy nhất nhận một yêu cầu; mỗi lần bỏ ghi một dòng vào journal.md.
  verify pass|fail → chỉ ở bước verify; đã ghi fail trong lượt này thì về build rồi mới ghi được pass.
                 Có git: pass bị từ chối khi code đổi từ lúc vào verify, hoặc lần trước fail mà code chưa đổi
                 (--override "<ai xác nhận>" ghi vào journal). Sang verify: spec không được mất yêu cầu so với lúc vào build.
  quick       → từ chối khi có feature đang ở bước verify.
  task done   → conform.py trên file của task + test theo diff (affected.py). Trượt → không đánh done.
  task done   → conform không chạy được hoặc quá giờ cũng là trượt.
  DỪNG:       → task trượt cổng 3 lần liên tiếp cùng loại lỗi, hoặc verify fail 3 lần liên tiếp: dừng, hỏi người dùng.
  feature step <tên> done → verify.md phải hết ô trống ngoài mục "## Người"; mục Người tuỳ chọn, không chặn, không đếm.
  verify --issue → chỉ nhận nhãn trong ISSUE_TAGS + toolchain.json "issue_tags".
  followup add → tối đa FOLLOWUP_MAX (toolchain.json "followup_max") followup mở mỗi feature; lỗi nặng không hẹn lại;
                 nguồn bug-hunter phải có --severity.
"""
import argparse
import hashlib
import json
import os
import posixpath
import re
import subprocess
import sys
import unicodedata
from datetime import datetime
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
STATE_REL = Path("docs/napoleon/state.json")
JOURNAL_REL = Path("docs/napoleon/journal.md")
FEATURES_REL = Path("docs/napoleon/features")
SOURCES_REL = Path("docs/sources")
SOURCES_SKIP = {".gitkeep", ".DS_Store"}
STEPS = ["spec", "plan", "build", "verify", "done"]
QUICK = "_quick"                               # chỗ chứa việc nhỏ của /quick; NAME_RE không cho feature thật trùng tên
TASK_STATUS = ["todo", "in_progress", "done", "blocked", "dropped"]
NAME_RE = re.compile(r"^[a-z0-9-]+$")
HUMAN_HEADING = re.compile(r"^##\s+Người\s*$", re.M)
BOX_RE = re.compile(r"^\s*- \[( |x|X)\]\s*(.*)$")
VERSION = 2
REPEAT_AT = 2                                  # một loại lỗi lặp tới mức này → bắt chặn bằng máy
TOOLCHAIN_REL = Path(".claude/instructions/toolchain.json")
# Nhãn tự do thì mỗi vòng verify đặt một tên mới, /retro không gom được lỗi lặp.
# Dự án thêm nhãn riêng ở toolchain.json → "issue_tags".
ISSUE_TAGS = ("hardcode", "ham-dai", "nhieu-tham-so", "thieu-test", "lech-spec", "lech-design", "chua-tra-doc",
              "trung-code", "hoi-quy", "co-khong-danh-tinh", "nuot-loi", "ban-sao-state", "giat")
SEVERITY = {"vua": "vừa", "nhe": "nhẹ"}        # "nang" không hẹn lại được: phải sửa trong vòng verify
TASK_STOP_AT = 3                               # task trượt cổng cùng loại lỗi chừng này lần liên tiếp → in DỪNG
VERIFY_STOP_AT = 3                             # verify fail chừng này lần liên tiếp → in DỪNG
FOLLOWUP_MAX = 5                              # followup mở tối đa mỗi feature; toolchain.json → "followup_max"


def now():
    return datetime.now().replace(microsecond=0).isoformat()


def die(msg):
    print(msg, file=sys.stderr)
    sys.exit(1)


def load_state(root):
    p = Path(root) / STATE_REL
    if not p.exists():
        die("chưa có state.json — chạy: state.py init")
    try:
        state = json.loads(p.read_text(encoding="utf-8"))
    except ValueError as e:
        die(f"state.json hỏng ({e}) — sửa tay hoặc xoá rồi init lại")
    return migrate(state)


def migrate(state):
    """state cũ (version 1) đọc được: thêm khoá mới với giá trị rỗng."""
    state.setdefault("version", VERSION)
    state.setdefault("features", {})
    state.setdefault("followups", [])
    for x in state["followups"]:
        x.setdefault("severity", "")
    for f in state["features"].values():
        f.setdefault("step", "spec")
        f.setdefault("tasks", [])
        f.setdefault("updated", "")
        f.setdefault("verify", [])
        f.setdefault("human", [])
        for r in f["verify"]:
            r.setdefault("result", "")
            r.setdefault("issues", [])
        for t in f.get("tasks", []):
            t.setdefault("commit", "")
            t.setdefault("checks", {})
            t.setdefault("routes", [])
            t.setdefault("base", "")
            t.setdefault("dropped", "")
            t.setdefault("changed", [])
            t.setdefault("test", {})
            t.setdefault("spans", [])
            t.setdefault("new", [])
            t.setdefault("reqs", [])
            t.setdefault("symbols", [])
            t.setdefault("gate_fail", no_gate_fail())
    state["version"] = VERSION
    return state


def save_state(root, state):
    p = Path(root) / STATE_REL
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, p)
    # báo cáo hỏng (kể cả sys.exit trong đó) không được chặn cổng task hay đổi mã thoát
    added = str(TOOLS) not in sys.path
    try:
        if added:
            sys.path.insert(0, str(TOOLS))
        try:
            sys.modules.pop("implementation", None)
            import implementation
            implementation.write(Path(root))
        finally:
            if added and str(TOOLS) in sys.path:
                sys.path.remove(str(TOOLS))
    except (Exception, SystemExit) as e:
        print(f"cảnh báo: không sinh được implementation.md ({e.__class__.__name__}: {e})", file=sys.stderr)


def append_journal(root, feature, note):
    p = Path(root) / JOURNAL_REL
    p.parent.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    with p.open("a", encoding="utf-8") as f:
        f.write(f"## {stamp} — {feature}\n{note}\n\n")


def toolchain(root):
    """toolchain.json dạng dict; thiếu hoặc hỏng → {} (các cổng dùng giá trị mặc định)."""
    try:
        data = json.loads((Path(root) / TOOLCHAIN_REL).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def empty_state():
    return {"version": VERSION, "features": {}, "followups": [],
            "last_session": {"feature": "", "note": "", "at": ""}, "sources": empty_sources()}


def empty_sources():
    return {"commit": "", "manifest": {}, "at": ""}


def sources_manifest(root):
    """path tương đối → sha256, cho mọi file trong docs/sources/."""
    base = Path(root) / SOURCES_REL
    out = {}
    if not base.is_dir():
        return out
    for f in sorted(base.rglob("*")):
        if not f.is_file() or f.name in SOURCES_SKIP:
            continue
        out[f.relative_to(root).as_posix()] = hashlib.sha256(f.read_bytes()).hexdigest()
    return out


def git(root, *args, timeout=20):
    try:
        return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return None


def git_head(root):
    r = git(root, "rev-parse", "HEAD", timeout=10)
    return r.stdout.strip() if r and r.returncode == 0 else ""


def dirty_outside_napoleon(root):
    r = git(root, "status", "--porcelain", "-z", timeout=10)
    if not r or r.returncode != 0:
        return False
    # -z: mục "XY path" ngăn bằng NUL; rename có thêm một mục path gốc không kèm "XY "
    for entry in r.stdout.split("\0"):
        path = entry[3:] if len(entry) > 3 and entry[2] == " " else entry
        if path and not path.startswith(str(STATE_REL.parent) + "/"):
            return True
    return False


def get_feature(state, name):
    if name not in state["features"]:
        die(f"không có feature '{name}'")
    return state["features"][name]


def get_task(feature, task_id):
    for t in feature["tasks"]:
        if t["id"] == task_id:
            return t
    die(f"không có task id {task_id}")


def split_csv(text):
    return [x.strip() for x in (text or "").split(",") if x.strip()]


def norm_paths(text):
    """Một file một cách viết: `./lib/a.dart` và `lib\\a.dart` không thành hai file khác nhau."""
    out = []
    for p in split_csv(text):
        p = posixpath.normpath(p.replace("\\", "/"))
        if p != "." and p not in out:
            out.append(p)
    return out


def parse_ints(text, flag):
    parts = split_csv(text)
    if not all(x.isascii() and x.isdigit() and int(x) > 0 for x in parts):
        die(f"{flag} phải là các số nguyên dương ngăn bằng dấu phẩy, vd 1,3")
    return sorted({int(x) for x in parts})


def no_gate_fail():
    return {"kinds": [], "n": 0}


def set_plan_fields(task, a):
    """Cờ có mặt thì thay nguyên danh sách; file khai --new luôn nằm trong files."""
    if a.reqs is not None:
        task["reqs"] = parse_ints(a.reqs, "--reqs")
    if a.files is not None:
        task["files"] = norm_paths(a.files)
    if a.new is not None:
        if a.files is None:
            # file mới khai lần trước chỉ vào files vì --new; đổi --new mà để lại thì plancheck đòi một file không ai tạo
            task["files"] = [p for p in task["files"] if p not in task["new"]]
        task["new"] = norm_paths(a.new)
    if a.symbols is not None:
        task["symbols"] = split_csv(a.symbols)
    task["files"] += [p for p in task["new"] if p not in task["files"]]


# ---- cổng ----

def run_tool(root, tool, *args, timeout=600):
    """(rc, output). rc = -1 nếu không chạy được."""
    try:
        r = subprocess.run([sys.executable, str(TOOLS / tool), "--root", str(root), *args],
                           capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        return -1, f"{tool} không chạy được ({e.__class__.__name__})"
    return r.returncode, (r.stdout + r.stderr).strip()


def gate_conform(root, files):
    """(ok, dòng kết quả). Thiếu rules.json → bỏ qua, không chặn."""
    args = ["--files", ",".join(files)] if files else []
    rc, out = run_tool(root, "conform.py", *args, timeout=300)
    last = out.splitlines()[-1] if out else ""
    if rc == 2:
        return True, f"bỏ qua (rules.json: {last})"
    if rc == -1:
        # timeout mà tính là đạt thì task done lách được mọi rule
        return False, f"{last} — chạy lại, hoặc --skip-conform khi người dùng đồng ý"
    return rc == 0, last or f"exit {rc}"


def test_detail(result, tail, mode="", files=None, command=""):
    return {"mode": mode, "files": files or [], "command": command, "result": result, "tail": tail[:160]}


def gate_tests(root, base, timeout):
    """(ok, dòng kết quả, detail). Lệnh test lấy từ affected.py → toolchain.json."""
    rc, out = run_tool(root, "affected.py", "--base", base or "HEAD", "--json", timeout=120)
    if rc != 0:
        msg = f"bỏ qua (affected.py: {out.splitlines()[-1] if out else rc})"
        return True, msg, test_detail("bỏ qua", msg)
    try:
        d = json.loads(out)
    except ValueError:
        msg = "bỏ qua (affected.py trả dữ liệu lạ)"
        return True, msg, test_detail("bỏ qua", msg)
    mode, files, cmd = d["mode"], list(d.get("tests") or []), d["command"]
    if not cmd:
        msg = f"không có test để chạy ({d['reason']})"
        return True, msg, test_detail("không có test", msg, mode, files)
    try:
        r = subprocess.run(cmd, shell=True, cwd=str(root), capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        msg = f"{cmd} — không xong ({e.__class__.__name__})"
        return False, msg, test_detail("FAIL", msg, mode, files, cmd)
    lines = [ln for ln in (r.stdout + r.stderr).strip().splitlines() if ln.strip()]
    tail = lines[-1][:160] if lines else ""
    result = "pass" if r.returncode == 0 else "FAIL"
    return r.returncode == 0, f"{d['reason']} → {result}: {tail}", test_detail(result, tail, mode, files, cmd)


def changed_since(root, base):
    """File đổi của cây làm việc so với base; rỗng khi không git hoặc base rỗng."""
    if not base:
        return []
    kinds = {}
    r = git(root, "diff", "--name-status", "-M", "-z", base)
    if r and r.returncode == 0:
        parts = r.stdout.split("\0")
        i = 0
        while i < len(parts) and parts[i]:
            code = parts[i][0]
            if code in ("R", "C"):
                path, i = parts[i + 2], i + 3
            else:
                path, i = parts[i + 1], i + 2
            kinds[path] = {"A": "thêm", "D": "xoá", "R": "đổi tên"}.get(code, "sửa")
    r = git(root, "ls-files", "--others", "--exclude-standard", "-z")
    if r and r.returncode == 0:
        for path in filter(None, r.stdout.split("\0")):
            kinds.setdefault(path, "thêm")
    skip = {str(STATE_REL), "docs/napoleon/implementation.md"}
    return [{"path": p, "kind": k} for p, k in sorted(kinds.items()) if p not in skip]


def merge_changed(old, new):
    """Task mở lại có mốc mới: giữ file của lần done trước, lần mới thắng khi trùng path."""
    by_path = {c["path"]: c for c in old or []}
    by_path.update({c["path"]: c for c in new})
    return [by_path[p] for p in sorted(by_path)]


def verify_boxes(root, name):
    """(chưa tick ngoài mục Người, chưa tick trong mục Người) hoặc None nếu không có verify.md."""
    p = Path(root) / FEATURES_REL / name / "verify.md"
    if not p.exists():
        return None
    machine, human = [], []
    in_human = False
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("## "):
            in_human = bool(HUMAN_HEADING.match(line))
            continue
        m = BOX_RE.match(line)
        if m and m.group(1) == " ":
            (human if in_human else machine).append(m.group(2).strip())
    return machine, human


# ---- lệnh ----

def cmd_init(root, _):
    if (Path(root) / STATE_REL).exists():
        die("state.json đã tồn tại")
    save_state(root, empty_state())
    print(f"đã tạo {STATE_REL}")


def brief_lines(state):
    lines = []
    ls = state["last_session"]
    if ls["feature"]:
        lines.append(f"phiên trước: {ls['feature']} — {ls['note']}")
    for name, f in state["features"].items():
        if f["step"] == "done":
            continue
        cur = [t for t in f["tasks"] if t["status"] in ("in_progress", "blocked")]
        todo = sum(1 for t in f["tasks"] if t["status"] == "todo")
        if name == QUICK and not cur:
            continue
        s = "việc nhỏ (/quick)" if name == QUICK else f"{name}: bước {f['step']}, {todo} task chờ"
        if cur:
            t = cur[0]
            s += f", đang: #{t['id']} {t['title']}" + (f" [BLOCK: {t['blocker']}]" if t["status"] == "blocked" else "")
        lines.append(s)
    open_fu = [x for x in state.get("followups", []) if x["status"] == "open"]
    if open_fu:
        lines.append(f"followup chờ: {len(open_fu)} — state.py followup list")
    if not lines:
        done = sum(1 for n in state["features"] if n != QUICK)
        quick = sum(1 for t in state["features"].get(QUICK, {}).get("tasks", []) if t["status"] == "done")
        s = f"không feature nào đang dở, {done} feature đã done" if done else "chưa có feature nào"
        lines.append(s + (f"; {quick} việc nhỏ (/quick) đã xong" if quick else ""))
    return lines[:5]


def cmd_show(root, a):
    state = load_state(root)
    if a.json:
        print(json.dumps(state, ensure_ascii=False, indent=2))
        return
    if a.brief:
        print("\n".join(brief_lines(state)))
        return
    for name, f in state["features"].items():
        tasks = f["tasks"]
        if name == QUICK:
            # việc nhỏ đã xong nằm trong implementation.md; in lại ở đây thì /where dài dần mãi
            tasks = [t for t in tasks if t["status"] != "done"]
            print(f"việc nhỏ (/quick): {len(f['tasks']) - len(tasks)} việc nhỏ đã xong")
        else:
            print(f"{name} [{f['step']}] cập nhật {f['updated']}")
        for t in tasks:
            note = f" ({t['blocker']})" if t["status"] == "blocked" else f" ({t['dropped']})" if t["status"] == "dropped" else ""
            print(f"  #{t['id']} {t['status']:<11} {t['title']}{note}")
    for x in open_followups(state):
        print("followup " + followup_line(x))
    ls = state["last_session"]
    if ls["feature"]:
        print(f"phiên trước ({ls['at']}): {ls['feature']} — {ls['note']}")
    if not state["features"]:
        print("chưa có feature nào")


def sync_human(root, state, name):
    """Đồng bộ mục Người trong verify.md vào state (giữ tick đã có)."""
    boxes = verify_boxes(root, name)
    f = state["features"][name]
    if boxes is None:
        return f["human"]
    done = {h["text"]: h["done"] for h in f["human"]}
    p = Path(root) / FEATURES_REL / name / "verify.md"
    items, in_human = [], False
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("## "):
            in_human = bool(HUMAN_HEADING.match(line))
            continue
        m = BOX_RE.match(line)
        if m and in_human:
            text = m.group(2).strip()
            items.append({"text": text, "done": m.group(1) != " " or done.get(text, False)})
    f["human"] = items
    return items


SPEC_REQ_HEADINGS = ("Yêu cầu", "Kịch bản lần hai")   # hai mục có dòng đánh số mà task phải nhận qua --reqs
REQ_FORMAT = "mỗi yêu cầu một dòng `1. Khi … thì …` ngay dưới `## Yêu cầu` (không checkbox, không in đậm số, không bảng)"


def is_placeholder(text):
    """Chữ giữ chỗ chưa viết: `<Khi … thì …>`, `Khi … thì …`, `Khi <bấm nút> thì <…>`, `TODO: …`, `[điền sau]`, `N/A`.

    Phần trong ngoặc kép hay backtick là chữ thật của UI/code (`"Đang tải…"`, `List<…>`), không xét.
    """
    t = re.sub(r"`[^`]*`|\"[^\"]*\"|“[^”]*”|'[^']*'", "", text).strip()
    return bool(re.fullmatch(r"<[^>]*>", t) or re.search(r"…|\.\.\.", t)
                or re.search(r"<[^<>]*\s[^<>]*>", t)            # <bấm nút>: tên widget không có dấu cách
                or re.search(r"(?i)\[\s*(?:điền|todo|tbd|\s*\])", t)    # [điền sau], [TODO], []; link [x](y) thì không
                or re.match(r"(?i)(?:todo|tbd|n/a)\b", t)
                or re.fullmatch(r"\?+", t))


def requirement_lines(root, name, headings=("Yêu cầu",)):
    """[(số, chữ)] của các dòng đánh số mức nông nhất dưới những mục `## <heading>`; None khi chưa có spec.md.

    Nhận cả `4. …` lẫn `- 4. …` (mục "Kịch bản lần hai" là danh sách). Dòng giữ chỗ vẫn trả về; lọc bằng is_placeholder.
    """
    p = Path(root) / FEATURES_REL / name / "spec.md"
    if not p.is_file():
        return None
    found, inside, section = [], False, 0
    wanted = "|".join(re.escape(h) for h in headings)
    text = unicodedata.normalize("NFC", p.read_text(encoding="utf-8-sig", errors="replace"))
    for line in text.splitlines():
        if re.match(r"##\s", line):
            inside = bool(re.match(rf"##\s+(\d+\.\s*)?({wanted})", line))
            section += 1
            continue
        m = re.match(r"^(\s*)(?:[-*]\s+)?(\d+)[.)]\s+(\S.*)$", line)
        if inside and m:
            found.append((section, len(m.group(1).expandtabs(4)), int(m.group(2)), m.group(3).strip()))
    # dòng đánh số thụt sâu hơn mức nông nhất của mục là chi tiết của yêu cầu phía trên, không phải yêu cầu
    top = {}
    for sec, indent, _, _ in found:
        top[sec] = min(indent, top.get(sec, indent))
    return [(n, txt) for sec, indent, n, txt in found if indent == top[sec]]


def requirement_ids(root, name, headings=("Yêu cầu",)):
    """Số của các yêu cầu đã viết thật (không tính dòng giữ chỗ); None khi chưa có spec.md."""
    lines = requirement_lines(root, name, headings)
    return None if lines is None else [n for n, txt in lines if not is_placeholder(txt)]


def spec_requirements(root, name):
    ids = requirement_ids(root, name)
    return None if ids is None else len(ids)


def uncovered(root, name, tasks):
    """Số yêu cầu trong spec mà không task nào trong `tasks` nhận qua --reqs; rỗng khi chưa có spec.md."""
    reqs = set(requirement_ids(root, name, SPEC_REQ_HEADINGS) or [])
    return sorted(reqs - {n for t in tasks for n in t.get("reqs", [])})


def requirement_snapshot(root, name):
    """{mục: [số]} lúc vào build: spec bị gọt hay đánh số lại trong lúc build thì so với mốc này mới thấy."""
    return {h: requirement_ids(root, name, (h,)) or [] for h in SPEC_REQ_HEADINGS}


def lost_requirements(before, after):
    return [n for h in SPEC_REQ_HEADINGS for n in (before or {}).get(h, []) if n not in after.get(h, [])]


def code_changed_since(root, base):
    """File có trong git đổi so với base (đã commit hay chưa), trừ docs/napoleon/; rỗng khi không có git hay base."""
    if not base:
        return []
    r = git(root, "diff", "--name-only", "-z", base)
    if not r or r.returncode != 0:
        return []
    return sorted(p for p in r.stdout.split("\0") if p and not p.startswith(str(STATE_REL.parent) + "/"))


def gate_step(root, name, f, target):
    """Chỉ tiến một bước, và chỉ khi bước hiện tại đã có sản phẩm của nó. Lùi thì luôn được."""
    if f["step"] not in STEPS:
        if target == "spec":
            return
        die(f"bước hiện tại của '{name}' là '{f['step']}', không có trong {STEPS} (state.json bị sửa tay?)\n"
            f"→ state.py feature step {name} spec rồi tiến lại; sản phẩm còn đủ thì cổng cho qua")
    cur, new = STEPS.index(f["step"]), STEPS.index(target)
    if new <= cur:
        return
    if new > cur + 1:
        die(f"không nhảy bước: '{name}' đang ở {f['step']}, bước kế là {STEPS[cur + 1]}")
    d = FEATURES_REL / name
    live = [t for t in f["tasks"] if t["status"] != "dropped"]
    undone = [t for t in live if t["status"] != "done"]
    if target in ("build", "verify") and not live:
        die(f"chưa sang {target} được: chưa có task nào (không tính task đã bỏ)\n→ state.py task add {name} \"<việc>\" --files <file>")
    if target == "plan":
        lines = requirement_lines(root, name, SPEC_REQ_HEADINGS)
        held = [n for n, txt in lines or [] if is_placeholder(txt)]
        if held and spec_requirements(root, name):
            die(f"chưa sang plan được: {d / 'spec.md'} còn yêu cầu chưa viết (chữ giữ chỗ): "
                + ", ".join(f"#{n}" for n in held) + "\n→ viết nốt hoặc xoá các dòng đó rồi chạy lại")
        n = spec_requirements(root, name)
        if not n:
            die(f"chưa sang plan được: {d / 'spec.md'} " + ("chưa có" if n is None else "chưa có yêu cầu đánh số nào dưới mục '## Yêu cầu'")
                + f"\n→ {REQ_FORMAT}")
    elif target == "build":
        if not (Path(root) / d / "plan.md").is_file():
            die(f"chưa sang build được: chưa có {d / 'plan.md'}")
        # auto không có người đọc plan trước khi build; tool không chạy được cũng là trượt
        rc, out = run_tool(root, "plancheck.py", name, timeout=60)
        if rc != 0:
            die(f"chưa sang build được: plan chưa khớp\n{out}\n"
                f"→ state.py task set {name} <id> --files/--new/--reqs/--symbols, hoặc sửa spec.md")
    elif target in ("verify", "done") and undone:
        die(f"chưa sang {target} được: còn {len(undone)} task chưa done: "
            + ", ".join(f"#{t['id']} {t['status']}" for t in undone)
            + (f"\n→ state.py task done {name} <id>; task blocked thì state.py task start {name} <id> rồi làm tiếp;"
               f" task không còn cần thì hỏi người dùng rồi state.py task drop {name} <id> \"<lý do>\""
               if target == "verify" else f"\n→ state.py feature step {name} build, làm xong task rồi verify lại"))
    if target == "verify":
        # spec bị gọt, đánh số lại hay thêm yêu cầu giữa chừng thì "mọi task done" không còn nghĩa là feature xong
        lost = lost_requirements(f.get("reqs_at_build"), requirement_snapshot(root, name))
        if lost:
            die(f"chưa sang verify được: spec.md không còn yêu cầu " + ", ".join(f"#{n}" for n in lost)
                + " so với lúc vào build (xoá, thành chữ giữ chỗ, hay đánh số lại)\n"
                f"→ đổi yêu cầu là việc của bước plan: hỏi người dùng, state.py feature step {name} plan, sửa spec, rồi build lại")
        left = uncovered(root, name, live)
        if left:
            die(f"chưa sang verify được: yêu cầu " + ", ".join(f"#{n}" for n in left) + " không còn task nào nhận\n"
                f"→ state.py task add {name} \"<việc>\" --reqs <số> (hoặc task set {name} <id> --reqs); "
                f"yêu cầu không làm nữa thì hỏi người dùng rồi state.py feature step {name} plan để sửa spec")
    # pass ghi trước lần lùi về build không tính: code đã đổi sau lần verify đó
    fresh = f["verify"][f.get("verify_from", 0):]
    if target == "done" and (not fresh or fresh[-1]["result"] != "pass"):
        last = fresh[-1]["result"] if fresh else "chưa ghi lần nào từ khi vào bước verify"
        die(f"chưa sang done được: kết quả verify gần nhất: {last}\n"
            f"→ verify đạt thì state.py verify {name} pass; trượt thì state.py feature step {name} build")


def cmd_feature(root, a):
    state = load_state(root)
    if a.action == "add":
        if not NAME_RE.match(a.name):
            die("tên feature chỉ gồm [a-z0-9-]")
        if a.name in state["features"]:
            die(f"feature '{a.name}' đã có")
        state["features"][a.name] = {"step": "spec", "tasks": [], "verify": [], "human": [], "updated": now()}
    elif a.action == "step":
        if a.step not in STEPS:
            die(f"bước phải là một trong {STEPS}")
        if a.name == QUICK:
            die(f"'{QUICK}' là chỗ chứa việc nhỏ của /quick, không có bước\n→ đóng việc: state.py task done {QUICK} <id>")
        f = get_feature(state, a.name)
        gate_step(root, a.name, f, a.step)
        if a.step == "done":
            boxes = verify_boxes(root, a.name)
            if boxes is None:
                die(f"chưa có {FEATURES_REL / a.name / 'verify.md'} — chạy bước verify trước")
            machine, human = boxes
            if machine:
                die(f"verify.md còn {len(machine)} ô chưa tick ngoài mục Người, ví dụ: {machine[0][:70]}\n"
                    f"→ về bước build sửa, hoặc chạy lại lệnh rồi tick")
            sync_human(root, state, a.name)        # mục Người tuỳ chọn: giữ để `human list`, không nhắc như nợ
            repeats = repeated_issues(state)
            if repeats:
                print("lỗi lặp cần chặn bằng máy (chạy /retro): " + ", ".join(f"{k}×{v}" for k, v in repeats))
        if a.step == "verify" and f["step"] != "verify":
            f["verify_from"], f["verify_base"] = len(f["verify"]), git_head(root)
        if a.step == "build" and f["step"] == "plan":
            snap = requirement_snapshot(root, a.name)
            lost = lost_requirements(f.get("reqs_at_build"), snap)
            if lost:
                append_journal(root, a.name, "spec bỏ yêu cầu " + ", ".join(f"#{n}" for n in lost) + " so với lần build trước")
            f["reqs_at_build"] = snap
        f["step"] = a.step
        f["updated"] = now()
    elif a.action == "show":
        print(json.dumps(get_feature(state, a.name), ensure_ascii=False, indent=2))
        return
    save_state(root, state)


def repeated_issues(state):
    """[(tag, số feature gặp)] cho tag xuất hiện ở ≥ REPEAT_AT feature."""
    seen = {}
    for name, f in state["features"].items():
        for r in f.get("verify", []):
            for tag in r.get("issues", []):
                seen.setdefault(tag, set()).add(name)
    return sorted(((t, len(v)) for t, v in seen.items() if len(v) >= REPEAT_AT), key=lambda x: -x[1])


def span_now():
    """Có độ lệch múi giờ: usage.py so mốc này với transcript ghi UTC, kể cả khi đọc ở máy khác múi."""
    return datetime.now().astimezone().replace(microsecond=0).isoformat()


def close_span(task):
    """Quãng làm việc [start, end] là mốc để usage.py cộng thời gian và token của task."""
    if task["spans"] and not task["spans"][-1][1]:
        task["spans"][-1][1] = span_now()


def new_task(feature, title, a):
    tid = max([t["id"] for t in feature["tasks"]], default=0) + 1
    t = {"id": tid, "title": title, "status": "todo", "files": [], "blocker": "",
         "commit": "", "checks": {}, "routes": split_csv(a.routes), "base": "", "changed": [], "test": {},
         "spans": [], "new": [], "reqs": [], "symbols": [], "gate_fail": no_gate_fail()}
    set_plan_fields(t, a)
    feature["tasks"].append(t)
    return t


def start_task(root, state, t):
    # mở lại task đã done: mốc mới, để diff và (+n) không ôm việc của các task đóng sau nó
    if not t["base"] or t["status"] == "done":
        t["base"] = git_head(root)
    t["status"], t["blocker"], t["dropped"], t["gate_fail"] = "in_progress", "", "", no_gate_fail()
    if not (t["spans"] and not t["spans"][-1][1]):
        # task khác bỏ dở mà quãng còn mở sẽ ôm token của task này
        for other in (x for ft in state["features"].values() for x in ft["tasks"]):
            close_span(other)
        t["spans"].append([span_now(), ""])
    if dirty_outside_napoleon(root):
        print("cảnh báo: cây làm việc còn thay đổi chưa commit — commit task trước để diff của task này không gộp",
              file=sys.stderr)


def cmd_quick(root, a):
    """Việc nhỏ không cần spec/plan vẫn phải có mốc diff và đi qua cổng task done."""
    title = a.title.strip()
    if not title:
        die("quick cần mô tả việc: state.py quick \"<việc>\" [--files a,b]")
    state = load_state(root)
    # code đổi dưới chân bước verify thì kết quả verifier/bug-hunter không còn ứng với code nữa
    for name in (n for n, x in state["features"].items() if n != QUICK and x["step"] == "verify"):
        die(f"'{name}' đang ở bước verify: sửa code lúc này làm kết quả verify không còn đúng\n"
            f"→ lỗi của feature đó: state.py feature step {name} build rồi task add/start; việc khác: chờ verify xong")
    f = state["features"].setdefault(QUICK, {"step": "build", "tasks": [], "verify": [], "human": [], "updated": now()})
    # hai việc nhỏ cùng mở thì diff và test theo diff của chúng gộp vào nhau
    for cur in (x for x in f["tasks"] if x["status"] == "in_progress"):
        die(f"việc nhỏ #{cur['id']} còn dở: {cur['title']}\n→ đóng: state.py task done {QUICK} {cur['id']}"
            f" · gác lại: state.py task block {QUICK} {cur['id']} \"<lý do>\"")
    t = new_task(f, title, a)
    start_task(root, state, t)
    f["updated"] = now()
    save_state(root, state)
    print(t["id"])


def cmd_task(root, a):
    state = load_state(root)
    f = get_feature(state, a.feature)
    if a.action == "add":
        if f["step"] == "done":
            die(f"'{a.feature}' đã done, task thêm vào sẽ không ai thấy\n→ state.py feature step {a.feature} build rồi task add")
        print(new_task(f, a.title, a)["id"])
        save_state(root, state)
        return
    if a.action == "set":
        if f["step"] == "done":
            die(f"'{a.feature}' đã done\n→ state.py feature step {a.feature} build rồi task set")
        if all(v is None for v in (a.files, a.new, a.reqs, a.symbols)):
            die("task set cần ít nhất một cờ: --files, --new, --reqs, --symbols")
        set_plan_fields(get_task(f, a.id), a)
        f["updated"] = now()
        save_state(root, state)
        return
    if a.action in ("start", "done", "block") and f["step"] != "build":
        back = f["step"] in STEPS and STEPS.index(f["step"]) > STEPS.index("build")
        die(f"task chỉ {a.action} được ở bước build; '{a.feature}' đang ở {f['step']}\n→ state.py feature step {a.feature} "
            + ("build" if back else "<bước kế> (cổng sẽ nói còn thiếu gì)"))
    if a.action == "done":
        t = get_task(f, a.id)
        base = t["base"] or git_head(root)
        if not t["base"]:
            t["base"] = base
        checks, failed = {}, []
        if a.skip_conform:
            checks["conform"] = "bỏ qua theo cờ --skip-conform"
        else:
            ok, msg = gate_conform(root, t.get("files") or [])
            checks["conform"] = msg
            failed += [] if ok else [f"conform: {msg}"]
        if a.skip_tests:
            checks["test"] = "bỏ qua theo cờ --skip-tests"
            detail = test_detail("bỏ qua", checks["test"])
        elif failed:
            # bộ test đầy đủ mất cả phút; conform trượt thì đằng nào cũng phải chạy lại
            checks["test"] = "chưa chạy (conform trượt trước)"
            detail = test_detail("bỏ qua", checks["test"])
        else:
            ok, msg, detail = gate_tests(root, base, a.timeout)
            checks["test"] = msg
            failed += [] if ok else [f"test: {msg}"]
        for k, v in checks.items():
            print(f"{k}: {v}")
        changed = changed_since(root, base)
        t["checks"], t["test"] = checks, detail
        t["changed"] = merge_changed(t["changed"], changed) if t["commit"] else changed
        if failed:
            kinds = sorted(x.split(":", 1)[0] for x in failed)
            # đổi loại lỗi là đang tiến; cùng loại lặp lại là kẹt
            n = t["gate_fail"]["n"] + 1 if t["gate_fail"]["kinds"] == kinds else 1
            t["gate_fail"] = {"kinds": kinds, "n": n}
            save_state(root, state)            # giữ kết quả kiểm để phiên sau đọc được
            stop = (f"\nDỪNG: task #{t['id']} trượt cổng {n} lần liên tiếp ({', '.join(kinds)}) → "
                    f"state.py task block {a.feature} {t['id']} \"<lý do>\" rồi hỏi người dùng") if n % TASK_STOP_AT == 0 else ""
            die("task chưa done — sửa rồi chạy lại:\n- " + "\n- ".join(failed) + stop)
        t["status"], t["blocker"], t["dropped"], t["gate_fail"] = "done", "", "", no_gate_fail()
        t["commit"] = git_head(root)
        close_span(t)
    else:
        t = get_task(f, a.id)
        if a.action == "start":
            start_task(root, state, t)
        elif a.action == "block":
            if t["status"] == "done":
                die(f"task #{t['id']} đã done, không chặn được\n→ cần làm lại thì state.py task start {a.feature} {t['id']}")
            t["status"], t["blocker"] = "blocked", a.reason
            close_span(t)
        elif a.action == "drop":
            if f["step"] == "done" or t["status"] == "done":
                die("việc đã xong thì không bỏ được: task done giữ nguyên, feature done thì state.py feature step <tên> build trước")
            if not a.reason.strip():
                die("task drop cần lý do: ai quyết bỏ, vì sao")
            others = [x for x in f["tasks"] if x is not t and x["status"] != "dropped"]
            lost = sorted(set(uncovered(root, a.feature, others)) - set(uncovered(root, a.feature, others + [t])))
            if lost:
                die(f"task #{t['id']} là task duy nhất nhận yêu cầu " + ", ".join(f"#{n}" for n in lost) + "\n"
                    f"→ bỏ cả yêu cầu thì hỏi người dùng, state.py feature step {a.feature} plan, bỏ yêu cầu khỏi "
                    f"{FEATURES_REL / a.feature / 'spec.md'} rồi drop lại; không thì làm task này")
            t["status"], t["blocker"], t["dropped"] = "dropped", "", a.reason.strip()
            close_span(t)
            # auto không có người đứng xem: việc bị bỏ phải nằm ở chỗ người dùng đọc lại được
            append_journal(root, a.feature, f"task drop #{t['id']} {t['title']}: {t['dropped']}")
    f["updated"] = now()
    save_state(root, state)


def cmd_verify(root, a):
    state = load_state(root)
    f = get_feature(state, a.feature)
    if f["step"] != "verify":
        die(f"kết quả verify chỉ ghi được ở bước verify; '{a.feature}' đang ở {f['step']}\n"
            f"→ state.py feature step {a.feature} verify")
    fresh = f["verify"][f.get("verify_from", 0):]
    if a.result == "pass" and fresh and fresh[-1]["result"] == "fail":
        die(f"lần verify trước trong lượt này là fail; chưa về build sửa thì pass chỉ là đổi lời\n"
            f"→ state.py feature step {a.feature} build, sửa, rồi feature step {a.feature} verify và verify lại")
    head = git_head(root)
    if a.result == "pass":
        moved = code_changed_since(root, f.get("verify_base", ""))
        if moved:
            die(f"code đổi từ lúc vào bước verify: {', '.join(moved[:5])}" + (" …" if len(moved) > 5 else "")
                + f"\n→ kết quả verify là của code cũ: state.py feature step {a.feature} build rồi verify lại")
        fails = [r for r in f["verify"] if r["result"] == "fail"]
        last_fail = fails[-1] if fails and f["verify"][-1]["result"] == "fail" else None
        if last_fail and last_fail.get("head") and not code_changed_since(root, last_fail["head"]) and not a.override:
            die("lần verify trước là fail mà code chưa đổi gì từ đó\n"
                f"→ về build sửa (state.py feature step {a.feature} build); fail đó ghi nhầm thì hỏi người dùng rồi "
                f"verify {a.feature} pass --override \"<ai xác nhận, vì sao>\"")
    extra =[t for t in toolchain(root).get("issue_tags") or [] if isinstance(t, str)]
    known = [*ISSUE_TAGS, *extra]
    unknown = sorted(set(a.issue or []) - set(known))
    if unknown:
        die(f"nhãn --issue lạ: {', '.join(unknown)}\n"
            f"nhãn dùng được: {', '.join(known)}\n"
            f"→ chọn nhãn gần nhất và ghi chi tiết vào --note; loại lỗi mới thật sự → thêm vào "
            f"{TOOLCHAIN_REL} khoá \"issue_tags\"")
    note = " · ".join(x for x in (a.note, a.override and f"override: {a.override}") if x)
    f["verify"].append({"at": now(), "result": a.result, "issues": sorted(set(a.issue or [])), "note": note, "head": head})
    f["updated"] = now()
    if a.override:
        append_journal(root, a.feature, f"verify pass ghi đè lần fail trước: {a.override}")
    rounds = len(f["verify"])
    save_state(root, state)
    print(f"verify lần {rounds}: {a.result}" + (f" — {', '.join(sorted(set(a.issue or [])))}" if a.issue else ""))
    if a.result == "fail":
        streak = 0
        for r in reversed(f["verify"]):
            if r["result"] != "fail":
                break
            streak += 1
        if streak % VERIFY_STOP_AT == 0:
            print(f"DỪNG: verify fail {streak} lần liên tiếp → hỏi người dùng trước khi sửa tiếp", file=sys.stderr)
        else:
            print(f"→ về bước build: state.py feature step {a.feature} build")
    for tag, n in repeated_issues(state):
        if tag in (a.issue or []):
            print(f"lỗi '{tag}' đã gặp ở {n} feature → /retro để chặn bằng máy")


def cmd_human(root, a):
    state = load_state(root)
    get_feature(state, a.feature)
    items = sync_human(root, state, a.feature)
    if a.action == "list":
        for i, h in enumerate(items, 1):
            print(f"{i}. [{'x' if h['done'] else ' '}] {h['text']}")
        if not items:
            print("không có mục Người trong verify.md")
    elif a.action == "tick-all":
        for h in items:
            h["done"] = True
        print(f"đã tick {len(items)} mục")
    else:
        if not 1 <= a.n <= len(items):
            die(f"số thứ tự phải trong 1..{len(items)}")
        items[a.n - 1]["done"] = True
        print(f"đã tick: {items[a.n - 1]['text']}")
    save_state(root, state)


def open_followups(state):
    """Followup đang mở, mức vừa trước, nhẹ sau, chưa phân mức cuối; cùng mức theo id."""
    rank = {k: i for i, k in enumerate(SEVERITY)}
    return sorted((x for x in state.get("followups", []) if x["status"] == "open"),
                  key=lambda x: (rank.get(x.get("severity"), len(rank)), x["id"]))


def followup_line(x):
    level = f" ({SEVERITY[x['severity']]})" if x.get("severity") in SEVERITY else ""
    return f"#{x['id']}{level} [{x['feature']}] {x['text']}" + (f" ({x['source']})" if x["source"] else "")


def followup_max(root):
    n = toolchain(root).get("followup_max")
    return n if isinstance(n, int) and not isinstance(n, bool) and n > 0 else FOLLOWUP_MAX


def cmd_followup(root, a):
    state = load_state(root)
    if a.action == "add":
        get_feature(state, a.feature)
        if a.severity == "nang":
            die("lỗi nặng không hẹn lại: state.py verify <feature> fail rồi về build, viết test tái hiện và sửa")
        if a.source == "bug-hunter" and not a.severity:
            die("followup từ bug-hunter phải kèm mức: --severity vua|nhe (theo cột Mức của agent)")
        cap = followup_max(root)
        mine = [x for x in open_followups(state) if x["feature"] == a.feature]
        if len(mine) >= cap:
            die(f"feature '{a.feature}' đã có {len(mine)} followup mở (tối đa {cap}) — sửa bớt ngay trong feature này, "
                f"đóng việc đã xong bằng `state.py followup done <id>`, hoặc ghi lỗi nhẹ vào verify.md thay vì hẹn lại:\n"
                + "\n".join("  " + followup_line(x) for x in mine))
        fid = max([x["id"] for x in state["followups"]], default=0) + 1
        state["followups"].append({"id": fid, "feature": a.feature, "text": a.text, "source": a.source or "",
                                   "severity": a.severity or "", "status": "open", "at": now()})
        print(fid)
    elif a.action == "list":
        done = [x for x in state["followups"] if x["status"] != "open"] if a.all else []
        for x in open_followups(state):
            print(followup_line(x))
        for x in done:
            print(f"{followup_line(x)} [{x['status']}]")
        if not state["followups"]:
            print("không có followup")
    elif a.action == "done":
        for x in state["followups"]:
            if x["id"] == a.id:
                x["status"] = "done"
                break
        else:
            die(f"không có followup #{a.id}")
    save_state(root, state)


def cmd_session(root, a):
    state = load_state(root)
    get_feature(state, a.feature)
    state["last_session"] = {"feature": a.feature, "note": a.note, "at": now()}
    save_state(root, state)
    append_journal(root, a.feature, a.note)


def cmd_sources(root, a):
    state = load_state(root)
    src = state.get("sources") or empty_sources()
    if a.action == "show":
        print(json.dumps(src, ensure_ascii=False, indent=2))
        return
    manifest = sources_manifest(root)
    if a.path:
        # Đánh mốc từng file mà không nuốt thay đổi của file khác chưa đồng bộ; commit/at của mốc chung giữ nguyên.
        if not src.get("at"):
            die("chưa có mốc chung: chạy `state.py sources mark` trước")
        kept = dict(src.get("manifest") or {})
        for p in a.path:
            rel = Path(p).as_posix()
            if not rel.startswith(SOURCES_REL.as_posix() + "/"):
                die(f"{rel} không nằm trong {SOURCES_REL}")
            if rel in manifest:
                kept[rel] = manifest[rel]
            else:
                kept.pop(rel, None)
        src["manifest"] = kept
        src.setdefault("partial", []).extend({"path": Path(p).as_posix(), "at": now()} for p in a.path)
        state["sources"] = src
        save_state(root, state)
        print(f"đã đánh mốc riêng {len(a.path)} file; mốc chung giữ {src['at']}")
        return
    state["sources"] = {"commit": git_head(root), "manifest": manifest, "at": now()}
    save_state(root, state)
    print(f"đã đánh mốc {len(manifest)} file trong {SOURCES_REL}")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--root", default=".")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("init")

    s = sub.add_parser("show")
    s.add_argument("--brief", action="store_true")
    s.add_argument("--json", action="store_true")

    fe = sub.add_parser("feature").add_subparsers(dest="action", required=True)
    x = fe.add_parser("add"); x.add_argument("name")
    x = fe.add_parser("step"); x.add_argument("name"); x.add_argument("step")
    x = fe.add_parser("show"); x.add_argument("name")

    ta = sub.add_parser("task").add_subparsers(dest="action", required=True)
    x = ta.add_parser("add"); x.add_argument("feature"); x.add_argument("title"); x.add_argument("--routes")
    y = ta.add_parser("set"); y.add_argument("feature"); y.add_argument("id", type=int)
    for sp in (x, y):
        sp.add_argument("--files", help="file task đụng tới, ngăn bằng dấu phẩy")
        sp.add_argument("--new", help="file task sẽ tạo (chưa tồn tại)")
        sp.add_argument("--reqs", help="số yêu cầu trong spec.md mà task nhận, vd 1,3")
        sp.add_argument("--symbols", help="symbol đã có mà task sẽ sửa; plancheck.py tra trong index codegraph")
    x = ta.add_parser("start"); x.add_argument("feature"); x.add_argument("id", type=int)
    x = ta.add_parser("done"); x.add_argument("feature"); x.add_argument("id", type=int)
    x.add_argument("--skip-tests", action="store_true"); x.add_argument("--skip-conform", action="store_true")
    x.add_argument("--timeout", type=int, default=900)
    x = ta.add_parser("block"); x.add_argument("feature"); x.add_argument("id", type=int); x.add_argument("reason")
    x = ta.add_parser("drop"); x.add_argument("feature"); x.add_argument("id", type=int); x.add_argument("reason")

    qu = sub.add_parser("quick")
    qu.add_argument("title")
    qu.add_argument("--files", help="file sẽ sửa, kể cả file test; ngăn bằng dấu phẩy")
    qu.add_argument("--new", help="file sẽ tạo (chưa tồn tại), ngăn bằng dấu phẩy")
    qu.add_argument("--symbols")
    qu.set_defaults(reqs=None, routes=None)

    ve = sub.add_parser("verify")
    ve.add_argument("feature"); ve.add_argument("result", choices=["pass", "fail"])
    ve.add_argument("--issue", action="append", help="nhãn ngắn loại lỗi, lặp được: --issue hardcode --issue ham-dai")
    ve.add_argument("--note")
    ve.add_argument("--override", help="pass dù lần fail trước chưa kèm sửa code: ghi ai xác nhận fail đó nhầm")

    hu = sub.add_parser("human")
    hu.add_argument("feature"); hu.add_argument("action", choices=["list", "tick", "tick-all"])
    hu.add_argument("n", type=int, nargs="?")

    fu = sub.add_parser("followup").add_subparsers(dest="action", required=True)
    x = fu.add_parser("add"); x.add_argument("feature"); x.add_argument("text"); x.add_argument("--source")
    x.add_argument("--severity", choices=["nang", *SEVERITY], help="mức lỗi; bắt buộc khi --source bug-hunter")
    x = fu.add_parser("list"); x.add_argument("--all", action="store_true")
    x = fu.add_parser("done"); x.add_argument("id", type=int)

    se = sub.add_parser("session").add_subparsers(dest="action", required=True)
    x = se.add_parser("note"); x.add_argument("feature"); x.add_argument("note")

    so = sub.add_parser("sources").add_subparsers(dest="action", required=True)
    x = so.add_parser("mark")
    x.add_argument("--path", action="append", default=[],
                   help="chỉ đánh mốc file này (lặp được); file khác giữ mốc cũ")
    so.add_parser("show")

    a = p.parse_args(argv)
    if a.cmd == "human" and a.action == "tick" and a.n is None:
        die("thiếu số thứ tự: state.py human <feature> tick <n>")
    fn = {"init": cmd_init, "show": cmd_show, "feature": cmd_feature, "task": cmd_task, "verify": cmd_verify,
          "human": cmd_human, "followup": cmd_followup, "quick": cmd_quick, "session": cmd_session, "sources": cmd_sources}[a.cmd]
    fn(a.root, a)


if __name__ == "__main__":
    main()
