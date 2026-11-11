# Tài liệu Đặc tả Kỹ thuật (Technical Specification)
## Nền tảng Quản lý Nội dung & Hỗ trợ Vận hành Đa Kênh (Autopost Studio Manager)

---

## 1. Kiến trúc hệ thống (System Architecture)

### 1.1. Kế thừa và Nâng cấp từ Repo hiện tại
Hệ thống kế thừa triết lý thiết kế gọn nhẹ, chạy cục bộ trên Windows (`LOCALAPPDATA`) của repo hiện tại (`app.py`, `autopost/`) và mở rộng từ **kiến trúc đơn tài khoản** sang **kiến trúc đa kênh, đa nền tảng**:

```text
C:\Su\tools\Autopost\
├── app.py                          # Điểm khởi chạy ứng dụng
├── requirements.txt                # Các thư viện phụ thuộc
├── PRD.md                          # Tài liệu yêu cầu sản phẩm
├── SPEC.md                         # Tài liệu đặc tả kỹ thuật
└── autopost/
    ├── __init__.py
    ├── main.py                     # Khởi tạo app, khóa app.lock, kết nối SQLite & điều phối
    ├── config.py                   # Cấu hình đường dẫn, hằng số nền tảng, múi giờ (UTC+7)
    ├── storage/
    │   ├── __init__.py
    │   ├── database.py             # Quản lý kết nối SQLite (WAL mode) và Migration
    │   ├── repositories.py         # CRUD cho Channels, Groups, Batches, Posts
    │   └── credential_store.py     # Lưu trữ OAuth Token an toàn qua Windows DPAPI / Keyring
    ├── scheduling/
    │   ├── __init__.py
    │   ├── queue.py                # Hàng đợi tác vụ và chuyển đổi trạng thái (State Machine)
    │   ├── slot_generator.py       # Bộ sinh 50 khung giờ hẹn đăng (cố định / ngẫu nhiên)
    │   └── batch_importer.py       # Quét thư mục video (SP1..SP50) & nạp CSV/Excel metadata
    ├── workspace/
    │   ├── __init__.py
    │   ├── launcher.py             # Mở trình duyệt hệ thống theo thư mục làm việc của người dùng
    │   └── clipboard_helper.py     # Hỗ trợ copy nhanh Caption, Hashtag, Sản phẩm, Giờ hẹn
    ├── platforms/
    │   ├── __init__.py             # Định nghĩa BasePlatformAdapter, ngoại lệ và kết quả trả về
    │   ├── tiktok_api.py           # TikTok Content Posting API + Hỗ trợ Studio Checklist
    │   ├── facebook_api.py         # Meta Graph API (Fanpage Video / Reels Native Schedule)
    │   ├── youtube_api.py          # YouTube Data API v3 (videos.insert + publishAt)
    │   ├── instagram_api.py        # Instagram Graph API (Media Container & Reels)
    │   └── threads_api.py          # Threads Publishing API
    └── ui/
        ├── __init__.py
        ├── desktop.py              # Cửa sổ chính (Main Window) với điều hướng đa tab
        ├── views/
        │   ├── dashboard_view.py   # Tổng quan tiến độ hàng trăm kênh trong ngày
        │   ├── channels_view.py    # Quản lý danh sách kênh, nhóm kênh & trạng thái OAuth
        │   ├── planner_view.py     # Lập lịch hàng loạt (50 video/kênh)
        │   ├── companion_view.py   # Bảng điều khiển Hỗ trợ thao tác (Assisted Checklist)
        │   └── queue_view.py       # Giám sát hàng đợi tải lên & nhật ký lỗi
        └── components/
            └── widgets.py          # Các thành phần giao diện tái sử dụng (Bộ lọc, Bảng phân trang)
```

---

## 2. Thiết kế Cơ sở dữ liệu (SQLite Schema Specification)

Dữ liệu được lưu tại `%LOCALAPPDATA%\AutopostStudio\autopost.sqlite3`. Kích hoạt chế độ `PRAGMA journal_mode=WAL;` và `PRAGMA foreign_keys=ON;` để đảm bảo hiệu năng khi đọc/ghi đồng thời giữa luồng UI và luồng Worker.

### 2.1. Bảng `channel_groups` (Nhóm kênh / Chiến dịch)
```sql
CREATE TABLE IF NOT EXISTS channel_groups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    description TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL
);
```

### 2.2. Bảng `channels` (Danh mục Kênh đa nền tảng)
```sql
CREATE TABLE IF NOT EXISTS channels (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id INTEGER REFERENCES channel_groups(id) ON DELETE SET NULL,
    platform TEXT NOT NULL CHECK(platform IN ('tiktok', 'facebook_page', 'youtube', 'instagram', 'threads')),
    display_name TEXT NOT NULL,
    external_account_id TEXT NOT NULL DEFAULT '',   -- Page ID, Channel ID, hoặc OpenID
    execution_mode TEXT NOT NULL DEFAULT 'assisted' CHECK(execution_mode IN ('api', 'assisted')),
    workspace_dir TEXT NOT NULL DEFAULT '',         -- Đường dẫn thư mục làm việc cục bộ (nếu dùng Assisted Mode)
    default_video_dir TEXT NOT NULL DEFAULT '',     -- Thư mục gốc chứa video của kênh
    schedule_start_time TEXT NOT NULL DEFAULT '07:00',
    interval_min INTEGER NOT NULL DEFAULT 20,       -- Khoảng cách tối thiểu giữa 2 bài (phút)
    interval_max INTEGER NOT NULL DEFAULT 27,       -- Khoảng cách tối đa giữa 2 bài (phút)
    daily_target INTEGER NOT NULL DEFAULT 50,       -- Số lượng video mục tiêu mỗi đợt lên lịch
    status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active', 'token_expired', 'paused')),
    notes TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_channels_platform_group ON channels(platform, group_id);
CREATE INDEX IF NOT EXISTS idx_channels_status ON channels(status);
```

### 2.3. Bảng `batches` (Đợt lập lịch hàng loạt - Ví dụ: Lô 50 Video)
```sql
CREATE TABLE IF NOT EXISTS batches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    channel_id INTEGER NOT NULL REFERENCES channels(id) ON DELETE CASCADE,
    name TEXT NOT NULL,                             -- VD: "Lô 50 Video ngày 11/11/2026"
    total_videos INTEGER NOT NULL DEFAULT 0,
    completed_videos INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'in_progress' CHECK(status IN ('draft', 'in_progress', 'completed', 'cancelled')),
    created_at REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_batches_channel ON batches(channel_id, status);
```

### 2.4. Bảng `posts` (Bài đăng & Lịch hẹn giờ gốc - Mở rộng từ bảng `posts` hiện tại)
```sql
CREATE TABLE IF NOT EXISTS posts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    channel_id INTEGER NOT NULL REFERENCES channels(id) ON DELETE CASCADE,
    batch_id INTEGER REFERENCES batches(id) ON DELETE SET NULL,
    sequence_no INTEGER NOT NULL DEFAULT 1,         -- Thứ tự bài trong lô (1..50)
    video_path TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',                 -- Dùng cho YouTube / Facebook
    caption TEXT NOT NULL DEFAULT '',               -- Mô tả bài viết
    hashtags TEXT NOT NULL DEFAULT '',              -- Chuỗi hashtag (#tag1 #tag2)
    product_ref TEXT NOT NULL DEFAULT '',           -- Mã / Tên sản phẩm tham chiếu (hỗ trợ thao tác gắn thẻ)
    scheduled_at REAL NOT NULL,                     -- Thời điểm hẹn đăng trên nền tảng (Unix timestamp UTC)
    status TEXT NOT NULL DEFAULT 'waiting' CHECK(
        status IN (
            'draft',            -- Mới tạo trong bảng kế hoạch
            'waiting',          -- Sẵn sàng thực thi
            'running',          -- Đang tải lên API hoặc đang mở trong Assisted Mode
            'scheduled_native', -- Đã hẹn giờ thành công trên nền tảng
            'posted',           -- Đã đăng ngay thành công
            'failed',           -- Gặp lỗi
            'unknown',          -- Cần đối chiếu trên Studio
            'cancelled'         -- Đã hủy
        )
    ),
    platform_post_id TEXT NOT NULL DEFAULT '',      -- ID bài đăng trả về từ API nền tảng
    detail TEXT NOT NULL DEFAULT '',                -- Thông báo trạng thái hoặc chi tiết lỗi
    archive_after_schedule INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_posts_channel_status ON posts(channel_id, status, scheduled_at);
CREATE INDEX IF NOT EXISTS idx_posts_status_scheduled ON posts(status, scheduled_at);
```

---

## 3. Đặc tả Thuật toán & Logic Nghiệp vụ (Core Business Logic)

### 3.1. Bộ sinh khung giờ hẹn đăng (`autopost/scheduling/slot_generator.py`)
Khi người vận hành chuẩn bị một lô $N = 50$ video cho một kênh:
1. **Đầu vào**:
   - `base_date`: Ngày bắt đầu lên lịch (múi giờ Việt Nam `UTC+7`).
   - `start_time`: Giờ bắt đầu (ví dụ `06:45`).
   - `count`: Số lượng video (mặc định `50`).
   - `interval_min`, `interval_max`: Khoảng cách ngẫu nhiên hoặc cố định giữa hai bài liên tiếp (ví dụ `20` đến `27` phút).
   - `minute_step`: Bước làm tròn phút theo yêu cầu nền tảng:
     - TikTok Studio UI yêu cầu phút là bội số của `5` (`00, 05, 10, ..., 55`).
     - YouTube / Facebook API chấp nhận độ chính xác đến từng phút (`step = 1`).
2. **Quy tắc tính toán**:
   - Bài thứ $1$: $T_1 = \text{round\_up}(\text{base\_datetime}, \text{minute\_step})$. Đảm bảo $T_1 \ge \text{now} + \Delta_{\text{min\_lead}}$ (trong đó $\Delta_{\text{min\_lead}} = 25\text{ phút}$ để tránh lỗi thời gian hẹn quá gần thời điểm hiện tại).
   - Bài thứ $i$ ($i \in [2..N]$):
     $$\Delta_i = \text{random.randint}(\text{interval\_min}, \text{interval\_max})$$
     $$T_i = \text{round\_to\_step}(T_{i-1} + \Delta_i, \text{minute\_step})$$
     Nếu $T_i \le T_{i-1}$ sau khi làm tròn, cộng thêm một bước `minute_step`.
   - Toàn bộ danh sách $[T_1, T_2, \dots, T_{50}]$ được hiển thị trước trên bảng **Preview** để người dùng duyệt hoặc tinh chỉnh trước khi lưu vào bảng `posts`.

### 3.2. Bộ nhập liệu theo lô (`autopost/scheduling/batch_importer.py`)
Hỗ trợ 2 phương thức nạp 50 video cho một kênh:
1. **Quét theo cấu trúc thư mục sản phẩm (`SP1` .. `SP50`)**:
   - Duyệt tuần tự từ `SP1` đến `SP50` trong thư mục nguồn của kênh.
   - Lấy tệp video hợp lệ đầu tiên trong mỗi thư mục con, ghép với dòng tương ứng trong tệp danh mục sản phẩm/mô tả (`.csv` hoặc `.xlsx`).
2. **Quét phẳng theo danh sách tệp trong thư mục (Flat Folder Scan)**:
   - Lấy tối đa 50 tệp video theo thứ tự tên tệp (natural sort) và áp dụng mẫu mô tả/hashtag chung hoặc danh sách mô tả từ tệp CSV.

---

## 4. Đặc tả Tích hợp Nền tảng (`autopost/platforms/`)

### 4.1. Giao diện Chuẩn (`BasePlatformAdapter`)
```python
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

@dataclass
class PublishPayload:
    post_id: int
    video_path: Path
    title: str
    caption: str
    hashtags: str
    product_ref: str
    scheduled_timestamp: float  # Unix timestamp (UTC)

@dataclass
class PublishResult:
    status: str                 # 'scheduled_native', 'posted', 'unknown', 'failed'
    platform_post_id: str = ""
    detail: str = ""

class BasePlatformAdapter:
    def validate_payload(self, payload: PublishPayload) -> None:
        """Kiểm tra điều kiện tệp video, độ dài caption, và khoảng thời gian hẹn giờ."""
        raise NotImplementedError

    def schedule_via_api(
        self,
        channel_id: int,
        payload: PublishPayload,
        progress: Callable[[str], None],
    ) -> PublishResult:
        """Gọi Official API để tải lên và đặt lịch hẹn giờ gốc trên nền tảng."""
        raise NotImplementedError

    def studio_upload_url(self, external_account_id: str = "") -> str:
        """Trả về URL trang Studio chính thức để hỗ trợ người vận hành trong Assisted Mode."""
        raise NotImplementedError
```

### 4.2. Đặc tả chi tiết theo từng Nền tảng

| Nền tảng | Official API Endpoint (Chế độ API) | Tham số Hẹn giờ Gốc (Native Schedule) | Giới hạn & Quy tắc Kiểm tra (Validation) | URL Hỗ trợ Thao tác (Assisted Studio URL) |
| :--- | :--- | :--- | :--- | :--- |
| **TikTok** | TikTok Content Posting API (`/v2/post/publish/video/init/`) | Tải lên Inbox/Draft hoặc xuất bản trực tiếp qua OAuth | Video `.mp4/.mov/.webm`, tối đa 4GB; Caption tối đa 2.200 ký tự; Bội số 5 phút khi hẹn trên Studio | `https://www.tiktok.com/tiktokstudio/upload` |
| **Facebook Fanpage** | Meta Graph API (`/{page-id}/videos` hoặc `/video_reels`) | `published=false`, `scheduled_publish_time=<unix_ts>` | Hẹn trước từ 10 phút đến 75 ngày; cần `pages_manage_posts` | `https://business.facebook.com/latest/composer` |
| **YouTube** | YouTube Data API v3 (`POST /upload/youtube/v3/videos?part=snippet,status`) | `status.privacyStatus="private"`, `status.publishAt="<ISO-8601 UTC>"` | Tiêu đề <= 100 ký tự, Mô tả <= 5.000 ký tự; Lưu ý hạn mức Quota mặc định của Google Cloud Project | `https://studio.youtube.com` |
| **Instagram** | Instagram Graph API (`/{ig-user-id}/media` & `/media_publish`) | `media_type="REELS"`, hỗ trợ hẹn giờ qua Content Publishing API hoặc Meta Business Suite | Tài khoản Instagram Business/Creator kết nối với Facebook Page | `https://business.facebook.com/latest/reels_composer` |
| **Threads** | Threads API (`/{threads-user-id}/threads` -> `/threads_publish`) | Tạo container `media_type="VIDEO"` và xuất bản qua OAuth token | Văn bản tối đa 500 ký tự; Video tối đa 5 phút | `https://www.threads.net` |

---

## 5. Đặc tả Chế độ Hỗ trợ Thao tác (Assisted Studio Companion Mode)

Đối với người dùng quản lý nhiều kênh cần thao tác trực tiếp trên giao diện web (ví dụ: gắn sản phẩm Affiliate vào từng video trên TikTok Studio hoặc kiểm tra bản quyền nhạc trước khi bấm Hẹn giờ), hệ thống cung cấp **Companion Mode** thay thế cho cách điều khiển trình duyệt tự động:

1. **Cách ly không gian làm việc hợp lệ (User-Managed Browser Workspaces)**:
   - Mỗi kênh trong bảng `channels` có thể liên kết với một thư mục dữ liệu trình duyệt cục bộ do người dùng tự thiết lập (`workspace_dir`).
   - Khi người vận hành chọn kênh và bấm **"Mở Không gian Làm việc (Open Studio)"**, ứng dụng chỉ gọi lệnh khởi chạy trình duyệt chuẩn của hệ thống mở thẳng trang Studio của nền tảng đó để người vận hành làm việc trực tiếp (không sử dụng WebDriver/Selenium can thiệp vào trang).
2. **Bảng Trợ lý Thao tác Nhanh (Step-by-Step Assistant Panel)**:
   - Hiển thị bài đang chọn trong lô 50 bài (ví dụ: `Bài 12/50 - SP12`).
   - Các nút chức năng 1-Click:
     - `[Copy Đường dẫn Video]`: Copy đường dẫn tuyệt đối của tệp video vào Clipboard để người dùng dán (`Ctrl+V`) ngay vào hộp thoại chọn tệp của Windows.
     - `[Copy Mô tả + Hashtag]`: Copy toàn bộ nội dung mô tả đã ghép sẵn hashtag vào Clipboard.
     - `[Copy Tên/Mã Sản phẩm]`: Copy chính xác tên sản phẩm (`product_ref`) để dán vào ô tìm kiếm sản phẩm.
     - `[Hiển thị Giờ Hẹn]`: Hiển thị rõ ngày và giờ hẹn đã tính sẵn (ví dụ: `14:25 - 11/11/2026`) để người dùng chọn trên lịch của Studio.
   - Khi người dùng bấm **`[Hoàn tất & Chuyển bài tiếp (Next)]`**:
     - Cập nhật trạng thái bài hiện tại sang `scheduled_native`.
     - Tăng bộ đếm tiến độ của kênh (`12/50 -> 13/50`).
     - Tự động nạp thông tin của bài số 13 vào Clipboard (tùy chọn) và chuyển dòng chọn xuống bài 13.

---

## 6. Thiết kế Giao diện Người dùng (Desktop UI Specification)

Giao diện nâng cấp từ `autopost/ui/desktop.py` (kích thước tối thiểu `1280x780`), chia làm 4 khu vực chính qua thanh điều hướng bên trái (Sidebar) hoặc `ttk.Notebook`:

### 6.1. Tab 1: Tổng quan Vận hành (Daily Operations Dashboard)
- **Thẻ chỉ số (KPI Cards)**:
  - Tổng số kênh đang quản lý (phân theo 5 nền tảng).
  - Số kênh đã hoàn thành kế hoạch lên lịch trong ngày (ví dụ: `42 / 100 kênh`).
  - Tổng số video đã lên lịch hẹn giờ (`scheduled_native`) / đang chờ (`waiting`) / cần kiểm tra (`unknown` / `failed`).
- **Bảng Tiến độ Kênh Hàng ngày**:
  - Liệt kê các kênh cần xử lý hôm nay, thanh tiến độ (ví dụ: `35/50 video`), thời điểm bài hẹn giờ cuối cùng của kênh (giúp phát hiện kênh sắp hết bài gối đầu).

### 6.2. Tab 2: Quản lý Kênh & Nhóm (Channel Manager)
- Bảng danh sách kênh có bộ lọc theo Nền tảng (`TikTok`, `Facebook`, `YouTube`, `Instagram`, `Threads`), Nhóm chiến dịch và Trạng thái.
- Biểu mẫu Thêm/Sửa Kênh:
  - Cấu hình thông tin kênh, thư mục nguồn video mặc định, cấu hình khung giờ hẹn mặc định (`start_time`, `interval_min`, `interval_max`, `daily_target = 50`).
  - Nút **Kết nối OAuth 2.0** (cho chế độ API) hoặc **Chọn thư mục Workspace & Mở Studio** (cho chế độ Assisted).

### 6.3. Tab 3: Lập kế hoạch Lô 50 Video (Batch Schedule Planner)
- Chọn Kênh -> Chọn Thư mục nguồn (hoặc nạp file CSV/Excel).
- Bấm **"Sinh lịch 50 Video"**:
  - Hiển thị bảng xem trước 50 dòng: `STT | Tệp Video | Mô tả & Hashtag | Sản phẩm | Giờ hẹn dự kiến | Trạng thái tệp`.
- Bấm **"Lưu vào Hàng đợi Kênh"** để ghi toàn bộ 50 bản ghi vào SQLite trong một giao dịch (`BEGIN TRANSACTION ... COMMIT`).

### 6.4. Tab 4: Bảng Điều khiển Thực thi & Hàng đợi (Execution & Companion Queue)
- **Khung bên trái**: Danh sách bài đăng của kênh đang chọn (lọc theo lô 50 bài).
- **Khung bên phải**:
  - Nếu kênh ở chế độ **API Mode**: Nút `Chạy hàng đợi API`, `Tạm dừng`, hiển thị tiến độ tải lên và hạn mức Quota.
  - Nếu kênh ở chế độ **Assisted Mode**: Hiển thị **Bảng Trợ lý Thao tác Nhanh** (các nút 1-Click Copy, giờ hẹn nổi bật, nút `Mở Studio`, nút `Đánh dấu Đã lên lịch & Sang bài kế tiếp`).

---

## 7. Cơ chế Đa luồng, Khôi phục Lỗi & Bảo mật

1. **Điều phối Worker (`ThreadPoolExecutor`)**:
   - Giao diện Tkinter luôn chạy trên Main Thread, cập nhật trạng thái qua vòng lặp `root.after(250, self.tick)` đọc từ `queue.SimpleQueue` (giữ nguyên mô hình ổn định của `autopost/ui/desktop.py`).
   - Các tác vụ đọc/kiểm tra hàng chục tệp video hoặc tải video qua API chạy trên Background Worker để không làm đơ giao diện.
2. **Bảo vệ Chống Trùng Bài (Idempotency & Crash Recovery)**:
   - Khi khởi động ứng dụng, mọi bản ghi có trạng thái `running` (do ứng dụng tắt đột ngột trước đó) được tự động chuyển sang `unknown` (*"Cần đối chiếu trên Studio trước khi thử lại"*), kế thừa chính xác cơ chế an toàn hiện có trong `PostQueue.__init__`.
3. **Di chuyển Dữ liệu (Migration từ phiên bản cũ)**:
   - Khi phát hiện cơ sở dữ liệu `posts.sqlite3` cũ chỉ có bảng `posts(id, video, caption, due, status, detail)`, hệ thống tự động tạo một kênh mặc định (`Default TikTok Channel`) và ánh xạ toàn bộ các bài hiện có sang cấu trúc bảng mới mà không làm mất lịch sử của người dùng.
