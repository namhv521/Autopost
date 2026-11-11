# Product Requirements Document (PRD)
## Nền tảng Quản lý Nội dung & Hỗ trợ Vận hành Đa Kênh (Autopost Studio Manager)

---

## 1. Tổng quan sản phẩm (Product Overview)

### 1.1. Bối cảnh hiện tại
Hiện tại, repository `Autopost` đang ở phiên bản MVP đơn kênh (`Autopost TikTok`), sử dụng Python + Tkinter và cơ sở dữ liệu cục bộ SQLite (`posts.sqlite3`) để quản lý danh sách video chờ đăng cho một tài khoản duy nhất.

Khi quy mô vận hành mở rộng lên nhiều kênh trên **TikTok, Facebook Fanpage, YouTube, Instagram và Threads**, với khối lượng nội dung lớn (lên kế hoạch trước tới 50 video/kênh và theo dõi tiến độ hàng chục đến hàng trăm kênh mỗi ngày), việc quản lý thủ công qua bảng tính rời rạc (`SP.xlsx`, `acc_login_tiktok.xlsx`) gây thất lạc dữ liệu, trùng lặp video, sai lệch khung giờ hẹn đăng và khó kiểm soát trạng thái từng kênh.

### 1.2. Mục tiêu sản phẩm
Xây dựng ứng dụng Desktop trên Windows đóng vai trò **Trung tâm Quản lý Tài khoản, Lập kế hoạch Nội dung (Batch Planner) và Hỗ trợ Đặt lịch Đa Nền tảng** theo hướng minh bạch, tuân thủ chính sách của các nền tảng:
1. **Quản lý tập trung hồ sơ kênh (Channel Workspace Management)**: Tổ chức hàng trăm kênh thuộc 5 nền tảng theo nhóm, chiến dịch, trạng thái kết nối và hạn mức nội dung.
2. **Lập kế hoạch nội dung theo lô (Batch Content & Native Schedule Planner)**: Chuẩn bị sẵn lộ trình 50 video/kênh kèm mô tả, hashtag, thông tin sản phẩm và tự động phân bổ khung giờ hẹn đăng (Time-slot Generator).
3. **Đồng bộ & Đặt lịch hẹn giờ gốc (Native Scheduling)**:
   - **Tích hợp Official API (OAuth 2.0)**: Gửi video và thiết lập lịch hẹn giờ gốc trực tiếp qua API chính thức của nền tảng (YouTube Data API v3, Meta Graph API cho Facebook/Instagram, Threads API, TikTok Content Posting API).
   - **Chế độ Hỗ trợ Thao tác (Human-in-the-Loop Assisted Mode)**: Đối với các tác vụ đặc thù chưa hỗ trợ qua API (ví dụ: gắn thẻ sản phẩm Affiliate trong Studio), cung cấp bảng điều khiển trợ giúp thao tác nhanh (One-click Copy metadata, mở nhanh trang Studio trên trình duyệt của người vận hành, checklist xác nhận từng bước).

### 1.3. Phạm vi tuân thủ & Giới hạn (Compliance & Non-Goals)
Để đảm bảo an toàn tài khoản và tuân thủ Điều khoản Dịch vụ (ToS) của Google (YouTube), Meta (Facebook, Instagram, Threads) và TikTok:
- **Không** sử dụng kịch bản bot (Selenium/DOM injection) để tự động đăng nhập, vượt CAPTCHA hoặc thao tác ngầm trên giao diện web của nền tảng.
- **Không** tích hợp cơ chế tự động xoay vòng VPN/Proxy hoặc giả lập vân tay trình duyệt (anti-detect/spoofing) nhằm lách giới hạn hệ thống.
- Mọi kết nối tự động đều thực hiện qua **Official OAuth 2.0 API** hoặc do **người vận hành trực tiếp xác nhận** trong chế độ Hỗ trợ thao tác (Assisted Workflow).

---

## 2. Chân dung người dùng & Bài toán (User Personas & Use Cases)

| Vai trò | Nhu cầu chính | Khó khăn hiện tại |
| :--- | :--- | :--- |
| **Quản lý nội dung (Content Planner)** | Lên lịch trước 50 video cho mỗi kênh theo khung giờ cố định hoặc ngẫu nhiên trong khoảng cho phép; gán đúng mô tả, hashtag và mã sản phẩm. | Nhập tay từng bài dễ nhầm file video, trùng giờ đăng, không biết video nào đã lên lịch hay chưa. |
| **Chuyên viên vận hành (Channel Operator)** | Xử lý danh sách kênh được phân công mỗi ngày; theo dõi kênh nào đã đủ lịch 50 bài, kênh nào hết hạn phiên OAuth hoặc cần bổ sung video. | Phải mở từng thư mục và file Excel để tra cứu; không có công cụ copy nhanh caption/hashtag/mã sản phẩm khi thao tác trên Studio. |
| **Quản trị viên (Team Lead)** | Theo dõi tổng quan tiến độ toàn bộ hệ thống kênh mỗi ngày, kiểm soát hạn mức API (Quota) và nhật ký lỗi. | Thiếu bảng điều khiển (Dashboard) thống kê tổng số bài đã lên lịch, đang chờ, hoặc gặp lỗi. |

---

## 3. Yêu cầu chức năng (Functional Requirements)

### 3.1. Phân hệ Quản lý Kênh & Nhóm Kênh (Channel & Workspace Registry)
- **FR-01: Hồ sơ kênh đa nền tảng**
  - Hỗ trợ 5 nền tảng: `tiktok`, `facebook_page`, `youtube`, `instagram`, `threads`.
  - Lưu trữ thông tin định danh kênh: Tên hiển thị, Nền tảng, Nhóm/Chiến dịch (Group/Tag), Thư mục nguồn video mặc định, Trạng thái kết nối OAuth (Active / Expired / Assisted-Only), và Ghi chú vận hành.
- **FR-02: Quản lý phiên làm việc trình duyệt độc lập (Workspace Shortcut)**
  - Cho phép người dùng cấu hình đường dẫn mở nhanh trình duyệt mặc định với thư mục làm việc riêng (User Workspace Directory) do người dùng tự quản lý để phục vụ chế độ **Assisted Mode** (người dùng tự thao tác trên Studio).
- **FR-03: Phân trang, Lọc & Tìm kiếm quy mô lớn**
  - Hỗ trợ quản lý từ 100+ kênh với bộ lọc theo: Nền tảng, Nhóm, Trạng thái lịch (Ví dụ: *"Kênh còn dưới 10 bài hẹn giờ"*, *"Kênh cần làm mới token"*), và tiến độ trong ngày.

### 3.2. Phân hệ Kho Nội dung & Lập lịch hàng loạt (Batch Content & Schedule Planner)
- **FR-04: Nhập liệu theo lô (Batch Import 50 Videos/Channel)**
  - Quét thư mục video theo cấu trúc định sẵn (ví dụ: thư mục kênh hoặc các thư mục con `SP1`..`SP50` kế thừa từ quy trình cũ).
  - Nhập danh sách metadata (Tiêu đề, Mô tả, Hashtag, Mã/Tên sản phẩm) từ tệp CSV/Excel hoặc mẫu (Template) có sẵn.
  - Kiểm tra tính hợp lệ của tệp video trước khi đưa vào lịch (định dạng `.mp4`, `.mov`, `.mkv`, `.webm`, dung lượng > 0, độ dài và tỷ lệ khung hình phù hợp với từng nền tảng).
- **FR-05: Bộ sinh lịch hẹn giờ tự động (Native Schedule Time-Slot Generator)**
  - Cho phép tạo tự động 50 mốc thời gian hẹn đăng (`scheduled_publish_time`) cho một kênh dựa trên quy tắc:
    - Giờ bắt đầu (ví dụ: `06:45`), khoảng cách giữa các bài cố định (ví dụ: `20 phút`) hoặc ngẫu nhiên trong khoảng `[min_interval, max_interval]` (ví dụ: `20–27 phút`), tự động chuyển sang ngày tiếp theo khi vượt quá khung giờ hoạt động trong ngày.
    - Tự động làm tròn phút theo quy định của từng nền tảng (ví dụ: bội số 5 phút đối với bộ chọn giờ của TikTok Studio, hoặc chuẩn ISO 8601 UTC đối với YouTube/Meta API).
    - Tuân thủ giới hạn khoảng thời gian hẹn trước tối thiểu và tối đa của từng nền tảng (ví dụ: tối thiểu 20–30 phút trong tương lai, tối đa 10–75 ngày tùy nền tảng).

### 3.3. Phân hệ Xuất bản & Đặt lịch (Publishing & Assisted Execution)
- **FR-06: Đặt lịch tự động qua Official API (API Mode)**
  - **YouTube**: Tải video qua `YouTube Data API v3` (`videos.insert`, `privacyStatus = "private"`, `publishAt = ISO-8601`).
  - **Facebook Fanpage**: Tải video/Reels qua `Meta Graph API` với `published = false` và `scheduled_publish_time = UNIX_TIMESTAMP`.
  - **Instagram**: Tạo Media Container cho Reels/Video qua `Instagram Graph API` và đặt lịch xuất bản.
  - **Threads**: Tạo và xuất bản bài đăng video/văn bản qua `Threads API`.
  - **TikTok**: Sử dụng `TikTok Content Posting API` để tải video lên kho nháp (Inbox/Draft) hoặc xuất bản trực tiếp theo quyền ứng dụng được cấp.
- **FR-07: Bảng điều khiển Hỗ trợ Thao tác (Assisted Studio Companion Mode)**
  - Dành cho các kênh hoặc bước nghiệp vụ cần thao tác trực tiếp trên giao diện Studio của nền tảng:
    - Hiển thị danh sách 50 bài của kênh đang chọn dưới dạng **Checklist tuần tự**.
    - Cung cấp nút **Copy nhanh (1-Click Copy)**: Đường dẫn file video, Caption + Hashtag, Tên sản phẩm đính kèm, và Giờ hẹn đăng dự kiến.
    - Nút **Mở Studio** giúp mở trang quản lý nội dung của nền tảng trong trình duyệt để người dùng dán thông tin và bấm hẹn giờ thủ công.
    - Nút **Đánh dấu hoàn thành (Mark as Scheduled)** và tùy chọn di chuyển file video đã xử lý sang thư mục lưu trữ (`Archived`) để tránh đăng trùng.

### 3.4. Phân hệ Giám sát, Hàng đợi & Xử lý lỗi (Queue & Monitoring)
- **FR-08: Quản lý trạng thái bài đăng (State Machine)**
  - Mở rộng máy trạng thái hiện có trong `autopost/scheduling/queue.py`:
    - `draft`: Đã tạo trong kế hoạch lô nhưng chưa kích hoạt.
    - `queued`: Đang chờ đẩy lên nền tảng.
    - `uploading`: Đang tải lên qua API hoặc đang mở trong phiên Hỗ trợ thao tác.
    - `scheduled_native`: Đã được hẹn giờ thành công trên hệ thống của nền tảng (lưu kèm `platform_post_id` và `scheduled_at`).
    - `published`: Đã xuất bản công khai.
    - `failed`: Lỗi (kèm mã lỗi chi tiết và hướng dẫn khắc phục).
    - `unconfirmed`: Cần người dùng đối chiếu trên Studio trước khi thử lại (tránh trùng bài).
    - `cancelled`: Đã hủy.
- **FR-09: Quản lý hạn mức (Quota Guard) & Thử lại an toàn**
  - Theo dõi số lượng yêu cầu API trong ngày theo từng tài khoản/ứng dụng để không vượt quá Rate Limit của YouTube/Meta/TikTok.
  - Cơ chế khóa đơn tiến trình (`msvcrt.locking` trên `app.lock`) kế thừa từ kiến trúc hiện tại để tránh chạy trùng ứng dụng.

---

## 4. Yêu cầu phi chức năng (Non-Functional Requirements)

1. **Hiệu năng & Khả năng mở rộng (Scalability)**:
   - Cơ sở dữ liệu SQLite hỗ trợ mượt mà >= 500 kênh và >= 50.000 bản ghi lịch đăng (sử dụng đánh chỉ mục `INDEX` và truy vấn phân trang).
   - Giao diện Desktop (Tkinter / ttk nâng cấp hoặc PySide6) không bị treo (`Not Responding`) khi tải file video lớn nhờ tách luồng nền (`ThreadPoolExecutor` + hàng đợi sự kiện `SimpleQueue`).
2. **Bảo mật dữ liệu cục bộ (Local Security)**:
   - Không lưu mật khẩu dạng văn bản thuần (plaintext) trong CSV/Excel như thư mục `srcold/` cũ.
   - OAuth Access Token / Refresh Token phải được lưu trữ an toàn thông qua **Windows Credential Manager (`keyring`)** hoặc mã hóa cục bộ bằng **DPAPI (`CryptProtectData`)** trên Windows.
3. **Độ tin cậy (Reliability)**:
   - Tự động khôi phục trạng thái an toàn khi ứng dụng bị đóng đột ngột: các tác vụ đang ở trạng thái `uploading` sẽ được chuyển về `unconfirmed` khi khởi động lại để người vận hành kiểm tra trước khi gửi lại.

---

## 5. Lộ trình phát triển (Roadmap)

- **Giai đoạn 1 (Foundation & Multi-Account DB)**:
  - Nâng cấp CSDL SQLite từ 1 bảng `posts` lên mô hình đa kênh (`channels`, `channel_groups`, `batches`, `posts`, `audit_logs`).
  - Xây dựng giao diện Quản lý Kênh (thêm/sửa/nhóm kênh) và Bộ sinh lịch hàng loạt 50 video/kênh (Batch Planner).
- **Giai đoạn 2 (Assisted Studio Companion & TikTok/Meta Native Scheduling)**:
  - Hoàn thiện chế độ **Assisted Mode** (Checklist 50 bài + 1-Click Copy + Lưu trữ video đã lên lịch) để thay thế hoàn toàn các script rời rạc trong `srcold/`.
  - Tích hợp mô-đun OAuth 2.0 và Official API cho Facebook Fanpage, YouTube và TikTok.
- **Giai đoạn 3 (Instagram, Threads & Dashboard Vận hành Quy mô lớn)**:
  - Bổ sung conector API cho Instagram Reels và Threads.
  - Xây dựng Dashboard thống kê năng suất hàng ngày (số kênh đã hoàn thành kế hoạch 50 video, cảnh báo kênh sắp cạn lịch chờ).
