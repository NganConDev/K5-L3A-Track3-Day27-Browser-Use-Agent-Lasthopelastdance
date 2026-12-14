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
    context_id: str | None = None
    if has_otp_input or any(
        k in combined for k in ("thu ngân", "đặt cọc", "khay ví", "sổ giao dịch", "thanh toán cọc")
    ):
        context_id = "thu_ngan"
    elif any(
        k in combined for k in ("khí áp", "bao gói", "tủ kính", "quy chế bảo quản", "hồ sơ vật phẩm")
    ):
        context_id = "khi_ap"
    elif len(img_refs) >= 3 or any(
        k in combined for k in ("mục lục", "ấn bản", "hộp khóa", "ngăn thẻ", "kệ sách", "trưng bày")
    ):
        context_id = "muc_luc"
    elif any(
        k in combined for k in ("tiền sảnh", "kiểm thẻ", "mã thành viên", "đặt chỗ", "booking")
    ):
        context_id = "tien_sanh"

    # 2. Phát hiện kệ nhiều ảnh thiếu mô tả chi tiết -> bật gemini-decision-1
    use_visual = len(img_refs) >= 4 or (
        len(img_refs) >= 2 and any("vị trí" in str(r.get("name") or "").lower() for r in img_refs)
    )
    send_image = bool(use_visual)

    # 3. Định tuyến model theo độ phức tạp & chi phí
    model = cheapest_chat_model()
    effort = "low"
    reason = "chi phí tối ưu: dùng model nhẹ cho bước quan sát/điều hướng chuẩn"

    if failures >= 2:
        model = "gemini-3.5-flash-lite"
        effort = "medium"
        reason = "nâng bậc mạnh hơn do lỗi lặp >= 2 bước"
    elif upgrade_requested or failures >= 1 or has_alert:
        model = "gemini-3.1-flash-lite"
        effort = "medium"
        reason = "nâng bậc trung bình do có cảnh báo/lỗi/yêu cầu nâng cấp"
    elif context_id in ("khi_ap", "thu_ngan") and any(
        r.get("role") in ("combobox", "textbox", "checkbox") for r in refs
    ):
        model = "gemini-3.1-flash-lite"
        effort = "medium"
        reason = f"nâng bậc trung bình cho bước suy luận/biểu mẫu tại {context_id}"

    return {
        "model": model,
        "reasoning_effort": effort,
        "max_output_tokens": 600,
        "temperature": 0.0,
        "send_image": send_image,
        "use_visual_decision": use_visual,
        "context_id": context_id,
        "subgoal": context_id or "explore",
        "reason": reason,
    }
