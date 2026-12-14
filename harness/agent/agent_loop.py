"""Mô-đun [6] — Vòng suy luận 1 bước gọi LLM thật có đo lường (`harness/agent/agent_loop.py`)."""
from __future__ import annotations

import json
import re
from typing import Any, Callable, Mapping

from harness.runtime.types import Snapshot, StepContext

_JSON_BLOCK_RE = re.compile(r"\{.*\}", re.DOTALL)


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


def run_agent_step(
    snapshot: Snapshot,
    route: Mapping[str, Any],
    ctx: StepContext,
    llm_tools: Mapping[str, Callable[..., Any]],
) -> dict[str, Any] | None:
    """Thực thi vòng suy luận 1 bước bằng công cụ đo lường `llm_tools` (tối đa 3 calls/bước)."""
    _ = snapshot
    sys_p = llm_tools["compose_system_prompt"](route.get("context_id"))
    user_text = str(ctx.get("compressed_prompt") or "")
    send_img = bool(route.get("send_image", False) and not route.get("use_visual_decision", False))
    resp = llm_tools["call_chat"](
        system_prompt=sys_p,
        user_text=user_text,
        model=str(route.get("model") or ""),
        reasoning_effort=str(route.get("reasoning_effort") or "default"),
        max_output_tokens=route.get("max_output_tokens"),
        temperature=route.get("temperature"),
        send_image=send_img,
    )
    action = _extract_action_dict(resp)
    if action is not None:
        return action

    # Nếu JSON lỗi cú pháp hoặc thiếu khóa "type", thử sửa nhanh 1 lần (vẫn dưới trần 3 calls/bước)
    raw_err = str(resp.get("text") or "")[:400] if isinstance(resp, Mapping) else ""
    repair_prompt = (
        f"{user_text}\n\n[SỬA ĐỊNH DẠNG]: Phản hồi trước không phải JSON hành động hợp lệ ({raw_err!r}). "
        "Hãy trả về DUY NHẤT 1 đối tượng JSON có khóa \"type\"."
    )
    resp_retry = llm_tools["call_chat"](
        system_prompt=sys_p,
        user_text=repair_prompt,
        model=str(route.get("model") or ""),
        reasoning_effort="low",
        max_output_tokens=route.get("max_output_tokens"),
        temperature=0.0,
        send_image=False,
    )
    return _extract_action_dict(resp_retry)
