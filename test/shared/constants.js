/**
 * Hằng số cấu hình dùng chung toàn bộ Extension Autopost TikTok Studio & Shop.
 * Kế thừa từ autopost/scheduling/queue.py, autopost/ui/desktop.py, srcold/*, PRD.md & SPEC.md.
 */

export const VIETNAM_OFFSET_MS = 7 * 60 * 60 * 1000;

export const VIDEO_EXTENSIONS = [".mp4", ".mov", ".avi", ".mkv", ".webm"];

export const POST_STATUSES = {
  draft: { label: "Bản nháp", badge: "badge-muted" },
  waiting: { label: "Đang chờ", badge: "badge-waiting" },
  running: { label: "Đang xử lý", badge: "badge-running" },
  scheduled_native: { label: "Đã hẹn giờ trên TikTok", badge: "badge-success" },
  posted: { label: "Đã đăng ngay", badge: "badge-success" },
  failed: { label: "Lỗi", badge: "badge-error" },
  unknown: { label: "Cần đối chiếu Studio", badge: "badge-warning" },
  cancelled: { label: "Đã hủy", badge: "badge-muted" }
};

export const SCHEDULE_MODES = {
  post_now: {
    label: "Đăng ngay lập tức",
    shortLabel: "Đăng ngay",
    description: "Tải video lên TikTok Studio và bấm nút Đăng (Post) ngay bây giờ."
  },
  tiktok_native: {
    label: "Hẹn giờ trực tiếp trên TikTok Studio (Khuyên dùng GPMLogin)",
    shortLabel: "Lịch TikTok Studio",
    description: "Tải video lên ngay và bật nút Hẹn giờ (Schedule) của TikTok Studio. Lên lịch xong có thể đóng GPMLogin!"
  },
  extension_queue: {
    label: "Hẹn giờ trong Hàng đợi Extension (Giữ GPMLogin mở)",
    shortLabel: "Hàng đợi trình duyệt",
    description: "Giữ cửa sổ GPMLogin mở, khi đến đúng giờ hẹn Extension mới tự mở TikTok Studio và bấm Đăng ngay."
  }
};

export const PLATFORMS = [
  { id: "tiktok", name: "TikTok", icon: "🎵", supported: true, studioUrl: "https://www.tiktok.com/tiktokstudio/upload" },
  { id: "facebook_page", name: "Fanpage", icon: "📘", supported: false, studioUrl: "https://business.facebook.com/latest/composer" },
  { id: "youtube", name: "YouTube", icon: "▶️", supported: false, studioUrl: "https://studio.youtube.com" },
  { id: "instagram", name: "Instagram", icon: "📸", supported: false, studioUrl: "https://business.facebook.com/latest/reels_composer" },
  { id: "threads", name: "Threads", icon: "🧵", supported: false, studioUrl: "https://www.threads.net" }
];

export const TIKTOK_URLS = {
  LOGIN: "https://www.tiktok.com/login",
  PASSWORD_LOGIN: "https://www.tiktok.com/login/phone-or-email/email",
  UPLOAD: "https://www.tiktok.com/tiktokstudio/upload",
  CONTENT: "https://www.tiktok.com/tiktokstudio/content",
  ANALYTICS_OVERVIEW: "https://www.tiktok.com/tiktokstudio/analytics/overview",
  ANALYTICS_CONTENT: "https://www.tiktok.com/tiktokstudio/analytics/content"
};

export const DEFAULT_HASHTAG_PRESETS = [
  {
    name: "Xu hướng chung",
    tags: "#viral #trending #fyp #xuhuong #tiktokvietnam"
  },
  {
    name: "Thời trang / Quần áo (từ srcold)",
    tags: "#viral #trending #fyp #quanao #review #clothes #muahe #vay #matme"
  },
  {
    name: "TikTok Shop / Review",
    tags: "#tiktokshop #review #unbox #dealsoc #xuhuongtiktok"
  }
];

export const DEFAULT_SETTINGS = {
  cooldownSeconds: 20,          // Nghỉ giữa 2 bài liên tiếp khi đẩy lô Native Schedule
  closeUploadTabWhenIdle: false,
  showFloatingCompanion: true,  // Hiện thanh trợ lý nổi trên trang TikTok Studio
  autoRetryLogin: true,
  minNativeLeadMinutes: 22      // Tối thiểu 22 phút trong tương lai đối với lịch gốc TikTok Studio
};
