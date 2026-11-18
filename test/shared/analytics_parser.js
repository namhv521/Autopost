/**
 * Bộ chuẩn hóa & phân tích dữ liệu TikTok Studio Analytics.
 * Chuyển đổi 1:1 từ autopost/platforms/analytics.py sang JavaScript thuần.
 */

const VIEW_LABEL = /^(?:video\s*views?|total\s*views?|views?|lượt\s*xem(?:\s*video)?|tổng\s*lượt\s*xem)$/i;
const LABEL_PREFIX = /^(?:video\s*views?|total\s*views?|views?|lượt\s*xem(?:\s*video)?|tổng\s*lượt\s*xem)\s*[:：\-–]?\s*(.*)$/i;
const NUMBER_CELL = /^(?<number>\d[\d\s.,]*)\s*(?<suffix>triệu|nghìn|ngàn|tr|k|m|b|n|t)?$/i;
const DATE_RE = /(?<date>\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}(?:[-/]\d{2,4})?|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+\d{1,2}(?:,\s*\d{4})?)/i;

const SCALES = {
  k: 1_000,
  n: 1_000,
  "nghìn": 1_000,
  "ngàn": 1_000,
  m: 1_000_000,
  tr: 1_000_000,
  "triệu": 1_000_000,
  b: 1_000_000_000,
  t: 1_000_000_000_000
};

const BAD_TITLES = new Set([
  "video", "videos", "title", "content", "post", "posts", "caption", "description",
  "views", "view", "video views", "date", "day", "likes", "comments", "shares",
  "bài viết", "nội dung", "tiêu đề", "lượt xem", "ngày", "video description"
]);

export function cleanText(value) {
  if (value == null) return "";
  return String(value).replace(/\u00a0/g, " ").replace(/\s+/g, " ").trim();
}

function toNumber(numberStr, suffix) {
  let num = String(numberStr || "").replace(/\s+/g, "");
  const seps = (num.match(/[.,]/g) || []).length;
  if (seps > 1) {
    const parts = num.split(/[.,]/);
    const last = parts[parts.length - 1];
    if (last.length === 3) {
      num = num.replace(/[.,]/g, "");
    } else {
      const head = parts.slice(0, -1).join("").replace(/[.,]/g, "");
      num = `${head}.${last}`;
    }
  } else if (seps === 1) {
    const sep = num.includes(",") ? "," : ".";
    const [left, right] = num.split(sep);
    if (right.length === 3) {
      num = left + right;
    } else {
      num = `${left}.${right}`;
    }
  }
  const parsed = Number(num);
  if (!Number.isFinite(parsed)) return null;
  const mult = suffix ? SCALES[suffix.toLowerCase()] || 1 : 1;
  return Math.round(parsed * mult);
}

export function parseNumber(value) {
  if (value == null) return null;
  let text = cleanText(value);
  if (!text || ["-", "–", "—"].includes(text) || text.includes("%")) return null;
  if (/\d\s*:\s*\d/.test(text) || /^\d{1,4}[-/]\d{1,2}[-/]\d{1,4}$/.test(text)) return null;
  text = text.replace(/\b(?:views?|video\s*views?|lượt\s*xem|lượt|xem)\b/gi, "").trim();
  const match = text.match(/(\d[\d\s.,]*)\s*(triệu|nghìn|ngàn|tr|k|m|b|n|t)?/i);
  if (!match) return null;
  const numberPart = match[1].trim().replace(/^[.,]+|[.,]+$/g, "");
  if (!numberPart) return null;
  return toNumber(numberPart, match[2] || "");
}

export function viewNumber(value) {
  if (value == null) return null;
  let text = cleanText(value);
  if (!text || text.includes("%")) return null;
  text = text.replace(/\b(?:views?|video\s*views?|total\s*views?|lượt\s*xem(?:\s*video)?)\b/gi, "").trim();
  const match = text.match(NUMBER_CELL);
  if (!match || !match.groups) return null;
  const numPart = match.groups.number.trim().replace(/^[.,]+|[.,]+$/g, "");
  return toNumber(numPart, match.groups.suffix || "");
}

export function formatInt(value) {
  if (value == null || !Number.isFinite(Number(value))) return "—";
  return Math.round(Number(value)).toString().replace(/\B(?=(\d{3})+(?!\d))/g, ".");
}

export function formatCompact(value) {
  if (value == null || !Number.isFinite(Number(value))) return "—";
  const number = Math.round(Number(value));
  const units = [
    [1_000_000_000_000, "T"],
    [1_000_000_000, "Tỷ"],
    [1_000_000, "Tr"],
    [1_000, "N"]
  ];
  for (const [size, label] of units) {
    if (number >= size) {
      const scaled = number / size;
      const text =
        scaled >= 100 || Number.isInteger(scaled)
          ? scaled.toFixed(0)
          : scaled.toFixed(1);
      return `${text.replace(".", ",")} ${label}`;
    }
  }
  return String(number);
}

export function normaliseDay(value) {
  let text = cleanText(value).replace(/^[•·\-–—\s]+|[•·\-–—\s]+$/g, "");
  text = text.replace(/^(?:mon|tue|wed|thu|fri|sat|sun)[a-z]*,?\s+/i, "");

  // YYYY-MM-DD hoặc YYYY/MM/DD
  let m = text.match(/^(\d{4})[-/](\d{1,2})[-/](\d{1,2})$/);
  if (m) {
    return `${m[1]}-${m[2].padStart(2, "0")}-${m[3].padStart(2, "0")}`;
  }
  // DD/MM/YYYY hoặc DD-MM-YYYY
  m = text.match(/^(\d{1,2})[-/](\d{1,2})[-/](\d{4})$/);
  if (m) {
    return `${m[3]}-${m[2].padStart(2, "0")}-${m[1].padStart(2, "0")}`;
  }
  // DD/MM hoặc MM/DD không năm
  m = text.match(/^(\d{1,2})[-/](\d{1,2})$/);
  if (m) {
    const year = new Date().getFullYear();
    const a = Number(m[1]);
    const b = Number(m[2]);
    if (a > 12) {
      return `${year}-${String(b).padStart(2, "0")}-${String(a).padStart(2, "0")}`;
    }
    return `${year}-${String(b).padStart(2, "0")}-${String(a).padStart(2, "0")}`;
  }
  // Month name (e.g. Nov 18, 2026 or Nov 18)
  const parsed = Date.parse(text.includes(",") ? text : `${text}, ${new Date().getFullYear()}`);
  if (!Number.isNaN(parsed)) {
    const d = new Date(parsed);
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  }
  return text;
}

export function parsePeriod(snapshot) {
  const lines = snapshot?.lines || [cleanText(snapshot?.text || "")];
  for (const raw of lines) {
    const text = cleanText(raw);
    if (/\b(?:last|past)\s+\d+\s+days?\b/i.test(text)) return text.slice(0, 60);
    if (/\b\d+\s+ngày(?:\s+qua|\s+gần đây)?\b/i.test(text)) return text.slice(0, 60);
  }
  return "";
}

function metricValue(line) {
  const text = cleanText(line).replace(/^[•·]+|[•·]+$/g, "");
  const match = text.match(LABEL_PREFIX);
  if (match && match[1]) {
    return viewNumber(match[1]) ?? parseNumber(match[1]);
  }
  return null;
}

export function parseTotalViews(snapshot) {
  const lines = (snapshot?.lines || []).map(cleanText).filter(Boolean);

  for (const line of lines) {
    const val = metricValue(line);
    if (val != null) return val;
  }

  for (let i = 0; i < lines.length; i++) {
    const stripped = lines[i].replace(/^[\s:：]+|[\s:：]+$/g, "");
    if (VIEW_LABEL.test(stripped)) {
      const candidates = [
        ...lines.slice(i + 1, i + 6),
        ...lines.slice(Math.max(0, i - 2), i)
      ];
      for (const cand of candidates) {
        if (VIEW_LABEL.test(cand.replace(/^[\s:：]+|[\s:：]+$/g, ""))) continue;
        const val = viewNumber(cand);
        if (val != null) return val;
      }
    }
  }

  for (const item of snapshot?.data_e2e || []) {
    const name = cleanText(item?.name || "").toLowerCase();
    if (
      name.includes("view") &&
      !["viewer", "per", "watch"].some((w) => name.includes(w))
    ) {
      const val = viewNumber(item?.text);
      if (val != null) return val;
    }
  }
  return null;
}

function viewColumn(headers) {
  for (let i = 0; i < headers.length; i++) {
    const text = cleanText(headers[i]).toLowerCase();
    if (["watch", "average", "avg", "full", "viewer", "per video", "profile", "engagement"].some((w) => text.includes(w))) {
      continue;
    }
    if (["views", "view", "video views", "view count", "lượt xem", "lượt xem video"].includes(text)) {
      return i;
    }
    if (text.includes("views") || text.includes("lượt xem")) {
      return i;
    }
  }
  return null;
}

function titleColumn(headers) {
  const valid = new Set([
    "video", "videos", "title", "content", "post", "caption", "description",
    "video title", "video description", "bài viết", "nội dung", "tiêu đề"
  ]);
  for (let i = 0; i < headers.length; i++) {
    if (valid.has(cleanText(headers[i]).toLowerCase())) return i;
  }
  return null;
}

function dateColumn(headers) {
  const valid = new Set([
    "date", "day", "posted", "posted on", "uploaded", "upload time",
    "publish time", "time", "ngày", "ngày đăng", "thời gian"
  ]);
  for (let i = 0; i < headers.length; i++) {
    if (valid.has(cleanText(headers[i]).toLowerCase())) return i;
  }
  return null;
}

function dailyFromText(raw) {
  const text = cleanText(raw);
  const match = text.match(DATE_RE);
  if (!match || !match.groups) return [];
  const tail = text.slice(match.index + match[0].length);
  const numMatch = tail.match(/(\d[\d\s.,]*)\s*(k|m|b|t|tr|triệu|nghìn|ngàn|n)?/i);
  if (!numMatch) return [];
  const value = parseNumber(`${numMatch[1]}${numMatch[2] || ""}`);
  if (value == null) return [];
  return [{ day: normaliseDay(match.groups.date), views: value }];
}

export function parseDaily(snapshot) {
  const days = new Map();
  for (const item of snapshot?.labelled || []) {
    for (const entry of dailyFromText(item)) {
      if (!days.has(entry.day)) days.set(entry.day, entry.views);
    }
  }

  const allTables = [...(snapshot?.tables || []), ...(snapshot?.grids || [])];
  for (const table of allTables) {
    const headers = (table?.headers || []).map((h) => cleanText(h).toLowerCase());
    const dIdx = dateColumn(headers);
    const vIdx = viewColumn(headers);
    if (dIdx == null || vIdx == null || dIdx === vIdx) continue;
    if (titleColumn(headers) != null) continue;
    for (const row of table?.rows || []) {
      if (Math.max(dIdx, vIdx) >= row.length) continue;
      const views = viewNumber(row[vIdx]);
      if (views == null) continue;
      const day = normaliseDay(row[dIdx]);
      if (day && !days.has(day)) days.set(day, views);
    }
  }

  const result = Array.from(days.entries())
    .filter(([, views]) => views > 0)
    .map(([day, views]) => ({ day, views }));

  if (result.every((r) => /^\d{4}-\d{2}-\d{2}$/.test(r.day))) {
    result.sort((a, b) => (a.day < b.day ? 1 : a.day > b.day ? -1 : 0));
  }
  return result;
}

export function parseVideos(snapshot) {
  const videos = new Map();
  const allTables = [...(snapshot?.tables || []), ...(snapshot?.grids || [])];

  for (const table of allTables) {
    const headers = (table?.headers || []).map(cleanText);
    const vIdx = viewColumn(headers);
    if (vIdx == null) continue;
    const tIdx = titleColumn(headers);
    const dIdx = dateColumn(headers);

    for (const rawRow of table?.rows || []) {
      const cells = rawRow.map(cleanText);
      if (!cells.length || cells.length <= vIdx) continue;
      let title = "";
      if (tIdx != null && tIdx < cells.length) {
        title = cells[tIdx];
      } else {
        title = cells.find((c) => c && viewNumber(c) == null && c.length > 5) || "";
      }
      const views = viewNumber(cells[vIdx]);
      if (!title || views == null || BAD_TITLES.has(title.toLowerCase())) continue;
      if (tIdx != null && tIdx === vIdx) continue;

      const published = dIdx != null && dIdx < cells.length ? normaliseDay(cells[dIdx]) : "";
      const key = `${title.toLowerCase()}|${published}`;
      const prev = videos.get(key);
      if (!prev || views > prev.views) {
        videos.set(key, { title, views, published });
      }
    }
  }

  return Array.from(videos.values()).sort((a, b) => b.views - a.views);
}

export function parseSnapshot(snapshot, includeTotal = true) {
  return {
    total_views: includeTotal ? parseTotalViews(snapshot) : null,
    period: parsePeriod(snapshot),
    daily: parseDaily(snapshot),
    videos: parseVideos(snapshot)
  };
}
