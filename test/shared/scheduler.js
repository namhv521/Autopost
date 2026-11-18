/**
 * Bộ xử lý thời gian Việt Nam (UTC+7), kiểm tra tệp video, natural sort,
 * và bộ sinh lịch hàng loạt (Slot Generator từ SPEC.md, folder_batch.py & 5_schedule_post.py).
 */
import { VIDEO_EXTENSIONS, VIETNAM_OFFSET_MS } from "./constants.js";

/**
 * Chuyển Unix timestamp (ms) sang chuỗi "DD/MM/YYYY HH:MM" theo giờ Việt Nam (UTC+7).
 */
export function formatVietnamDateTime(timestampMs) {
  if (!timestampMs || !Number.isFinite(timestampMs)) return "—";
  const vn = new Date(timestampMs + VIETNAM_OFFSET_MS);
  const dd = String(vn.getUTCDate()).padStart(2, "0");
  const mm = String(vn.getUTCMonth() + 1).padStart(2, "0");
  const yyyy = vn.getUTCFullYear();
  const hh = String(vn.getUTCHours()).padStart(2, "0");
  const min = String(vn.getUTCMinutes()).padStart(2, "0");
  return `${dd}/${mm}/${yyyy} ${hh}:${min}`;
}

/**
 * Tách các thành phần ngày/giờ theo múi giờ Việt Nam (UTC+7) để truyền cho Datepicker/Timepicker TikTok Studio.
 */
export function getVietnamDateParts(timestampMs) {
  const vn = new Date(timestampMs + VIETNAM_OFFSET_MS);
  return {
    year: vn.getUTCFullYear(),
    month: vn.getUTCMonth() + 1,
    day: vn.getUTCDate(),
    hour: vn.getUTCHours(),
    minute: vn.getUTCMinutes(),
    isoDate: `${vn.getUTCFullYear()}-${String(vn.getUTCMonth() + 1).padStart(2, "0")}-${String(vn.getUTCDate()).padStart(2, "0")}`
  };
}

/**
 * Đọc chuỗi "DD/MM/YYYY HH:MM" (hoặc "YYYY-MM-DDTHH:MM") theo giờ Việt Nam (UTC+7) thành timestamp (ms).
 */
export function parseVietnamDateTime(input, nowMs = Date.now(), { mustBeFuture = true } = {}) {
  const raw = String(input || "").trim();
  if (!raw) {
    throw new Error("Vui lòng nhập ngày giờ theo định dạng DD/MM/YYYY HH:MM.");
  }

  let day, month, year, hour, minute;

  const dmyMatch = raw.match(/^(\d{1,2})[\/\-](\d{1,2})[\/\-](\d{4})\s+(\d{1,2}):(\d{2})$/);
  const isoMatch = raw.match(/^(\d{4})-(\d{2})-(\d{2})[T\s](\d{2}):(\d{2})/);

  if (dmyMatch) {
    day = Number(dmyMatch[1]);
    month = Number(dmyMatch[2]);
    year = Number(dmyMatch[3]);
    hour = Number(dmyMatch[4]);
    minute = Number(dmyMatch[5]);
  } else if (isoMatch) {
    year = Number(isoMatch[1]);
    month = Number(isoMatch[2]);
    day = Number(isoMatch[3]);
    hour = Number(isoMatch[4]);
    minute = Number(isoMatch[5]);
  } else {
    throw new Error("Nhập ngày giờ đúng mẫu DD/MM/YYYY HH:MM (ví dụ: 20/11/2026 08:30).");
  }

  if (month < 1 || month > 12 || day < 1 || day > 31 || hour < 0 || hour > 23 || minute < 0 || minute > 59) {
    throw new Error("Ngày hoặc giờ không hợp lệ.");
  }

  const check = new Date(Date.UTC(year, month - 1, day, hour, minute, 0, 0));
  if (
    check.getUTCFullYear() !== year ||
    check.getUTCMonth() !== month - 1 ||
    check.getUTCDate() !== day
  ) {
    throw new Error("Ngày tháng không tồn tại trên lịch.");
  }

  const timestampMs = check.getTime() - VIETNAM_OFFSET_MS;
  if (mustBeFuture && timestampMs <= nowMs) {
    throw new Error("Ngày giờ hẹn đăng phải nằm ở tương lai.");
  }
  return timestampMs;
}

/**
 * Làm tròn lên bội số phút (mặc định 5 phút cho bộ chọn giờ của TikTok Studio).
 */
export function roundUpToMinuteStep(timestampMs, minuteStep = 5) {
  if (!minuteStep || minuteStep <= 1) {
    return Math.ceil(timestampMs / 60000) * 60000;
  }
  const stepMs = minuteStep * 60 * 1000;
  return Math.ceil(timestampMs / stepMs) * stepMs;
}

/**
 * Đảm bảo mốc hẹn giờ trên TikTok Studio cách thời điểm hiện tại ít nhất minLeadMinutes (mặc định 25 phút)
 * và tròn bội số 5 phút, tối đa 10 ngày theo giới hạn TikTok Studio.
 */
export function normalizeTikTokNativeTime(timestampMs, nowMs = Date.now(), minLeadMinutes = 22) {
  const minAllowed = nowMs + minLeadMinutes * 60 * 1000;
  const base = Math.max(timestampMs, minAllowed);
  return roundUpToMinuteStep(base, 5);
}

/**
 * Sinh ngẫu nhiên số nguyên trong đoạn [min, max].
 */
export function randomIntInclusive(min, max) {
  const lo = Math.ceil(Math.min(min, max));
  const hi = Math.floor(Math.max(min, max));
  return Math.floor(Math.random() * (hi - lo + 1)) + lo;
}

/**
 * Bộ sinh khung giờ hẹn đăng hàng loạt (Slot Generator từ SPEC.md mục 3.1 + 5_schedule_post.py + folder_batch.py).
 * @param {Object} params
 * @param {number} params.startTimestampMs - Thời điểm bắt đầu bài 1 (ms UTC)
 * @param {number} params.count - Số lượng bài cần sinh lịch
 * @param {number} params.intervalMin - Khoảng cách tối thiểu
 * @param {number} params.intervalMax - Khoảng cách tối đa
 * @param {'minutes'|'hours'} params.unit - Đơn vị khoảng cách ('minutes' hoặc 'hours')
 * @param {number} params.minuteStep - Bước làm tròn phút (5 đối với TikTok Studio Native, 1 đối với Local Queue)
 * @param {number} params.minLeadMinutes - Khoảng đệm tối thiểu so với hiện tại (phút)
 */
export function generateScheduleSlots({
  startTimestampMs,
  count,
  intervalMin,
  intervalMax,
  unit = "minutes",
  minuteStep = 5,
  minLeadMinutes = 25,
  nowMs = Date.now()
}) {
  if (count <= 0) return [];
  const multiplierMinutes = unit === "hours" ? 60 : 1;
  const minMins = Math.max(1, Number(intervalMin) * multiplierMinutes);
  const maxMins = Math.max(minMins, Number(intervalMax) * multiplierMinutes);

  const slots = [];
  const minFirst = nowMs + minLeadMinutes * 60 * 1000;
  let current = roundUpToMinuteStep(Math.max(startTimestampMs, minFirst), minuteStep);
  slots.push(current);

  for (let i = 1; i < count; i++) {
    const deltaMinutes = randomIntInclusive(minMins, maxMins);
    let next = roundUpToMinuteStep(current + deltaMinutes * 60 * 1000, minuteStep);
    if (next <= current) {
      next = current + Math.max(1, minuteStep) * 60 * 1000;
    }
    slots.push(next);
    current = next;
  }
  return slots;
}

/**
 * Kiểm tra định dạng file video hợp lệ (từ queue.py).
 */
export function isValidVideoFile(file) {
  if (!file || !file.name || !file.size || file.size <= 0) return false;
  const dotIdx = file.name.lastIndexOf(".");
  if (dotIdx === -1) return false;
  const ext = file.name.slice(dotIdx).toLowerCase();
  return VIDEO_EXTENSIONS.includes(ext);
}

/**
 * So sánh tên tệp tự nhiên (natural sort: "1.mp4", "2.mp4", "10.mp4" hoặc "SP1", "SP2", "SP10")
 * Kế thừa từ autopost/scheduling/folder_batch.py.
 */
export function naturalCompare(a, b) {
  const ax = String(a || "").toLowerCase().match(/(\d+|\D+)/g) || [];
  const bx = String(b || "").toLowerCase().match(/(\d+|\D+)/g) || [];
  const len = Math.min(ax.length, bx.length);
  for (let i = 0; i < len; i++) {
    const ap = ax[i];
    const bp = bx[i];
    if (ap === bp) continue;
    const an = /^\d+$/.test(ap) ? Number(ap) : NaN;
    const bn = /^\d+$/.test(bp) ? Number(bp) : NaN;
    if (!Number.isNaN(an) && !Number.isNaN(bn)) {
      return an - bn;
    }
    return ap < bp ? -1 : 1;
  }
  return ax.length - bx.length;
}

/**
 * Định dạng kích thước tệp dễ đọc (MB / KB).
 */
export function formatBytes(bytes) {
  const n = Number(bytes || 0);
  if (n <= 0) return "0 B";
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  if (n < 1024 * 1024 * 1024) return `${(n / (1024 * 1024)).toFixed(1)} MB`;
  return `${(n / (1024 * 1024 * 1024)).toFixed(2)} GB`;
}

/**
 * Ghép Caption và Hashtag sạch sẽ không bị lặp khoảng trắng.
 */
export function buildFullCaption(caption = "", hashtags = "") {
  const c = String(caption || "").trim();
  const h = String(hashtags || "").trim();
  if (c && h) return `${c}\n${h}`;
  return c || h || "";
}
