# Autopost TikTok Studio & Shop — Extension cho GPMLogin

Extension Google Chrome (Manifest V3) đóng gói **toàn bộ tính năng của repository `Autopost` (`autopost/`, `srcold/`, `PRD.md`, `SPEC.md`)** để tích hợp trực tiếp vào các Profile của **GPMLogin** (hoặc Google Chrome / Chromium bất kỳ).

## Tính năng tích hợp đầy đủ

1. **Lên lịch & Đăng bài tự động CÓ hoặc KHÔNG gắn giỏ hàng TikTok Shop**:
   - **Có gắn giỏ hàng (`🛒 BẬT`)**: Tự động mở hộp thoại `+ Add / + Thêm`, tìm kiếm sản phẩm theo Tên hoặc Mã ID sản phẩm, chọn sản phẩm, đặt tiêu đề rút gọn (tùy chọn) và gắn giỏ hàng vào video trước khi lên lịch / đăng.
   - **Không gắn giỏ hàng (`TẮT`)**: Bỏ qua bước giỏ hàng, tự động tải video, điền mô tả + hashtag và lên lịch / đăng video thường.
2. **3 Chế độ Đăng & Lên lịch linh hoạt**:
   - **Hẹn giờ trực tiếp trên TikTok Studio (`tiktok_native`)** *(Khuyên dùng cho GPMLogin)*: Đẩy video lên TikTok Studio ngay bây giờ, bật nút `Schedule / Lên lịch` gốc của TikTok, tự chọn Ngày & Giờ:Phút (làm tròn bội số 5 phút). **Sau khi Extension đẩy xong lô video, bạn có thể đóng hoàn toàn Profile GPMLogin để tiết kiệm RAM**, TikTok sẽ tự xuất bản đúng giờ!
   - **Hẹn giờ bằng Hàng đợi Extension (`extension_queue`)**: Lưu lịch cục bộ bằng `chrome.alarms` + `IndexedDB`. Giữ cửa sổ GPMLogin mở, đến đúng giờ hẹn Extension tự mở tab TikTok Studio và bấm Đăng ngay.
   - **Đăng ngay lập tức (`post_now`)**: Đẩy lên và xuất bản công khai ngay.
3. **Lên lịch Hàng loạt (Thư mục phẳng & Cấu trúc `SP1` → `SP50`)**:
   - Tự nhận diện thư mục phẳng (`1.mp4, 2.mp4, 10.mp4`) hoặc cấu trúc thư mục con `SP1`..`SP50`.
   - Đọc trực tiếp tệp **`SP.xlsx`** hoặc **`SP.csv`** (không cần cài thêm phần mềm ngoài) để ghép tự động sản phẩm cho từng video, cho phép bật/tắt giỏ hàng riêng từng bài ngay trên Bảng Xem Trước.
   - Bộ sinh khung giờ ngẫu nhiên theo **Phút** (`20–27 phút`) hoặc theo **Giờ** (`10–15 giờ`), tự nhảy sang ngày mới khi qua `24:00`.
4. **Trợ lý Thao tác Nhanh 1-Click (`Assisted Companion`) & Thanh Nổi trên TikTok Studio**:
   - Hiển thị khung trợ lý gọn ở góc phải dưới trang TikTok Studio kèm các nút 1-Click nạp Video, Copy Mô tả + Hashtag, Copy Tên sản phẩm.
5. **Quét số liệu Lượt xem (`TikTok Analytics`) & Xuất CSV**:
   - Tự động đọc tổng lượt xem kênh, mức tăng trưởng `+/-` so với lần quét trước, lượt xem theo ngày và từng video, xuất báo cáo `.csv`.

---

## Cách thêm Extension vào GPMLogin

### Cách 1: Thêm trực tiếp trong phần mềm GPMLogin (Áp dụng nhanh cho nhiều Profile)
1. Mở phần mềm **GPMLogin**.
2. Vào mục **Quản lý Extension (Extensions)** hoặc khi **Tạo mới / Chỉnh sửa Profile** ➔ mục **Extensions**.
3. Trỏ đường dẫn thư mục tiện ích giải nén thẳng tới thư mục:
   ```text
   C:\Su\tools\Autopost\test
   ```
   *(Lưu ý: Nếu phiên bản GPMLogin bạn đang dùng yêu cầu tải lên tệp `.zip`, hãy nén **các tệp bên trong** thư mục `test` — sao cho `manifest.json` nằm ngay ở gốc tệp zip — rồi tải lên).*

### Cách 2: Thêm trực tiếp trong cửa sổ trình duyệt của Profile GPMLogin
1. Bấm **Start / Mở** Profile trong GPMLogin.
2. Gõ `chrome://extensions` vào thanh địa chỉ trình duyệt vừa mở rồi nhấn `Enter`.
3. Gạt bật nút **Developer mode (Chế độ dành cho nhà phát triển)** ở góc trên bên phải.
4. Bấm nút **Load unpacked (Tải tiện ích đã giải nén)** ở góc trên bên trái.
5. Chọn thư mục **`C:\Su\tools\Autopost\test`** ➔ Bấm **Select Folder**.
6. Ghim biểu tượng **🎵 Autopost TikTok Studio & Shop** lên thanh công cụ và bấm **Mở Trung Tâm Lên Lịch & Giỏ Hàng (Full)** để sử dụng!
