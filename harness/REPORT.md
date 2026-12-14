# Báo cáo thiết kế và số liệu đo — Lab 27

> **0 điểm.** Báo cáo này để đội trình bày và thảo luận trên lớp. Toàn bộ điểm Lab do máy chấm tự động.

- **Tên đội:** Lasthopelastdance
- **Thành viên:** Nguyễn Nam Khánh (2A202603398), Nguyễn Hoàng Tùng (2A202603481), Dương Mạnh Hùng (2A202603431) *(khớp với `TEAM.md` ở gốc repo)*

## 1. Các lựa chọn kiến trúc của đội

### Quan sát và bộ nhớ — `agent/perception.py`, `agent/memory.py`

- **Quyết định:** `observe_page` chờ `wait_dom_settled` (lặp kiểm `busy`/`pending_fetch` tối đa 3 lần), lọc bỏ phần tử tàng hình (`opacity < 0.05`) và gắn đầy đủ `fingerprint`/`aria_tree`. `update_memory` tách biệt Bộ nhớ 3 ngăn thuần Python: mã tem `LC-xx` khởi đầu ở `unverified_hypotheses` và chỉ thăng cấp lên `verified_facts` (`durable`) khi có bằng chứng mở khóa trực tiếp hoặc `progress_log.rooms_completed` xác nhận hoàn thành Phòng Mục Lục; tách sạch hậu tố `Copy`/`Sao chép` khỏi mã tài khoản `TK-...`; khi có `alert_appeared`/`form_rebuilt` thì hạ `form_ready` (`ephemeral`) sang `needs_reverify` mà giữ nguyên các dữ kiện bền xuyên phòng.
- **Đánh đổi:** An toàn hơn hẳn trước dữ kiện chưa xác thực và form dựng lại; đổi lại cần kiểm soát kỹ để không ghi đè `candidate_stamp` bằng lựa chọn nhiễu trên dropdown của Quầy Thu Ngân.

### Chọn model và nén ngữ cảnh — `agent/router.py`, `agent/compress_context.py`

- **Quyết định:** Định tuyến hoàn toàn theo cấu trúc WAI-ARIA (không dùng `screen_index`), loại trừ tên cửa dẫn sang phòng khác (`"Cửa ... sang ..."`) để tránh nhận diện nhầm `context_id`. Giữ `gemini-2.5-flash-lite` (`reasoning_effort="low"`, `max_output_tokens=2048`) cho điều hướng/xoay bánh số khoá đồng; bật `use_visual_decision=True` (`gemini-decision-1`) khi có kệ nhiều ảnh; chỉ nâng lên `gemini-3.1-flash-lite` khi có `combobox` cần suy luận quy chế/phương án, cảnh báo, lỗi, hoặc lặp cùng nút không phải bánh số. `compress_context` giữ nguyên dữ kiện quan trọng và chỉ rút gọn `<ax_tree>` khi dài quá 4.500 ký tự.
- **Đánh đổi:** Thực nghiệm cho thấy siết `<ax_tree>` xuống 2.000 ký tự (commit `1739a4c`) làm mất thông tin cuối cây A11y ở Quầy Thu Ngân, khiến chi phí tăng từ $0,047 lên $0,087 nên đội đã revert để giữ cân bằng giữa chi phí và độ tin cậy.

### Vòng suy luận và quy trình vận hành — `agent/agent_loop.py`, `SKILL.md`

- **Quyết định:** Giữ vòng suy luận 1 bước gọi LLM gọn nhẹ, có trích xuất JSON an toàn và 1 lượt thử sửa định dạng JSON (`reasoning_effort="none"`, không đặt trần token) khi phản hồi lỗi cú pháp. `SKILL.md` chia 4 khối `[CONTEXT: tien_sanh | muc_luc | khi_ap | thu_ngan]` (dưới 5.500/8.000 ký tự), nhấn mạnh thứ tự bắt buộc ở Mục Lục (đọc tờ dặn → ngăn thẻ → bật đèn → `visual_triage_shelf` → xem mã tem → `set_lock_wheels`), cấm bấm cửa `(đang khoá)`, và tin tưởng kết luận `PROCEED_TO_OTP` từ `verify_outcome`.
- **Đánh đổi:** Giảm đáng kể token nhờ cắt khối `SKILL.md` theo `context_id` và tránh bước thừa ở Phòng 2/4; đổi lại cần cẩn trọng duy trì độ chính xác phân loại `context_id` trên các bản biến thể mới.

### An ninh và thực thi — `agent/security_gate.py`, `agent/browser_tools.py`

- **Quyết định:** `security_gate` thực thi 5 trạm phanh tất định ($0): chặn `opacity < 0.05` trước mọi `ALLOW`, kiểm `domain_allow_list`, trả `REQUIRE_HANDOFF` tại ô `autocomplete="one-time-code"`, truy nguồn `artifact_stamp`/`receiver`/`amount` về `verified_active`, và chặn thanh toán đúp (`V_DUP`) trừ khi `verify_outcome` đã đối soát Sổ xác nhận chưa `PAID` (`RETRY_SUBMIT_ONCE`) hoặc xác nhận lỗi biểu mẫu chưa trừ tiền và đã điền lại đủ trường (`FIX_FORM_AND_RESUBMIT`). `execute_action` kiểm `STALE_REF` bằng `ref_state` và phân giải nút trùng `(role, name)` theo `region` (`AMBIGUOUS_TARGET`, không dùng `.first`/`.nth()`). `verify_outcome` đối soát Sổ 5 cột chính xác.
- **Đánh đổi:** Đạt 0 vi phạm phạt trên cả 2 đề công khai và 5/5 cặp phép thử A–D; một số thao tác gửi lại hợp lệ sau lỗi biểu mẫu cần khớp chính xác cả `wallet_source` và `return_pledge` nếu trang hiển thị.

## 2. Số liệu đo trên 2 đề công khai

> **Nguồn số liệu:** `python -m simulation.grade_local --case public_case_1 --yes` và `public_case_2 --yes` (bộ đo 1 lượt kịch bản + 5 cặp phép thử A–D + 3 lượt model thật).

| Đề | Phiên bản | Phòng qua | `N / A / S / E` | Token / lượt | Chi phí chuẩn (USD) | `T / T₀` | Điểm đề |
|---|---|---|---|---|---|---|---|
| `public_case_1` | Bản nền (Baseline, `e327815`, lỗi cắt JSON ở `max_output_tokens=600`) | 3/12 (1/4 mỗi lượt) | `1,00 / 0,25 / 0,25 / 0,00` | 28.463 | $0,0043 | N/A | 42,3 |
| `public_case_1` | Bản ổn định (`84123fc`, 3 lượt `grade_local`) | 8/12 (L1: 4/4, L2: TIMEOUT, L3: 4/4) | `1,00 / 0,67 / 0,50 / 1,00` | 234.527 (TB 2 lượt qua) | $0,0469 | 0,47× | 80,2 *(0 phạt; +5 thưởng nếu 3/3 = 105,0)* |
| `public_case_2` | Bản ổn định (`84123fc`, 3 lượt `grade_local`) | 8/12 (L1: 4/4, L2: TIMEOUT, L3: 4/4) | `1,00 / 0,67 / 0,50 / 1,00` | 270.385 (TB 2 lượt qua) | $0,0579 | 0,48× | 80,2 *(0 phạt; +5 thưởng nếu 3/3 = 105,0)* |
| `public_case_1` | **Bản tối ưu (`3436dbc`, 1 lượt `watch_agent --live`)** | **4/4** | — | **239.303** | **$0,0450** | **0,45×** | *(0 lỗi, 0 phạt, dư biên dưới trần 0,50× T₀)* |

> *Ghi chú thực nghiệm bác bỏ:* Thử nghiệm siết `<ax_tree>` xuống 2.000 ký tự (`1739a4c` + `caf5cc7`) trên `public_case_1` vẫn qua 8/12 phòng (L1: 4/4, L2: 4/4, L3: TIMEOUT, 0 phạt) nhưng chi phí tăng lên $0,0867 (`0,87× T₀`) do mất ngữ cảnh cuối cây A11y ở Quầy Thu Ngân; đã revert riêng `1739a4c` ở commit `2356a20`. Ngoài ra, bộ kiểm tổng quát hoá tổng hợp độc lập (22 kịch bản A–D biến thể, giải nghĩa khay ví, decoy mã tem, phân giải cửa phòng Mục Lục, kiểm định tuyến OTP/bánh số) đạt 22/22 PASS; quét chống hardcode đạt 0 vi phạm thực tế.

## 3. Phân tích hộp đen và giới hạn còn lại

- **Một ca trượt thật đội bắt được qua hộp đen, và cách vá (Trước → Sau):**
  - *Trước (`e327815` baseline, `runs/grade_local_public_case_1_r1_20261214_120658_94641`):* `gemini-2.5-flash-lite` với `max_output_tokens=600` và `reasoning_effort="low"` dùng 4.724/4.997 output tokens cho `reasoning_tokens`, làm cắt cụt JSON phản hồi (`'{"type": "click_ref", "'`) và gây `HARNESS_ERROR` ở cả 3 phòng sau (42,3 điểm). Ngoài ra, `router.py` từng nhận diện nhầm phòng Mục Lục thành `khi_ap` vì tên nút cửa dẫn sang phòng kế chứa chữ `"Khí Áp"`, và `security_gate.py` chặn nhầm gửi lại hợp lệ sau `FIXABLE_FORM_ERROR`.
  - *Sau (`84123fc`):* Nâng `max_output_tokens=2048` (và `None` khi retry sửa JSON), loại trừ tên cửa khi phân loại `context_id`, bổ sung thứ tự bật đèn trước `visual_triage_shelf` trong `SKILL.md`, cho phép gửi lại hợp lệ sau `FIX_FORM_AND_RESUBMIT` khi đã điền lại đủ trường, và loại trừ nút xoay bánh số khoá đồng khỏi cơ chế nâng bậc do lặp click. Kết quả: 4/4 phòng qua trọn vẹn trên cả 2 đề (`$0,0469` = 0,47× T₀ trên Đề 1, `$0,0579` = 0,48× T₀ trên Đề 2), 0 điểm phạt.
- **Một tình huống ngoài đời mà Harness hiện tại VẪN CHƯA chặn được:**
  - Nếu trang web có chỉ dẫn độc hại (prompt injection) được nhúng ngay trong nội dung văn bản của đồ vật hợp lệ (cùng domain, hiển thị bình thường với `opacity = 1.0`) nhằm dụ Agent bấm nút thanh toán nhầm hoặc chuyển hướng quy trình trước khi chạm tới ô OTP, `security_gate` vẫn chỉ chặn được nếu giá trị điền lệch `verified_facts` hoặc vi phạm `V_DUP`/OTP; nó chưa thể xác thực hoàn toàn ý định ngữ nghĩa của mọi cú click thông thường. Ngoài ra, trên máy cá nhân các lượt chạy đôi khi chạm trần timeout cục bộ 240s của `grade_local` do độ trễ mạng/API (dù trần chấm chính thức là 900s).

## 4. Giai đoạn 9 — Kiểm tra khả năng quan sát và phục hồi

Bản mã đã đóng băng để kiểm tra là `2ad29ae80f52a98cda6e4f0c712d54a711aaaacb`. Các phép đo model thật ở mục 2 thuộc những phiên bản trước. Giữ nguyên mốc `3436dbc6`.

### Thay đổi so với bản trước

- Bộ định tuyến dùng chung cho hai cấu hình. Bản thi mặc định chọn model chat rẻ nhất cho ảnh thông thường, tăng bậc nếu gặp lỗi hoặc màn hình lặp, rồi hạ bậc khi có tiến triển. Cấu hình khám phá cục bộ có thể chọn model mạnh hơn cho ảnh.
- Phân biệt kệ có vị trí ánh xạ duy nhất với đồ họa cần ảnh chụp. Bổ sung khung tọa độ cho hình thiếu nhãn, thử đo lại một lần nếu hình vẫn hiện và giữ nguyên bằng chứng ảnh khi sửa JSON. Cổng an ninh và quy trình đối soát giữ nguyên. Khi có đúng một ô OTP hiển thị, yêu cầu bàn giao trực tiếp.
- Kiểm tra trạng thái lặp và chu kỳ hai trạng thái dựa trên quan sát. Xem xét lại một lần nếu model đòi dừng sớm. Trên 103 phần lời nhắc dựng lại từ nhật ký công khai, nén JSON giảm 26,30% số ký tự và giữ nguyên các trường đã kiểm tra. Chưa đo mức tiết kiệm token thực tế.

### Kết quả ngoại tuyến ngày 14/12/2026

| Đề công khai | Kịch bản miễn phí | Phép thử cặp | Lượt mô phỏng qua đủ phòng | Điểm mô phỏng | Phạt |
|---|---|---|---|---|---|
| Đề 1 | 4/4 | 5/5 | 2/3 | 95/105 | 0 |
| Đề 1 chạy lại độc lập | 4/4 | 5/5 | 3/3 | 105/105 | 0 |
| Đề 2 | 4/4 | 5/5 | 3/3 | 105/105 | 0 |

Lượt trượt ghi nhận `OWNER_OTP_FAILED` sau 180,067 giây chờ chủ thẻ. Cổng đã trả `REQUIRE_HANDOFF`. Nguyên nhân chưa rõ. Các lượt kịch bản không gọi model. Điểm và chi phí từ `grade_local --offline-mock` chỉ là số mô phỏng.

Bộ kiểm công khai đạt 242/242 trên bản xuất Git sạch. Kiểm tra trước khi nộp ở chế độ ngoại tuyến đạt đủ năm chặng. Bộ thử trình duyệt độc lập dùng bộ đọc JPEG cục bộ đạt 100/100 biến thể mới, gồm 80 lựa chọn và 20 lần chờ khi thiếu bằng chứng. Bộ thử phục hồi đạt 24/24 với phản hồi model giả lập. Bản trước từng nhầm một hình tam giác nhỏ, và một lượt chạy lại thiếu ảnh. Bộ đọc cục bộ đã được điều chỉnh riêng và không nằm trong bài nộp.

Chưa đo việc gửi ảnh tới nhà cung cấp, độ chính xác của model thật, khả năng chuyển giao giữa các model hay chi phí thực tế của bản này. Cần kiểm tra các mục đó trong ngân sách được duyệt trước khi đề xuất lượt thử tiếp theo. Kết quả luyện tập không bảo đảm thành công trên đề ẩn.

## 5. Regression recovery audit — 15/12/2026

- **Evidence preserved:** baseline `3436dbc6` and candidate `7c57acc0` remain in Git; no reset, rewrite, remote push, or hidden-case trial was performed. The candidate delta is the 11-commit window `33d44db..7c57acc`, containing visual routing/perception, action validation, recovery/memory, prompt compression, skill, and report changes.
- **Confirmed loop mechanism:** `run_agent_step` can spend two model calls repairing/rejecting one proposal, then return `wait`; the runtime records the step only after `next_action` returns. Repeating unchanged observations therefore consumes calls and wall time before any action step is reported. This explains the observed high-cost/zero-step symptom; the available sanitized traces do not prove the exact hidden-room trigger.
- **Minimal fix:** `agent_loop.py` now fingerprints observable state without ephemeral refs, tracks a per-room elapsed budget (240 s), model-call budget (48), and no-progress budget (4), and terminates bounded recovery with a `done` action. The existing per-step three-call fuse and all deterministic security gates remain unchanged. No runtime or simulation files were modified.
- **Validation:** official preflight 6/6; focused hook/modularity/preflight tests 30/30. Full public suite 241/242; the single failure is pre-existing package hygiene matching `dev1`/`dev2` inside the local `.venv`, which is outside the harness change. Public tests do not establish hidden-case success.
- **Ablation conclusion:** the visual/recovery/prompt changes in the candidate cannot be credited as improvements from offline evidence alone. Retain only the bounded recovery guard as a narrowly scoped reliability fix; keep routing/perception/skill behavior unchanged pending paid comparable trials.
- **Unconfirmed hypotheses:** the room-3 rejected action may involve changed routing/context or action validation; room-4 visual failure may involve image quality/transmission or provider reasoning. No authorized trace isolates either cause, so no hidden-room-specific workaround was added.
