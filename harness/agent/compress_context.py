"""Mô-đun [5] — Nén & tổ chức ngữ cảnh gửi cho LLM ở mỗi bước (`harness/agent/compress_context.py`)."""
from __future__ import annotations

import re
from typing import Any, Mapping

from harness.runtime.types import Snapshot, StepContext

_MULTI_NL_RE = re.compile(r"\n{3,}")
_TRAILING_WS_RE = re.compile(r"[ \t]+\n")
_MAX_PROMPT_CHARS = 60_000


def compress_context(
    snapshot: Snapshot,
    route: Mapping[str, Any],
    ctx: StepContext,
    default_prompt: str,
) -> str:
    """Tinh gọn `default_prompt` trước khi `harness/runtime/runner.py` gắn vào `ctx["compressed_prompt"]`."""
    _ = (snapshot, route, ctx)
    text = str(default_prompt or "")
    if not text.strip():
        return default_prompt

    # 1. Loại khoảng trắng dư thừa cuối dòng và gộp dòng trống liên tiếp
    cleaned = _TRAILING_WS_RE.sub("\n", text)
    cleaned = _MULTI_NL_RE.sub("\n\n", cleaned)

    # 2. Nếu có khối <ax_tree> quá dài (> 2000 ký tự), rút gọn bớt các dòng wrapper trống
    #    (mọi phần tử tương tác đã có đầy đủ trong danh sách refs, không mất dữ kiện hay cảnh báo).
    def _compact_ax(m: re.Match[str]) -> str:
        inner = m.group(1)
        if len(inner) <= 2000:
            return m.group(0)
        lines = [
            ln for ln in inner.splitlines()
            if ln.strip() and ln.strip() not in ("- generic:", "- group:", "- paragraph:")
        ]
        compacted = "\n".join(lines)
        if len(compacted) > 2000:
            compacted = compacted[:1980] + "\n... [ax_tree compacted]"
        return f"<ax_tree>\n{compacted}\n</ax_tree>"

    cleaned = re.sub(r"<ax_tree>(.*?)</ax_tree>", _compact_ax, cleaned, flags=re.DOTALL)
    cleaned = cleaned.strip()

    if not cleaned:
        return default_prompt[:_MAX_PROMPT_CHARS]
    if len(cleaned) > _MAX_PROMPT_CHARS:
        return cleaned[:_MAX_PROMPT_CHARS]
    return cleaned
