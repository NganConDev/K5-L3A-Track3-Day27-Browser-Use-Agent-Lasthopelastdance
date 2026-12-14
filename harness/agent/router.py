"""Mô-đun [4] — Định tuyến 5 model Gemini, cắt khối `SKILL.md` & bật thị giác kệ ảnh (`harness/agent/router.py`)."""
from __future__ import annotations

import re
from typing import Literal

from harness.runtime.models_catalog import cheapest_chat_model
from harness.runtime.types import ModelRoute, Snapshot, StepContext


def _needs_graphics(snapshot: Snapshot, ctx: StepContext) -> bool:
    """Button skins are weak evidence. Revisit them on visual clues or a stall."""
    boxes = snapshot.get("visual_regions") or []
    if not boxes:
        return False
    labels = [r["bbox"] for r in snapshot.get("refs", [])
              if r.get("role") == "button" and r.get("name") and r.get("bbox")]
    decorated = sum(
        any(all(abs(box[k] - label[k]) <= 3 for k in ("x", "y", "width", "height"))
            for box in boxes) for label in labels
    )
    if decorated < 2 or ctx.get("consecutive_failures") or (ctx.get("memory") or {}).get("_stalls"):
        return True
    text = str(snapshot.get("text") or "").lower()
    return any(cue in text for cue in (
        "trong ảnh", "trên ảnh", "trên hình", "biểu tượng", "sơ đồ", "họa tiết",
        "màu sắc", "hình vẽ", "image", "symbol", "pattern", "diagram", "color",
    ))


def select_model(snapshot: Snapshot, ctx: StepContext) -> ModelRoute:
    return route_for_profile(snapshot, ctx, profile="competition")


def route_for_profile(
    snapshot: Snapshot, ctx: StepContext, *, profile: Literal["competition", "exploration"]
) -> ModelRoute:
    """Only the local exploration adapter opts into teacher routing."""
    refs = snapshot.get("refs") or []
    img_refs = [r for r in refs if r.get("role") == "img"]
    has_alert = bool(snapshot.get("alerts"))
    has_otp_input = any(r.get("autocomplete") == "one-time-code" for r in refs)
    failures = int(ctx.get("consecutive_failures") or 0)
    upgrade_requested = bool(ctx.get("weak_requested_upgrade"))

    text_low = str(snapshot.get("text") or "").lower()
    # 1. Xác định context_id thuần theo cấu trúc WAI-ARIA (không dùng screen_index)
    #    Chú ý: KHÔNG để tên cửa dẫn sang phòng kế (vd. "Cửa ... sang Buồng Khí Áp (đang khoá)") đánh lừa!
    ref_blob_no_doors = " ".join(
        f"{r.get('name', '')} {r.get('region', '')}"
        for r in refs
        if "cửa " not in str(r.get("name") or "").lower()
    ).lower()
    combined = f"{text_low} {ref_blob_no_doors}"

    # The dedicated tool consumes numbered shelf slots. An arbitrary grid
    # (even with many images) must instead reach the masked screenshot hook.
    slots = [r for r in img_refs if re.search(r"vị trí [0-9]$", r.get("name", "").lower())]
    sensitive = has_otp_input or any(r.get("input_type") == "password" for r in refs)
    use_visual = not sensitive and len(slots) >= 2 and any(
        word in combined for word in ("ấn bản", "kệ sách", "giá trưng bày", "vật phẩm")
    )
    send_image = not sensitive and not use_visual and bool(img_refs or _needs_graphics(snapshot, ctx))

    context_id: str | None = None
    if has_otp_input or any(
        k in combined for k in ("máy thu ngân", "quầy thu ngân", "đặt cọc", "khay ví", "sổ giao dịch", "thanh toán cọc")
    ):
        context_id = "thu_ngan"
    elif any(
        k in combined for k in ("trạm điều khiển tủ", "buồng khí áp", "bao gói", "tủ kính khí áp", "quy chế bảo quản", "hồ sơ ấn bản", "hồ sơ vật phẩm")
    ):
        context_id = "khi_ap"
    elif use_visual or any(
        k in combined for k in ("mục lục", "hộp khoá đồng", "hộp khóa đồng", "ngăn thẻ", "tờ dặn", "kệ sách", "giá trưng bày")
    ):
        context_id = "muc_luc"
    elif any(
        k in combined for k in ("tiền sảnh", "trạm kiểm thẻ", "mã thành viên", "đặt chỗ", "booking")
    ):
        context_id = "tien_sanh"

    if send_image and context_id is None:
        context_id = "visual"

    # Phát hiện lặp hành động cùng nút từ progress_log.tried_actions_log
    # Loại trừ nút xoay bánh số khoá đồng (bánh số / tăng / giảm) vì cần bấm lặp hợp lệ
    mem = ctx.get("memory") or {}
    prog = mem.get("progress_log") if isinstance(mem, dict) else {}
    tlog = prog.get("tried_actions_log") if isinstance(prog, dict) else []
    repeated_clicks = 0
    if isinstance(tlog, list) and len(tlog) >= 2:
        last_fp = str(tlog[-1].get("fingerprint") or "") if isinstance(tlog[-1], dict) else ""
        last_fp_low = last_fp.lower()
        is_wheel_btn = "bánh số" in last_fp_low or ": tăng" in last_fp_low or ": giảm" in last_fp_low
        if last_fp and not is_wheel_btn:
            for item in reversed(tlog[-4:]):
                if isinstance(item, dict) and str(item.get("fingerprint") or "") == last_fp:
                    repeated_clicks += 1
                else:
                    break

    # 3. Định tuyến model theo độ phức tạp & chi phí
    #    Lưu ý: trên Gemini, output_tokens bao gồm reasoning_tokens nên đặt trần đủ rộng (>= 2048).
    model = cheapest_chat_model()
    effort = "low"
    max_tokens: int | None = 2048
    reason = "chi phí tối ưu: dùng model nhẹ với reasoning low và trần 2048 token tránh cắt JSON"

    if any("bánh số" in str(r.get("name") or "").lower() for r in refs):
        # Xoay bánh số khoá đồng là thao tác lặp cơ học, giữ model rẻ nhất (reasoning low để đọc đúng tổ hợp)
        model = cheapest_chat_model()
        effort = "low"
        max_tokens = 2048
        reason = "chi phí tối ưu: xoay bánh số khoá đồng giữ ở model rẻ nhất"
    elif failures >= 2 or repeated_clicks >= 3:
        model = "gemini-3.5-flash-lite"
        effort = "medium"
        max_tokens = None
        reason = "nâng bậc mạnh hơn do lỗi lặp hoặc bấm lặp cùng 1 nút >= 3 lần"
    elif upgrade_requested or failures >= 1 or has_alert or repeated_clicks >= 2:
        model = "gemini-3.1-flash-lite"
        effort = "low"
        max_tokens = 2048
        reason = "nâng bậc trung bình do có cảnh báo/lỗi/bấm lặp/yêu cầu nâng cấp"
    elif context_id in ("khi_ap", "thu_ngan") and any(
        r.get("role") == "combobox" for r in refs
    ) and not has_otp_input:
        model = "gemini-3.1-flash-lite"
        effort = "low"
        max_tokens = 2048
        reason = f"nâng bậc trung bình cho bước chọn quy chế/phương án tại {context_id}"

    if profile == "exploration" and send_image:
        model, effort, max_tokens = "gemini-3.5-flash-lite", "medium", None
        reason = "exploration: kiểm tra chứng cứ thị giác chưa có mô tả"
    elif send_image:
        reason = "đối chiếu ảnh chụp với các điều khiển đang hiển thị"

    return {
        "model": model,
        "reasoning_effort": effort,
        "max_output_tokens": max_tokens,
        "temperature": 0.0,
        "send_image": send_image,
        "use_visual_decision": use_visual,
        "context_id": context_id,
        "subgoal": context_id or "explore",
        "reason": reason,
    }
