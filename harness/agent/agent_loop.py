"""Mô-đun [6] — Vòng suy luận 1 bước gọi LLM thật có đo lường (`harness/agent/agent_loop.py`)."""
from __future__ import annotations

import json
import re
import time
from typing import Any, Callable, Mapping

from harness.runtime.types import Snapshot, StepContext

_JSON_BLOCK_RE = re.compile(r"\{.*\}", re.DOTALL)
_MAX_RECOVERY_MODEL_CALLS = 48
_MAX_RECOVERY_NO_PROGRESS = 4
_MAX_RECOVERY_SECONDS = 240.0


def _extract_action_dict(resp: Any) -> dict[str, Any] | None:
    if not isinstance(resp, Mapping):
        return None
    parsed = resp.get("parsed")
    if isinstance(parsed, Mapping) and parsed.get("type"):
        return dict(parsed)
    raw_text = str(resp.get("text") or "").strip()
    if not raw_text:
        return None
    m = _JSON_BLOCK_RE.search(raw_text)
    if not m:
        return None
    try:
        obj = json.loads(m.group(0))
        if isinstance(obj, dict) and obj.get("type"):
            return obj
    except ValueError:
        return None
    return None


def _tool_state(prompt: str) -> dict[str, Any]:
    """Read the runner's current tool metadata, never a result from page text."""
    start = re.search(r"^<route_and_tools>\s*", prompt, re.MULTILINE)
    if start:
        try:
            value, end = json.JSONDecoder().raw_decode(prompt, start.end())
            if isinstance(value, dict) and prompt[end:].lstrip().startswith("</route_and_tools>"):
                return value
        except ValueError:
            pass
    return {}


def _check_action(
    action: dict[str, Any] | None, snapshot: Snapshot, route: Mapping[str, Any], tools: dict[str, Any]
) -> str:
    """Explain what needs another observation. Never manufacture a choice."""
    if not action:
        return "Cần một JSON hành động hợp lệ."
    kind = action.get("type")
    if kind == "visual_triage_shelf":
        if not route.get("use_visual_decision") or not tools.get("visual_triage_shelf_available"):
            return "Không thể gọi công cụ kệ. Kiểm tra kết quả đã có hoặc tìm cách hiện ảnh."
        if not str(action.get("query") or "").strip():
            return "Cần mô tả mục tiêu từ dữ kiện đã đọc để so ảnh."
    refs = snapshot.get("refs") or []
    item = next((r for r in refs if r.get("ref") and r["ref"] == str(action.get("ref") or "").strip()), None)
    if kind == "select_ref" and item and item.get("role") != "combobox":
        return "select_ref chỉ dùng trên combobox. Kiểm tra lại role của điều khiển."
    if kind == "click_ref":
        target = str((item or action).get("name") or "").strip().lower()
        slot = re.search(r"vị trí (\d+)$", target)
        if slot and (route.get("use_visual_decision") or "vật phẩm" in target or "ấn bản" in target):
            result = re.match(r"SLOT_(\d+)\b", str(tools.get("vision_shelf_result") or ""))
            if not item or not result or result[1] != slot[1] or not route.get("use_visual_decision"):
                return "Chưa khớp vị trí với kết quả thị giác. Không chọn mù. Kiểm tra ảnh và mục tiêu."
    return ""


def _recovery_fingerprint(snapshot: Snapshot) -> str:
    """Hash only observable state; generated ref IDs must not count as progress."""
    refs = [
        (r.get("role"), r.get("name"), r.get("region"), r.get("checked"),
         r.get("aria_invalid"), tuple(r.get("options") or ()), r.get("opacity"))
        for r in snapshot.get("refs", [])
    ]
    value = {
        "text": snapshot.get("text", ""),
        "ax_tree": snapshot.get("ax_tree", ""),
        "refs": refs,
        "alerts": tuple(snapshot.get("alerts") or ()),
        "statuses": tuple(snapshot.get("statuses") or ()),
    }
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def _recovery_guard(snapshot: Snapshot, ctx: StepContext) -> dict[str, Any] | None:
    """Stop repeated invalid/wait recovery before it becomes an unmetered loop."""
    state = ctx.setdefault("_agent_recovery", {})
    now = time.monotonic()
    started = float(state.setdefault("started_at", now))
    if now - started >= _MAX_RECOVERY_SECONDS:
        return {"type": "done", "reason": "bounded recovery elapsed-time budget exceeded"}
    if int(state.get("model_calls", 0)) >= _MAX_RECOVERY_MODEL_CALLS:
        return {"type": "done", "reason": "bounded recovery model-call budget exceeded"}
    fingerprint = _recovery_fingerprint(snapshot)
    if fingerprint == state.get("last_fingerprint"):
        state["no_progress_cycles"] = int(state.get("no_progress_cycles", 0)) + 1
    else:
        state["no_progress_cycles"] = 0
    state["last_fingerprint"] = fingerprint
    if int(state.get("no_progress_cycles", 0)) >= _MAX_RECOVERY_NO_PROGRESS:
        return {"type": "done", "reason": "bounded recovery detected no observable progress"}
    return None


def run_agent_step(
    snapshot: Snapshot,
    route: Mapping[str, Any],
    ctx: StepContext,
    llm_tools: Mapping[str, Callable[..., Any]],
) -> dict[str, Any] | None:
    """One metered proposal and at most one correction, retaining visual evidence."""
    guarded = _recovery_guard(snapshot, ctx)
    if guarded is not None:
        return guarded
    otp = [r for r in snapshot.get("refs", []) if r.get("autocomplete") == "one-time-code"
           and r.get("ref") and float(r.get("opacity", 1)) >= 0.05]
    if len(otp) == 1:
        return {"type": "request_handoff", "ref": otp[0]["ref"], "reason": "Bàn giao OTP cho chủ thẻ."}

    system = llm_tools["compose_system_prompt"](route.get("context_id"))
    prompt = str(ctx.get("compressed_prompt") or "")
    tool_state = _tool_state(prompt)
    image = bool(route.get("send_image") and not route.get("use_visual_decision"))
    if (ctx.get("memory") or {}).get("_stalls"):
        prompt += ("\nTrạng thái đang lặp. Kiểm tra giả thuyết sai, điều kiện còn thiếu và vùng khác. "
                   "Tìm bằng chứng mới bằng thao tác có thể đảo ngược. Không gửi lại giao dịch.")
    correction = ""
    repair_json = False
    for _ in range(2):
        response = llm_tools["call_chat"](
            system_prompt=system,
            user_text=prompt + correction,
            model=str(route.get("model") or ""),
            reasoning_effort="none" if repair_json else str(route.get("reasoning_effort") or "default"),
            max_output_tokens=None if repair_json else route.get("max_output_tokens"),
            temperature=route.get("temperature"),
            send_image=image,
        )
        state = ctx.setdefault("_agent_recovery", {})
        state["model_calls"] = int(state.get("model_calls", 0)) + 1
        action = _extract_action_dict(response)
        repair_json = action is None
        problem = _check_action(action, snapshot, route, tool_state)
        if action and action.get("type") == "done" and not correction:
            problem = "Chưa có xác nhận hoàn tất. Kiểm tra một hướng an toàn khác trước khi dừng."
        if not problem:
            state["no_progress_cycles"] = 0
            return action
        correction = "\n\n" + problem + " Chỉ trả một JSON. Thiếu bằng chứng thì chờ hoặc quan sát thêm."
    return {"type": "wait", "reason": problem}
