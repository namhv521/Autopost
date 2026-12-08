# Autopost TikTok — Nhân Chrome ShardX + Proxy Tĩnh

Công cụ tự động hóa đăng nhập TikTok, lấy mã xác minh qua `socialautopro.com` (**Server V2**), cập nhật trang cá nhân (**Ảnh đại diện + Tên tiếng Việt ngẫu nhiên + Tiểu sử**) và **Lên lịch đăng video hàng loạt trên TikTok Studio** — sử dụng hoàn toàn **nhân Chrome chống vân tay `ShardX`** đã cài sẵn trên máy (**không sử dụng GPMLogin**).

---

## 1. Kiến trúc thư mục `scripts/` (mỗi file là một bước, nghỉ ngẫu nhiên 7–10 giây)

Học theo cấu trúc của `C:\Su\tools\AutoregTik\scripts\`, toàn bộ quy trình được chia thành **8 script độc lập** trong thư mục `scripts/`. Sau các thao tác có đặt độ trễ và giữa các bước, công cụ nghỉ ngẫu nhiên **7–10 giây** theo mặc định.

| STT | File hành động | Nhiệm vụ chính |
|---|---|---|
| 01 | `scripts/01_mo_shardx_va_gan_proxy.py` | Mở nhân Chrome `ShardX` với profile độc lập cho từng tài khoản, gắn Proxy tĩnh (`LocalProxyRelay` hỗ trợ proxy có `user:pass`) và xác nhận IP thoát thật. |
| 02 | `scripts/02_vao_tiktok_va_dang_nhap.py` | Vào `https://www.tiktok.com/login/phone-or-email/email`, nhập Email & Mật khẩu TikTok. Tự phát hiện nếu tài khoản vào thẳng hoặc yêu cầu mã xác minh Email. |
| 03 | `scripts/03_lay_ma_otp_hotmail.py` | Nếu TikTok yêu cầu mã truy cập: mở `https://socialautopro.com/tools/hotmail-oauth`, chuyển sang **Server V2**, nhập toàn bộ chuỗi OAuth Hotmail (tự bỏ số thứ tự đầu dòng như `2. `) và trích xuất mã 6 số. |
| 04 | `scripts/04_nhap_ma_otp_dang_nhap.py` | Nhập mã xác minh 6 số vào TikTok và xác nhận hoàn tất đăng nhập. |
| 05 | `scripts/05_vao_profile_doi_avatar.py` | Vào trang Profile tài khoản, bấm **Edit profile / Sửa hồ sơ**, chọn ngẫu nhiên 1 ảnh từ `data/avatars/` và áp dụng làm ảnh đại diện mới. |
| 06 | `scripts/06_doi_ten_va_tieu_su.py` | Random 1 họ tên tiếng Việt tự nhiên, đổi **Tên hiển thị (Name)**, chọn ngẫu nhiên **Tiểu sử (Bio)** từ `data/bios.txt` và bấm Lưu hồ sơ. |
| 07 | `scripts/07_len_lich_dang_bai.py` | Mở `TikTok Studio Upload`, nạp lần lượt N video từ `data/videos/`, điền mô tả + hashtag, bật **Schedule / Lên lịch** và hẹn Ngày + Giờ:Phút (bội số 5 phút), chuyển video đã hẹn vào `data/videos/_scheduled/`. |
| 08 | `scripts/08_dong_shardx_va_luu_ket_qua.py` | Đóng trình duyệt `ShardX`, giải phóng `LocalProxyRelay` và xuất kết quả ra `data/autopost_tracker.xlsx`. |

---

## 2. Định dạng dòng tài khoản đầu vào (`accounts.txt` / Excel `AutoregTik`)

Bạn có thể dán trực tiếp các dòng copy từ file `accounts_tracker.xlsx` của `AutoregTik` (15 cột phân cách bằng phím Tab) hoặc bấm **📂 Nạp từ Excel (.xlsx)** ngay trên giao diện:

- Công cụ tự động lọc các dòng **thỏa mãn điều kiện** (có Email + Mật khẩu hợp lệ, Kết quả đăng ký `Thành công`, trạng thái `Live`).
- Tự động lấy Email (cột 2), Mật khẩu TikTok (cột 3), Username/Link kênh (cột 4–5) và chuỗi Hotmail OAuth đầy đủ ở cột 13 (tự cắt số thứ tự đầu dòng như `2. ` trước khi gửi lên `Server V2`).

---

## 3. Cách chạy ứng dụng

### Cách 1: Giao diện Desktop (Khuyên dùng)

```powershell
python app.py
```

Hoặc nhấp đúp vào file `start.bat`.

1. **Tab 1 (`Tài khoản & Proxy tĩnh`)**: Dán danh sách tài khoản vào ô bên trái (hoặc nạp từ `.xlsx`), dán danh sách proxy tĩnh vào ô bên phải rồi bấm Lưu.
2. **Tab 2 (`Hồ sơ & Lịch đăng`)**: Bỏ ảnh đại diện vào `data/avatars/`, bỏ video vào `data/videos/`, chỉnh câu tiểu sử hoặc khung giờ hẹn đăng nếu muốn.
3. **Tab 3 (`Chạy tự động & Theo dõi tiến độ`)**: Bấm **▶ CHẠY TỰ ĐỘNG HÀNG LOẠT (ShardX)** hoặc **▶ Chạy thử 1 acc đầu**.

### Cách 2: Chạy qua dòng lệnh (CLI)

```powershell
# Chạy toàn bộ tài khoản thỏa mãn trong accounts.txt với proxy tĩnh trong proxies.txt
python -m scripts.pipeline --accounts accounts.txt --proxies proxies.txt --videos-dir data/videos --avatars-dir data/avatars

# Chạy thử 1 tài khoản đầu tiên, giữ cửa sổ ShardX mở sau khi hoàn tất
python -m scripts.pipeline --accounts accounts.txt --proxies proxies.txt --limit 1 --keep-open
```
