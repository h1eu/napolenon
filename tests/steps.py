"""Đặt thẳng bước của feature trong state.json, cho test kiểm thứ khác chứ không kiểm thứ tự bước.

Thứ tự bước và các cổng của nó do StepGateTest trong test_state.py kiểm bằng lệnh thật.
"""
import json
from pathlib import Path

STATE_REL = "docs/napoleon/state.json"


def force_step(root, name, step):
    p = Path(root) / STATE_REL
    state = json.loads(p.read_text(encoding="utf-8"))
    f = state["features"][name]
    if step == "verify" and f.get("step") != "verify":
        f["verify_from"] = len(f.get("verify", []))     # như state.py: mỗi lần vào verify là một lượt mới
    f["step"] = step
    p.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
