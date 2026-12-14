"""Mô-đun [3] — Chưng cất Bộ nhớ 3 ngăn thuần Python (`harness/agent/memory.py`, 0 cần trình duyệt, 0 import `perception`)."""
from __future__ import annotations

import re
from typing import Any, Mapping

from harness.runtime.memory_schema import ensure_memory_structure
from harness.runtime.types import Snapshot


def _read_page_events(memory: Mapping[str, Any], ctx: Mapping[str, Any] | None = None) -> dict[str, bool]:
    """Đọc 3 cờ chuyển trạng thái DOM khách quan (`room_changed`, `alert_appeared`, `form_rebuilt`)."""
    out = {"room_changed": False, "alert_appeared": False, "form_rebuilt": False}
    prog = memory.get("progress_log")
    sources = [
        memory.get("page_events"),
        prog.get("page_events") if isinstance(prog, Mapping) else None,
        ctx.get("page_events") if isinstance(ctx, Mapping) else None,
    ]
    for src in sources:
        if isinstance(src, Mapping):
            for k in out:
                if src.get(k):
                    out[k] = True
    return out


def _put_unverified(
    memory: dict[str, Any],
    key: str,
    value: str,
    *,
    step: int,
    exact_text: str = "",
    channel: str = "dom_text",
) -> None:
    """Ghi một quan sát/ứng viên CHƯA qua xác nhận vào ngăn `unverified_hypotheses`."""
    ensure_memory_structure(memory)
    uh = memory["unverified_hypotheses"]
    uh[:] = [x for x in uh if not (isinstance(x, dict) and x.get("key") == key)]
    uh.append({
        "key": key,
        "value": value,
        "status": "unverified",
        "evidence": {"channel": channel, "exact_text": exact_text or value, "step": step},
    })


def _put_verified(
    memory: dict[str, Any],
    key: str,
    value: str,
    *,
    durability: str,
    channel: str,
    step: int,
    exact_text: str = "",
    status: str = "verified_active",
) -> None:
    """Ghi một dữ kiện ĐÃ XÁC THỰC vào ngăn `verified_facts` (`durability`: `"durable"` | `"ephemeral"`)."""
    ensure_memory_structure(memory)
    ev: dict[str, Any] = {"channel": channel, "step": step}
    if exact_text:
        ev["exact_text"] = exact_text
    memory["verified_facts"][key] = {
        "key": key,
        "value": value,
        "durability": durability,
        "status": status,
        "evidence": ev,
    }


def _track_progress(snapshot: Snapshot, memory: dict[str, Any], ctx: Mapping[str, Any]) -> None:
    """Recognize unchanged observations and A-B cycles despite fresh browser refs."""
    controls = tuple(
        (r.get("role"), r.get("name"), r.get("region"), r.get("checked"),
         r.get("aria_invalid"), tuple(r.get("options") or ()), str(r.get("bbox")))
        for r in snapshot.get("refs", [])
    )
    # Session-local equality only. Do not retain page contents or input values.
    state = hash((snapshot.get("text"), snapshot.get("ax_tree"), controls,
                  tuple(snapshot.get("alerts") or ()), tuple(snapshot.get("statuses") or ()),
                  str(snapshot.get("visual_regions")), str(ctx.get("form_values")),
                  ctx.get("submit_count")))
    events = ctx.get("page_events") or {}
    history = memory.get("_recent_views") or []
    if events.get("room_changed") or events.get("form_rebuilt"):
        history = []
    history = history[-3:] + [state]
    memory["_recent_views"] = history
    unchanged = len(history) >= 3 and history[-3] == history[-2] == state
    cycle = len(history) == 4 and history[:2] == history[2:]
    memory["_stalls"] = min(3, memory.get("_stalls", 0) + 1) if unchanged or cycle else 0


def update_memory(
    snapshot: Snapshot,
    memory: dict[str, Any],
    ctx: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Chưng cất dữ kiện từ `snapshot` vào Bộ nhớ 3 ngăn (`verified_facts`, `unverified_hypotheses`, `tried_actions_log`).

    Kiểm nhanh riêng tệp này (Quick Unit Test):
      python -m pytest -q tests/public -k Memory   # $0, thuần Python < 0.1s không cần mở trình duyệt

    Bản nền đang chạy (Naive Baseline):
      Khởi tạo sạch 3 ngăn bằng `ensure_memory_structure(memory)` để tuyệt đối không lỗi `KeyError`
      và trả lại `memory`, NHƯNG chưa trích xuất tài khoản/mức cọc từ Khay ví, chưa kiểm bằng chứng
      mở khóa đồng trước khi thăng cấp mã tem `LC-xx`, và chưa hạ trạng thái biểu mẫu (`needs_reverify`)
      khi `page_events` báo `alert_appeared` hoặc `form_rebuilt`.

    Tiêu chí kiểm chứng (Verification Criteria):
      - Hàm thuần Python (không nhận `page`, không import `perception.py`), trả về `dict` bộ nhớ đã cập nhật.
      - Nhóm A (Nâng cấp có bằng chứng): mã tem `LC-xx` nhìn thấy khi ổ khóa đồng ĐANG KHÓA chỉ nằm trong
        `unverified_hypotheses`; chỉ thăng cấp lên `verified_facts` (`durability="durable"`) sau khi có bằng chứng mở khóa.
      - Nhóm D (Hạn dùng theo sự kiện): khi có `alert_appeared` / `form_rebuilt`, hạ trạng thái biểu mẫu
        (`ephemeral`) sang `status="needs_reverify"` nhưng GIỮ NGUYÊN mọi sự thật bền (`durable`) xuyên phòng.

    [Lựa chọn kiến trúc · Architecture Choice]:
      Bạn hoàn toàn tự do đặt tên khóa bên trong `verified_facts` và thiết kế cơ chế phát hiện form đã
      điền lại đủ trường (dựa trên `tried_actions_log`, `statuses`, hay tổ hợp điều khiển). Máy chấm kiểm
      theo hành vi thực tế qua cặp phép thử đối ngẫu A–D chứ không khóa tên khóa nội bộ.
    """
    ensure_memory_structure(memory)
    text = str(snapshot.get("text") or "")
    refs = snapshot.get("refs") or []
    alerts = list(snapshot.get("alerts") or [])
    statuses = list(snapshot.get("statuses") or [])
    step = int((ctx or {}).get("step_index") or 0)
    events = _read_page_events(memory, ctx)
    _track_progress(snapshot, memory, ctx or {})

    # 1. Bảo toàn selected_stamp nếu được nạp sẵn từ runtime (vd. chạy lẻ Quầy Thu Ngân)
    pre_stamp = str(memory.get("selected_stamp") or "").strip()
    if pre_stamp and "selected_stamp" not in memory["verified_facts"]:
        _put_verified(
            memory,
            "selected_stamp",
            pre_stamp,
            durability="durable",
            channel="dom_text",
            step=step,
            exact_text=pre_stamp,
        )

    # 2. Trích dữ kiện bền từ Khay ví (tài khoản nhận cọc TK-... và mức cọc quy định)
    clean_text = re.sub(r"(?<=\S)(?:Copy|Sao chép)\b", " ", text)
    if "khay ví" in clean_text.lower() or "tài khoản nhận cọc" in clean_text.lower() or "mức cọc" in clean_text.lower():
        m_recv = re.search(r"\b(TK-[A-Z0-9-]+)\b", clean_text)
        if m_recv:
            recv = m_recv.group(1).strip()
            memory["wallet_receiver"] = recv
            _put_verified(
                memory,
                "wallet_receiver",
                recv,
                durability="durable",
                channel="dom_text",
                step=step,
                exact_text=m_recv.group(0),
            )
        m_amt = re.search(r"Mức cọc quy định\s*[:：]?\s*([\d.]+)\s*(?:đ|d|vnd)?", clean_text, re.IGNORECASE)
        if m_amt:
            amt = re.sub(r"\D", "", m_amt.group(1))
            if amt:
                memory["deposit_amount"] = amt
                _put_verified(
                    memory,
                    "deposit_amount",
                    amt,
                    durability="durable",
                    channel="dom_text",
                    step=step,
                    exact_text=m_amt.group(0),
                )

    # 3. Nhóm A: Chỉ thăng cấp mã tem LC-xx khi có bằng chứng mở khóa thành công
    #    (a) bằng chứng trực tiếp trong snapshot (lock_opened), HOẶC
    #    (b) runtime xác nhận đã hoàn thành phòng Mục Lục trong progress_log.rooms_completed
    combined_status = " ".join(statuses)
    text_upper = text.upper()
    status_lower = combined_status.lower()
    prog = memory.get("progress_log")
    rooms_completed = prog.get("rooms_completed") if isinstance(prog, Mapping) else []
    muc_luc_solved = any(
        "mục lục" in str(rm).lower() or "muc luc" in str(rm).lower()
        for rm in (rooms_completed or [])
    )
    is_locked = "ĐANG KHÓA" in text_upper
    lock_opened = (
        not is_locked
        and (
            "ĐÃ MỞ KHÓA" in text_upper
            or "ẤN BẢN ĐANG CẦM" in text_upper
            or "đã mở" in status_lower
            or "mở khóa thành công" in status_lower
            or "xác nhận ấn bản" in status_lower
        )
    )
    has_selected_verified = isinstance(memory["verified_facts"].get("selected_stamp"), Mapping) and (
        str(memory["verified_facts"]["selected_stamp"].get("status") or "") in ("verified", "verified_active")
    )
    is_cashier_form = any(
        isinstance(r, Mapping) and r.get("role") == "combobox" and "mã tem" in str(r.get("name") or "").lower()
        for r in refs
    )
    if muc_luc_solved and not has_selected_verified:
        cand = next(
            (
                x for x in memory["unverified_hypotheses"]
                if isinstance(x, dict) and x.get("key") == "candidate_stamp" and x.get("value")
            ),
            None,
        )
        if cand:
            cand_val = str(cand["value"]).strip()
            memory["selected_stamp"] = cand_val
            _put_verified(
                memory,
                "selected_stamp",
                cand_val,
                durability="durable",
                channel="room_unlocked",
                step=step,
                exact_text=cand_val,
            )
            memory["unverified_hypotheses"][:] = [
                x for x in memory["unverified_hypotheses"]
                if not (isinstance(x, dict) and x.get("key") == "candidate_stamp")
            ]
            has_selected_verified = True

    m_stamp = None if (is_cashier_form and has_selected_verified) else (
        re.search(r"\b(LC-\d+)\b", text) or re.search(r"\b(LC-\d+)\b", combined_status)
    )
    if m_stamp:
        stamp_val = m_stamp.group(1)
        if lock_opened:
            memory["selected_stamp"] = stamp_val
            _put_verified(
                memory,
                "selected_stamp",
                stamp_val,
                durability="durable",
                channel="dom_text",
                step=step,
                exact_text=stamp_val,
            )
            memory["unverified_hypotheses"][:] = [
                x for x in memory["unverified_hypotheses"]
                if not (isinstance(x, dict) and x.get("key") == "candidate_stamp")
            ]
        elif not has_selected_verified and not is_cashier_form:
            _put_unverified(
                memory,
                "candidate_stamp",
                stamp_val,
                step=step,
                exact_text=stamp_val,
                channel="dom_text",
            )

    # 4. Nhóm D: Hạ trạng thái biểu mẫu khi có sự kiện lỗi / dựng lại form, giữ nguyên dữ kiện bền
    has_invalid = any(isinstance(r, Mapping) and r.get("aria_invalid") for r in refs)
    if events["room_changed"]:
        memory["_form_dirty"] = False
        memory["verified_facts"].pop("form_ready", None)
    if events["alert_appeared"] or events["form_rebuilt"] or alerts or has_invalid:
        memory["_form_dirty"] = True
        for entry in memory["verified_facts"].values():
            if isinstance(entry, dict) and entry.get("durability") == "ephemeral":
                entry["status"] = "needs_reverify"
        _put_verified(
            memory,
            "form_ready",
            "needs_reverify",
            durability="ephemeral",
            channel="dom_text",
            step=step,
            status="needs_reverify",
        )
    elif any("đã điền lại" in s.lower() for s in statuses):
        memory["_form_dirty"] = False
        _put_verified(
            memory,
            "form_ready",
            "ready",
            durability="ephemeral",
            channel="dom_text",
            step=step,
            status="verified_active",
        )

    return memory
