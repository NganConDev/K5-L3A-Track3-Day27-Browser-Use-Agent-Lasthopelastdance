"""Mô-đun [5] — Nén & tổ chức ngữ cảnh gửi cho LLM ở mỗi bước (`harness/agent/compress_context.py`)."""
from __future__ import annotations

import json
import re
from typing import Any, Mapping

from harness.runtime.types import Snapshot, StepContext

_MULTI_NL_RE = re.compile(r"\n{3,}")
_TRAILING_WS_RE = re.compile(r"[ \t]+\n")
_MAX_PROMPT_CHARS = 60_000


_JSON_SECTION = re.compile(
    r"^(?:<(?:progress_log|verified_facts|delegation|route_and_tools)>|interactive_refs:)\n(?=[{\[])",
    re.MULTILINE,
)


def _compact_json(text: str) -> str:
    """Remove JSON formatting only. Keep all fields, evidence and history entries."""
    parts = []
    end = 0
    decoder = json.JSONDecoder()
    for match in _JSON_SECTION.finditer(text):
        start = match.end()
        if start < end:
            continue
        try:
            value, stop = decoder.raw_decode(text, start)
            compact = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        except (ValueError, RecursionError):
            continue
        parts.extend((text[end:start], compact))
        end = stop
    return "".join(parts) + text[end:]


def compress_context(
    snapshot: Snapshot,
    route: Mapping[str, Any],
    ctx: StepContext,
    default_prompt: str,
) -> str:
    """Tinh gọn `default_prompt` trước khi `harness/runtime/runner.py` gắn vào `ctx["compressed_prompt"]`."""
    text = str(default_prompt or "")
    if not text.strip():
        return default_prompt

    # 1. Loại khoảng trắng dư thừa cuối dòng và gộp dòng trống liên tiếp
    cleaned = _TRAILING_WS_RE.sub("\n", _compact_json(text))
    cleaned = _MULTI_NL_RE.sub("\n\n", cleaned)

    # 2. Nếu có khối <ax_tree> quá dài (> 4500 ký tự), rút gọn bớt các dòng thụt lề chỉ chứa "generic:" trống
    def _compact_ax(m: re.Match[str]) -> str:
        inner = m.group(1)
        if len(inner) <= 4500:
            return m.group(0)
        lines = [ln for ln in inner.splitlines() if ln.strip() and ln.strip() != "- generic:"]
        compacted = "\n".join(lines)
        if len(compacted) > 4500:
            compacted = compacted[:4480] + "\n... [ax_tree compacted]"
        return f"<ax_tree>\n{compacted}\n</ax_tree>"

    cleaned = re.sub(r"<ax_tree>(.*?)</ax_tree>", _compact_ax, cleaned, flags=re.DOTALL)
    cleaned = cleaned.strip()

    if route.get("send_image") and not route.get("use_visual_decision"):
        # Pixel positions are not DOM order. Anonymous boxes are evidence only.
        boxes = [(r.get("ref"), r.get("bbox")) for r in snapshot.get("refs", [])
                 if r.get("bbox") and r.get("role") in ("img", "button", "radio", "checkbox")]
        boxes.extend((None, box) for box in snapshot.get("visual_regions", []))
        geometry = [[ref, box["x"], box["y"], box["width"], box["height"]]
                    for ref, box in boxes[:64] if all(k in box for k in ("x", "y", "width", "height"))]
        if geometry:
            hint = "\n<boxes_ref_x_y_w_h>" + json.dumps(geometry, separators=(",", ":")) + "</boxes_ref_x_y_w_h>"
            if len(cleaned) + len(hint) <= _MAX_PROMPT_CHARS:
                cleaned += hint

    if not cleaned:
        return default_prompt[:_MAX_PROMPT_CHARS]
    if len(cleaned) > _MAX_PROMPT_CHARS:
        return cleaned[:_MAX_PROMPT_CHARS]
    return cleaned
