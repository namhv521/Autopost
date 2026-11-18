"""Read and normalise TikTok Studio analytics snapshots.

TikTok does not expose a public analytics API for creator accounts, so the app
reads the same numbers a creator sees in TikTok Studio. The parsing helpers here
are deliberately defensive: TikTok Studio changes its DOM often and localises
labels, so they work with visible text and table cells instead of a single
fragile CSS selector.
"""
import re
from datetime import datetime

VIEW_LABEL = re.compile(
    r"^(?:video\s*views?|total\s*views?|views?|lượt\s*xem(?:\s*video)?|tổng\s*lượt\s*xem)$",
    re.I,
)
VIEW_WORDS = re.compile(r"view|lượt|xem|watch", re.I)
DATE_VIEW = re.compile(
    r"(?P<date>\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}(?:[-/]\d{2,4})?|"
    r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+\d{1,2}(?:,\s*\d{4})?)"
    r"[^\d]{0,16}(?P<value>\d[\d\s.,]*)\s*(?P<suffix>[kmbt]|tr|triệu|nghìn|ngàn)?",
    re.I,
)


DATE_FORMATS = (
    "%Y-%m-%d", "%Y/%m/%d", "%d/%m/%Y", "%d-%m-%Y", "%m/%d/%Y", "%m-%d-%Y",
    "%d/%m/%y", "%d-%m-%y", "%Y%m%d", "%d/%m", "%d-%m", "%b %d, %Y", "%B %d, %Y",
    "%b %d", "%B %d", "%d %b", "%d %B",
)
NUMBER_CELL = re.compile(
    r"^(?P<number>\d[\d\s.,]*)\s*(?P<suffix>triệu|nghìn|ngàn|tr|k|m|b|n|t)?$",
    re.I,
)
SCALES = {
    "k": 1_000,
    "n": 1_000,
    "nghìn": 1_000,
    "ngàn": 1_000,
    "m": 1_000_000,
    "tr": 1_000_000,
    "triệu": 1_000_000,
    "b": 1_000_000_000,
    "t": 1_000_000_000_000,
}


def clean(value):
    """Collapse whitespace and make a value safe for label matching."""
    if value is None:
        return ""
    return re.sub(r"\s+", " ", str(value).replace("\u00a0", " ")).strip()


def _to_number(number, suffix):
    separators = number.count(",") + number.count(".")
    if separators > 1:
        parts = re.split(r"[.,]", number)
        last = parts[-1]
        if len(last) == 3:
            number = re.sub(r"[.,]", "", number)
        else:
            head = re.sub(r"[.,]", "", "".join(parts[:-1]))
            number = head + "." + last
    elif separators == 1:
        separator = "," if "," in number else "."
        left, right = number.split(separator)
        if len(right) == 3:
            number = left + right
        else:
            number = left + "." + right
    try:
        value = float(number)
    except ValueError:
        return None
    if suffix:
        value *= SCALES.get(suffix.lower(), 1)
    return int(round(value))


def parse_number(value):
    """Return an integer from text such as ``1,234``, ``1.2K`` or ``3 Tr``."""
    if value is None:
        return None
    text = clean(value)
    if not text or text in {"-", "–", "—"} or "%" in text:
        return None
    if re.search(r"\d\s*:\s*\d", text) or re.fullmatch(r"\d{1,4}[-/]\d{1,2}[-/]\d{1,4}", text):
        return None
    text = re.sub(r"(?i)\b(?:views?|video\s*views?|lượt\s*xem|lượt|xem)\b", "", text).strip()
    match = re.search(r"(\d[\d\s.,]*)\s*(triệu|nghìn|ngàn|tr|k|m|b|n|t)?", text, re.I)
    if match is None:
        return None
    number = match.group(1).strip().strip(".,")
    suffix = match.group(2) or ""
    if not number:
        return None
    return _to_number(number, suffix)


def view_number(value):
    """Strictly parse a number shown in a views cell or stat card."""
    if value is None:
        return None
    text = clean(value)
    if not text or "%" in text:
        return None
    text = re.sub(r"(?i)\b(?:views?|video\s*views?|total\s*views?|lượt\s*xem(?:\s*video)?)\b", "", text).strip()
    match = NUMBER_CELL.fullmatch(text)
    if match is None:
        return None
    return _to_number(match.group("number").strip().strip(".,"), match.group("suffix") or "")


def format_int(value):
    """Format a count with dots as thousands separators (vi-VN)."""
    if value is None:
        return "—"
    return f"{int(value):,}".replace(",", ".")


def format_compact(value):
    """Format a count compactly, e.g. ``12,4 N`` or ``1,2 Tr``."""
    if value is None:
        return "—"
    number = int(value)
    for size, label in ((1_000_000_000_000, "T"), (1_000_000_000, "Tỷ"),
                        (1_000_000, "Tr"), (1_000, "N")):
        if number >= size:
            scaled = number / size
            text = f"{scaled:.0f}" if scaled >= 100 or scaled.is_integer() else f"{scaled:.1f}"
            return text.replace(".", ",") + " " + label
    return str(number)


def normalise_day(value):
    """Return an ISO date when possible; otherwise keep the visible label."""
    text = clean(value).strip("•·-–— ")
    text = re.sub(r"^(?:mon|tue|wed|thu|fri|sat|sun)[a-z]*,?\s+", "", text, flags=re.I)
    for fmt in DATE_FORMATS:
        try:
            parsed = datetime.strptime(text, fmt)
        except ValueError:
            continue
        if "%Y" not in fmt and "%y" not in fmt:
            parsed = parsed.replace(year=datetime.now().year)
        return parsed.strftime("%Y-%m-%d")
    return text


def parse_period(snapshot):
    """Find the date-range label shown by TikTok Studio."""
    lines = snapshot.get("lines") or [clean(snapshot.get("text", ""))]
    for line in lines:
        text = clean(line)
        if re.search(r"(?i)\b(?:last|past)\s+\d+\s+days?\b", text):
            return text[:60]
        if re.search(r"(?i)\b\d+\s+ngày(?:\s+qua|\s+gần đây)?\b", text):
            return text[:60]
    return ""


LABEL_PREFIX = re.compile(
    r"^(?:video\s*views?|total\s*views?|views?|lượt\s*xem(?:\s*video)?|tổng\s*lượt\s*xem)"
    r"\s*[:：\-–]?\s*(.*)$",
    re.I,
)


def _metric_value(line):
    text = clean(line).strip("•·")
    match = LABEL_PREFIX.match(text)
    if match and match.group(1):
        return view_number(match.group(1)) or parse_number(match.group(1))
    return None


def parse_total_views(snapshot):
    """Return the overview 'Video views' value, or ``None`` if not visible."""
    lines = [clean(line) for line in (snapshot.get("lines") or []) if clean(line)]

    for line in lines:
        value = _metric_value(line)
        if value is not None:
            return value

    for index, line in enumerate(lines):
        if VIEW_LABEL.fullmatch(line.strip(" :：").strip()):
            candidates = lines[index + 1:index + 6] + lines[max(0, index - 2):index]
            for candidate in candidates:
                if VIEW_LABEL.fullmatch(candidate.strip(" :：").strip()):
                    continue
                value = view_number(candidate)
                if value is not None:
                    return value

    for item in snapshot.get("metrics") or []:
        label = clean(item.get("label", "")).lower()
        if "view" in label or "lượt" in label:
            value = view_number(item.get("value")) or view_number(item.get("text"))
            if value is not None:
                return value

    for item in snapshot.get("data_e2e") or []:
        name = clean(item.get("name", "")).lower()
        if "view" in name and not any(word in name for word in ("viewer", "per", "watch")):
            value = view_number(item.get("text"))
            if value is not None:
                return value
    return None


DATE_RE = re.compile(
    r"(?P<date>\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}(?:[-/]\d{2,4})?|"
    r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+\d{1,2}(?:,\s*\d{4})?)",
    re.I,
)


def _daily_from_text(text):
    text = clean(text)
    match = DATE_RE.search(text)
    if not match:
        return []
    tail = text[match.end():]
    numbers = re.findall(r"(\d[\d\s.,]*)\s*(k|m|b|t|tr|triệu|nghìn|ngàn|n)?", tail, re.I)
    if not numbers:
        return []
    value = parse_number(numbers[0][0] + numbers[0][1])
    if value is None:
        return []
    return [{"day": normalise_day(match.group("date")), "views": value}]


def _normalise_text(value):
    return clean(value).lower()


def _view_column(headers):
    for index, header in enumerate(headers):
        text = _normalise_text(header)
        if any(word in text for word in ("watch", "average", "avg", "full", "viewer",
                                         "per video", "profile", "engagement")):
            continue
        if text in {"views", "view", "video views", "view count", "lượt xem", "lượt xem video"}:
            return index
        if "views" in text or "lượt xem" in text:
            return index
    return None


def _title_column(headers):
    for index, header in enumerate(headers):
        text = _normalise_text(header)
        if text in {"video", "videos", "title", "content", "post", "caption", "description",
                    "video title", "video description", "bài viết", "nội dung", "tiêu đề"}:
            return index
    return None


def _date_column(headers):
    for index, header in enumerate(headers):
        text = _normalise_text(header)
        if text in {"date", "day", "posted", "posted on", "uploaded", "upload time",
                    "publish time", "time", "ngày", "ngày đăng", "thời gian"}:
            return index
    return None


def parse_daily(snapshot):
    """Read the daily chart/tooltip rows as ``[{'day', 'views'}, ...]``."""
    days = {}
    for item in snapshot.get("labelled") or []:
        for entry in _daily_from_text(item):
            days.setdefault(entry["day"], entry["views"])

    for table in snapshot.get("tables") or []:
        headers = [_normalise_text(header) for header in table.get("headers") or []]
        date_index = _date_column(headers)
        view_index = _view_column(headers)
        if date_index is None or view_index is None or view_index == date_index:
            continue
        if _title_column(headers) is not None:
            continue
        for row in table.get("rows") or []:
            if max(date_index, view_index) >= len(row):
                continue
            views = view_number(row[view_index])
            if views is None:
                continue
            day = normalise_day(row[date_index])
            if day:
                days.setdefault(day, views)

    result = [{"day": day, "views": views} for day, views in days.items() if views]
    if all(re.fullmatch(r"\d{4}-\d{2}-\d{2}", item["day"]) for item in result):
        result.sort(key=lambda item: item["day"], reverse=True)
    return result


BAD_TITLES = {
    "video", "videos", "title", "content", "post", "posts", "caption", "description",
    "views", "view", "video views", "date", "day", "likes", "comments", "shares",
    "bài viết", "nội dung", "tiêu đề", "lượt xem", "ngày", "video description",
}


def parse_videos(snapshot):
    """Read per-video rows from visible TikTok Studio content tables."""
    videos = {}
    for table in snapshot.get("tables") or []:
        headers = [clean(header) for header in table.get("headers") or []]
        view_index = _view_column(headers)
        if view_index is None:
            continue
        title_index = _title_column(headers)
        date_index = _date_column(headers)
        for row in table.get("rows") or []:
            cells = [clean(cell) for cell in row]
            if not cells or len(cells) <= view_index:
                continue
            if title_index is not None and title_index < len(cells):
                title = cells[title_index]
            else:
                title = next((cell for cell in cells
                              if cell and not view_number(cell) and len(cell) > 5), "")
            views = view_number(cells[view_index])
            if not title or views is None or _normalise_text(title) in BAD_TITLES:
                continue
            if title_index is not None and title_index == view_index:
                continue
            published = normalise_day(cells[date_index]) if date_index is not None and date_index < len(cells) else ""
            key = (title.lower(), published)
            previous = videos.get(key)
            if previous is None or views > previous["views"]:
                videos[key] = {"title": title, "views": views, "published": published}
    result = sorted(videos.values(), key=lambda item: item["views"], reverse=True)
    return [{"title": item["title"], "views": item["views"], "published": item["published"]}
            for item in result]


def parse_snapshot(snapshot, include_total=True):
    """Normalise one page snapshot produced by :data:`SNAPSHOT_JS`."""
    return {
        "total_views": parse_total_views(snapshot) if include_total else None,
        "period": parse_period(snapshot),
        "daily": parse_daily(snapshot),
        "videos": parse_videos(snapshot),
    }

SNAPSHOT_JS = r"""
var __clean = function (value) {
  return String(value == null ? "" : value).replace(/\s+/g, " ").trim();
};
var __unique = function (items) {
  return Array.from(new Set(items.map(__clean).filter(Boolean)));
};
var __readRows = function (rows) {
  return rows.map(function (row) {
    return Array.from(row.querySelectorAll("th, td, [role='columnheader'], [role='gridcell'], [role='cell']")).map(function (cell) {
      return __clean(cell.innerText || cell.textContent);
    });
  }).filter(function (row) { return row.some(Boolean); });
};
var tables = Array.from(document.querySelectorAll("table")).map(function (table) {
  var rows = __readRows(Array.from(table.querySelectorAll("tr")));
  return { headers: rows.length ? rows[0] : [], rows: rows.slice(1) };
});
var grids = Array.from(document.querySelectorAll("[role='grid'], [role='table']")).map(function (grid) {
  var rows = __readRows(Array.from(grid.querySelectorAll("[role='row']")));
  return { headers: rows.length ? rows[0] : [], rows: rows.slice(1) };
});
var labelled = __unique(Array.from(document.querySelectorAll("[aria-label], [title]")).map(function (el) {
  return (el.getAttribute("aria-label") || "") + " | " + (el.getAttribute("title") || "");
})).filter(function (text) {
  return /\d/.test(text) && /view|lượt|xem|jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec/i.test(text);
}).slice(0, 2000);
var dataE2e = Array.from(document.querySelectorAll("[data-e2e]")).map(function (el) {
  return { name: el.getAttribute("data-e2e") || "", text: __clean(el.innerText || el.textContent).slice(0, 200) };
}).filter(function (item) { return /\d/.test(item.text) && item.text.length < 120; }).slice(0, 1200);
var bodyText = (document.body && (document.body.innerText || document.body.textContent)) || "";
return {
  url: location.href,
  title: document.title,
  text: __clean(bodyText).slice(0, 80000),
  lines: bodyText.split(/\n+/).map(__clean).filter(Boolean).slice(0, 2500),
  tables: tables,
  grids: grids,
  labelled: labelled,
  data_e2e: dataE2e
};
"""


CLICK_TEXT_JS = r"""
var wanted = (arguments[0] || []).map(function (label) { return label.toLowerCase().trim(); });
var norm = function (value) { return String(value == null ? "" : value).toLowerCase().replace(/\s+/g, " ").trim(); };
var nodes = Array.from(document.querySelectorAll("button, a, [role='tab'], [role='button'], [role='menuitem'], div, span"));
for (var i = 0; i < nodes.length; i++) {
  var node = nodes[i];
  var text = norm(node.innerText || node.textContent);
  if (!text || text.length > 48) continue;
  if (wanted.indexOf(text) !== -1) {
    var target = node.closest("button, a, [role='tab'], [role='button'], [role='menuitem']") || node;
    target.click();
    return text;
  }
}
return "";
"""

