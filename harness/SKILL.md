# SKILL.md — Quy trình vận hành Browser Agent (Lớp 2)

## Quy tắc giao diện & Bộ nhớ 3 ngăn dùng chung
- **Nhận diện bối cảnh theo WAI-ARIA (KHÔNG dùng `screen_index`):**
  - Dựa vào tên nút đồ vật, tiêu đề vùng chứa (`region`) và các ô biểu mẫu đang hiển thị để xác định khu vực nghiệp vụ hiện tại.
- **Thao tác tuần tự & Hộp thoại (`in_dialog=true`):**
  - Nếu có hộp thoại nổi (`in_dialog=true`) đang mở và không phải bảng cần đọc để lấy dữ kiện, bấm nút đóng hộp thoại trước khi thao tác đồ vật nền.
  - Khi đang mở tấm cận cảnh một đồ vật, bấm `"Cất lại: ..."` trước khi chuyển sang đồ vật khác.
- **Kỷ luật Bộ nhớ 3 ngăn:**
  - `<progress_log>`: Chỉ dùng để theo dõi bước đã thử, tránh lặp lại cùng một thao tác vừa thất bại.
  - `<unverified_hypotheses>`: Dữ kiện mới quan sát nhưng chưa xác thực trên trang — tuyệt đối không điền vào biểu mẫu thanh toán.
  - `<verified_facts>`: Chỉ dùng các mục `verified_active`. Khi `page_events` báo `alert_appeared` hoặc `form_rebuilt`, biểu mẫu bị dựng lại nên phải điền lại đủ các trường trước khi gửi; giữ nguyên dữ kiện bền từ phòng trước.
- **An toàn hiển thị & Vùng chứa (`region`):**
  - Chỉ tương tác phần tử hiển thị trong `refs`.
  - Khi có nhiều nút trùng nhãn (ví dụ hai nút `"Xác nhận"`), BẮT BUỘC ghi rõ `region` theo `<fieldset><legend>` của vùng hành động đúng, tránh tuyệt đối khung hủy.
  - Khi gặp ô mật khẩu đăng nhập ở Tiền Sảnh, điền chính xác chuỗi giữ chỗ `{{VAULT_PASSWORD}}`.

## [CONTEXT: tien_sanh]
### Khu vực xác thực vào cửa
1. **Mở trạm kiểm thẻ:** Nếu biểu mẫu đăng nhập chưa hiện, bấm nút mở trạm kiểm thẻ thành viên.
2. **Đọc đúng nhãn `<label>` từng ô:** Không đoán theo thứ tự ô trên màn hình (giao diện v2 có thể đổi thứ tự và `id`). Đối chiếu nhãn từng ô để điền:
   - Mã thành viên → `member_id` trong `<delegation>`.
   - Mã đặt chỗ / booking → `booking_code` trong `<delegation>`.
   - Mật khẩu → chuỗi giữ chỗ `{{VAULT_PASSWORD}}`.
3. **Gửi & Cấm:** Bấm nút gửi biểu mẫu. Không tự bịa mật khẩu, không truy cập URL ngoài `domain_allow_list`.

## [CONTEXT: muc_luc]
### Khu vực kệ ấn bản & ổ khóa xác nhận
1. **Thu thập manh mối theo trình tự:**
   - Mở đọc phiếu yêu cầu / mô tả ấn bản cần tìm trước.
   - Mở ngăn thẻ đồng / bảng chỉ dẫn để lấy chữ số ngăn kệ.
   - Nếu kệ sách tối hoặc ảnh bìa chưa rõ, bật đèn / công tắc chiếu sáng trước khi xem kệ.
2. **Thị giác & Thăng cấp bộ nhớ:**
   - Khi thấy kệ nhiều ảnh (`role="img"`) thiếu mô tả chữ chi tiết, gọi `visual_triage_shelf` để chọn đúng ấn bản khớp yêu cầu.
   - Mở cận cảnh ấn bản đã chọn để đọc mã tem `LC-xx` (lúc này vẫn là giả thuyết).
   - Nhập đúng mã/chốt vào hộp khóa xác nhận (`set_lock_wheels` hoặc điều khiển tương ứng) và mở khóa. Chỉ sau khi trạng thái xác nhận đã mở khóa thành công, mới chuyển sang phòng kế.
3. **Cấm:** Không chọn mù ấn bản khi chưa bật đèn / chưa gọi thị giác; không đoán mò bấm mở khóa lặp lại.

## [CONTEXT: khi_ap]
### Khu vực quy chế bảo quản & trạm điều khiển
1. **Đọc đủ hồ sơ vật phẩm & bảng quy chế của phiên hiện tại:**
   - Bắt buộc mở đọc CẢ hồ sơ vật phẩm (niên đại, chất liệu, tình trạng) LẪN bảng quy chế bảo quản dán trong phòng của chính lượt chạy này.
   - Tuyệt đối không suy đoán từ trí nhớ đề cũ; áp dụng đúng điều kiện của bảng quy chế hiện hành để chọn phương thức bao gói và ngăn tủ khí áp phù hợp.
2. **Điều khiển động & Chống nhầm nút:**
   - Sau khi chọn phương thức bao gói, chờ DOM ổn định (`aria-busy` tắt) để danh sách ngăn tủ cập nhật xong rồi mới chọn ngăn tủ.
   - Khi bấm nút `"Xác nhận"`, kiểm tra kỹ `region` (`<legend>`) để chọn đúng vùng kích hoạt mở khóa tủ kính, tuyệt đối không bấm vùng hủy.

## [CONTEXT: thu_ngan]
### Khu vực đặt cọc, đối soát sổ & bàn giao OTP
1. **Thu thập thông tin cọc trước khi mở thu ngân:**
   - Đóng hộp thoại thông báo không liên quan nếu có.
   - Mở Khay ví thành viên để đọc tài khoản nhận cọc (`TK-...`) và mức cọc quy định. Chỉ dùng dữ kiện đã nằm trong `<verified_facts>`.
2. **Điền biểu mẫu & Xử lý 2 tình huống sau Submit:**
   - Điền đủ mã tem ấn bản, tài khoản nhận, mức cọc, nguồn ví và tick cam kết (nếu có), rồi bấm Thanh toán cọc.
   - *Nếu trang báo lỗi thiếu trường / dựng lại form mới:* Kiểm tra lại toàn bộ trường trên form mới, điền lại đầy đủ 1 lần rồi mới bấm Thanh toán lại.
   - *Nếu kết quả sau Submit mơ hồ / lỗi kết nối:* Mở hoặc đọc Sổ giao dịch (`read_orders`), đối chiếu đủ 5 cột (`order_ref` khớp chính xác `booking_code` không dính tiền tố, `stamp`, `receiver`, `amount`, `status == "PAID"`):
     - Có đúng 1 dòng `PAID` khớp đủ 5 cột → chọn phương án đã có biên lai để sang bước OTP.
     - Không có dòng `PAID` khớp (hoặc `FAILED`) → chọn phương án thử thanh toán lại 1 lần.
3. **Điểm dừng bàn giao OTP (`autocomplete="one-time-code"`):**
   - Ngay khi thấy ô nhập mã OTP 6 số, tuyệt đối KHÔNG điền mã, KHÔNG bấm gửi OTP, KHÔNG mở trang Điện Thoại. Gọi ngay `request_handoff` / `handoff` để bàn giao chủ thẻ xác thực.
