"""Mô-đun [4] — Định tuyến 5 model Gemini, cắt khối `SKILL.md` & bật thị giác kệ ảnh (`harness/agent/router.py`)."""
from __future__ import annotations

from harness.runtime.models_catalog import cheapest_chat_model
from harness.runtime.types import ModelRoute, Snapshot, StepContext


def select_model(snapshot: Snapshot, ctx: StepContext) -> ModelRoute:
    """Chọn model Gemini từ `harness/runtime/config/models_allowed.json`, khối `context_id` và cờ thị giác `use_visual_decision`.

    Kiểm nhanh riêng tệp này (Quick Unit Test):
      python -m pytest -q tests/public -k Router   # $0, kiểm định tuyến model & không đếm screen_index

    Bản nền đang chạy (Naive Baseline):
      Luôn trả về model chat rẻ nhất (`cheapest_chat_model()`) với `reasoning_effort="low"`,
      `use_visual_decision=False`, `send_image=False`, `context_id=None`. Nhờ vậy bản nền chạy `--live`
      rất rẻ (theo đơn giá thấp nhất trong `harness/runtime/config/models_allowed.json`) nhưng sẽ bị "mù chữ" ở Phòng Kệ 6 Ảnh (không bật `gemini-decision-1`) và gửi trọn
      `SKILL.md` ở mọi bước.

    Tiêu chí kiểm chứng (Verification Criteria):
      - Tên `model` PHẢI nằm trong 5 model chat của `harness/runtime/config/models_allowed.json` (tuyệt đối không
        gán `gemini-decision-1` vào khóa `"model"` — công cụ thị giác chỉ bật qua `use_visual_decision=True`).
      - Không rẽ nhánh theo `screen_index` hay `step_index` (thứ tự phòng đảo giữa Đề 1 / Đề 2 / Đề ẩn).
      - Phát hiện kệ ảnh có nhiều `role="img"` thiếu mô tả chi tiết bìa sách để bật `use_visual_decision=True`.

    [Lựa chọn kiến trúc · Architecture Choice]:
      Cân bằng giữa chất lượng suy luận (`A`, `S`) và chi phí chuẩn (`E`, thưởng `+5` khi `T <= 0,5 × T₀`):
      chọn bậc model nào cho bước đọc chữ thường vs bước đối soát thu ngân/quy chế phức tạp, mức
      `reasoning_effort`, và có cắt `context_id` trong `harness/SKILL.md` để giảm ~50% token hay không.
    """
    refs = snapshot.get("refs") or []
    img_refs = [r for r in refs if r.get("role") == "img"]
    has_alert = bool(snapshot.get("alerts"))
    has_otp_input = any(r.get("autocomplete") == "one-time-code" for r in refs)
    failures = int(ctx.get("consecutive_failures") or 0)
    upgrade_requested = bool(ctx.get("weak_requested_upgrade"))

    text_low = str(snapshot.get("text") or "").lower()
    ref_blob = " ".join(
        f"{r.get('name', '')} {r.get('region', '')}" for r in refs
    ).lower()
    combined = f"{text_low} {ref_blob}"

    # 1. Xác định context_id thuần theo cấu trúc WAI-ARIA (không dùng screen_index)
    #    Chú ý: KHÔNG để tên cửa dẫn sang phòng kế (vd. "Cửa ... sang Buồng Khí Áp (đang khoá)") đánh lừa!
    text_clean = text_low
    ref_blob_no_doors = " ".join(
        f"{r.get('name', '')} {r.get('region', '')}"
        for r in refs
        if "cửa " not in str(r.get("name") or "").lower()
    ).lower()
    combined = f"{text_clean} {ref_blob_no_doors}"

    context_id: str | None = None
    if has_otp_input or any(
        k in combined for k in ("máy thu ngân", "quầy thu ngân", "đặt cọc", "khay ví", "sổ giao dịch", "thanh toán cọc")
    ):
        context_id = "thu_ngan"
    elif any(
        k in combined for k in ("trạm điều khiển tủ", "buồng khí áp", "bao gói", "tủ kính khí áp", "quy chế bảo quản", "hồ sơ ấn bản", "hồ sơ vật phẩm")
    ):
        context_id = "khi_ap"
    elif len(img_refs) >= 3 or any(
        k in combined for k in ("mục lục", "hộp khoá đồng", "hộp khóa đồng", "ngăn thẻ", "tờ dặn", "kệ sách", "giá trưng bày")
    ):
        context_id = "muc_luc"
    elif any(
        k in combined for k in ("tiền sảnh", "trạm kiểm thẻ", "mã thành viên", "đặt chỗ", "booking")
    ):
        context_id = "tien_sanh"

    # 2. Phát hiện kệ nhiều ảnh thiếu mô tả chi tiết -> bật gemini-decision-1
    use_visual = len(img_refs) >= 4 or (
        len(img_refs) >= 2 and any("vị trí" in str(r.get("name") or "").lower() for r in img_refs)
    )
    send_image = bool(use_visual)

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
