"""Account reader for AutoregTik's accounts_tracker.xlsx, CSV, and TSV formats + Autopost Excel tracker.

Extracts directly from columns:
  - "Email" -> login email
  - "Mật khẩu TikTok" -> login password
  - "Dòng reg.txt (đầy đủ)" -> full Hotmail OAuth line (leading '1. ', '2. ' stripped) for socialautopro Server V2 6-digit OTP
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from datetime import datetime
import io
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
import threading

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter


AUTOREGTIK_DEFAULT_EXCEL = Path(r"C:\Su\tools\AutoregTik\data\accounts_tracker.xlsx")
DEFAULT_CLONED_EXCEL_REL = Path("input_accounts") / "accounts_tracker.xlsx"

EMAIL_RE = re.compile(
    r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)+"
)
_LEADING_ROW_NUMBER = re.compile(r"^(?:[0-9]+\.[ \t]+|[0-9]+\)[ \t]*|[0-9]+[ \t]+)")

INVALID_REG_RESULTS = {"đăng ký lỗi", "thất bại", "lỗi", "failed", "chưa xong"}
INVALID_LIVE_STATUSES = {"đã die", "đăng ký lỗi", "dead", "banned"}


def clone_excel_from_autoregtik(
    workspace_dir: Path | str,
    source_excel: Path | str = AUTOREGTIK_DEFAULT_EXCEL,
) -> Path:
    """Clone C:\\Su\\tools\\AutoregTik\\data\\accounts_tracker.xlsx into <workspace>/input_accounts/accounts_tracker.xlsx."""
    src = Path(source_excel)
    if not src.is_file():
        raise FileNotFoundError(f"Không tìm thấy file Excel gốc tại: {src}")
    dest = Path(workspace_dir).resolve() / DEFAULT_CLONED_EXCEL_REL
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dest)
    return dest


def strip_leading_row_number(text: str) -> str:
    """Remove optional leading row index like '1. ' or '2. ' while preserving exact OAuth token casing."""
    return _LEADING_ROW_NUMBER.sub("", (text or "").strip())


def looks_like_hotmail_oauth_line(candidate: str) -> bool:
    """Return True if string matches 'email|pass|refresh_token|client_id' from column 'Dòng reg.txt (đầy đủ)'."""
    cleaned = strip_leading_row_number(candidate)
    if "|" not in cleaned:
        return False
    parts = cleaned.split("|")
    if len(parts) < 3:
        return False
    first_email = parts[0].strip()
    return bool(EMAIL_RE.fullmatch(first_email))


@dataclass(frozen=True)
class TikTokAccountInput:
    """Parsed TikTok account with Email, TikTok Password, and full 'Dòng reg.txt (đầy đủ)' OAuth string."""

    email: str
    password: str = field(repr=False)
    username: str = ""
    channel_url: str = ""
    birthday: str = ""
    reg_result: str = ""
    live_status: str = ""
    hotmail_oauth_line: str = field(default="", repr=False)
    raw_line: str = field(default="", repr=False)

    @property
    def clean_oauth_line(self) -> str:
        """Full 'Dòng reg.txt (đầy đủ)' value without leading '1. ' / '2. ' index, ready for Server V2."""
        return strip_leading_row_number(self.hotmail_oauth_line)

    @property
    def clean_handle(self) -> str:
        handle = (self.username or "").strip().lstrip("@").strip("/")
        return f"@{handle}" if handle else ""

    @property
    def profile_url(self) -> str:
        if self.channel_url and "tiktok.com/@" in self.channel_url:
            return self.channel_url.strip()
        if self.clean_handle:
            return f"https://www.tiktok.com/{self.clean_handle}"
        return "https://www.tiktok.com/"

    def to_tsv_line(self) -> str:
        if self.raw_line and "\t" in self.raw_line:
            return self.raw_line
        return "\t".join(
            [
                "",
                self.email,
                self.password,
                self.clean_handle,
                self.channel_url,
                self.birthday,
                "",
                "",
                self.reg_result or "Thành công",
                self.live_status or "Mới tạo (Live)",
                "",
                "",
                self.clean_oauth_line,
                "",
                "",
            ]
        )


def _normalize_header_map(header_cells: list[str]) -> dict[str, int]:
    """Map semantic fields to column indices from Vietnamese/English header row."""
    mapping: dict[str, int] = {}
    for idx, raw_name in enumerate(header_cells):
        low = (raw_name or "").strip().lower()
        if not low:
            continue
        if low == "email":
            mapping["email"] = idx
        elif "mật khẩu" in low or low in ("password", "tiktok_password"):
            mapping["password"] = idx
        elif "dòng reg.txt" in low or "reg.txt" in low or "oauth" in low:
            mapping["reg_line"] = idx
        elif low == "username":
            mapping["username"] = idx
        elif "link kênh" in low or "channel" in low:
            mapping["channel_url"] = idx
        elif "ngày sinh" in low or "birthday" in low:
            mapping["birthday"] = idx
        elif "kết quả đăng ký" in low or "reg_result" in low:
            mapping["reg_result"] = idx
        elif "trạng thái sống" in low or "live_status" in low:
            mapping["live_status"] = idx
    return mapping


def _parse_structured_cells(
    cells: list[str],
    line_number: int,
    header_map: dict[str, int] | None = None,
    raw_line: str = "",
) -> tuple[TikTokAccountInput | None, str]:
    """Parse a 15-column row (from .xlsx, .csv, or .tsv) using header mapping or standard column positions."""
    cols = [str(c or "").strip() for c in cells]
    if not any(cols):
        return None, "Dòng trống"

    joined_head = " ".join(cols[:4]).lower()
    if "thời gian tạo" in joined_head or (cols[0].lower() == "email" and "mật khẩu" in joined_head):
        return None, "Dòng tiêu đề bảng"

    idx_email = (header_map or {}).get("email", 1)
    idx_pwd = (header_map or {}).get("password", 2)
    idx_user = (header_map or {}).get("username", 3)
    idx_link = (header_map or {}).get("channel_url", 4)
    idx_bday = (header_map or {}).get("birthday", 5)
    idx_reg_res = (header_map or {}).get("reg_result", 8)
    idx_live = (header_map or {}).get("live_status", 9)
    idx_reg_line = (header_map or {}).get("reg_line", 12)

    def _cell(i: int) -> str:
        return cols[i] if 0 <= i < len(cols) else ""

    email_candidate = _cell(idx_email).lower()
    if EMAIL_RE.fullmatch(email_candidate):
        email = email_candidate
        password = _cell(idx_pwd)
        username = _cell(idx_user)
        channel_url = _cell(idx_link)
        birthday = _cell(idx_bday)
        reg_result = _cell(idx_reg_res)
        live_status = _cell(idx_live)

        if not password:
            return None, f"Dòng {line_number} ({email}): thiếu Mật khẩu TikTok"
        if reg_result and reg_result.lower() in INVALID_REG_RESULTS:
            return None, f"Dòng {line_number} ({email}): Kết quả đăng ký = '{reg_result}' (bỏ qua)"
        if live_status and live_status.lower() in INVALID_LIVE_STATUSES:
            return None, f"Dòng {line_number} ({email}): Trạng thái = '{live_status}' (bỏ qua)"

        oauth_raw = _cell(idx_reg_line)
        oauth_line = ""
        if oauth_raw and looks_like_hotmail_oauth_line(oauth_raw):
            oauth_line = strip_leading_row_number(oauth_raw)
        else:
            for col in cols:
                if looks_like_hotmail_oauth_line(col):
                    oauth_line = strip_leading_row_number(col)
                    break

        return (
            TikTokAccountInput(
                email=email,
                password=password,
                username=username,
                channel_url=channel_url,
                birthday=birthday,
                reg_result=reg_result or "Thành công",
                live_status=live_status or "Mới tạo (Live)",
                hotmail_oauth_line=oauth_line,
                raw_line=raw_line or "\t".join(cols),
            ),
            "",
        )

    # Compact 2-3 column row: email, password [, oauth_line]
    first_clean = strip_leading_row_number(cols[0]).lower()
    if len(cols) >= 2 and EMAIL_RE.fullmatch(first_clean):
        password = cols[1]
        if not password:
            return None, f"Dòng {line_number} ({first_clean}): thiếu mật khẩu"
        oauth_line = ""
        for col in cols[2:]:
            if looks_like_hotmail_oauth_line(col):
                oauth_line = strip_leading_row_number(col)
                break
        return (
            TikTokAccountInput(
                email=first_clean,
                password=password,
                hotmail_oauth_line=oauth_line,
                raw_line=raw_line or "\t".join(cols),
            ),
            "",
        )

    return None, f"Dòng {line_number}: không nhận diện được cột Email hợp lệ"


def parse_account_row(line: str, line_number: int = 1) -> tuple[TikTokAccountInput | None, str]:
    """Parse a single TSV, CSV, or pipe-delimited line."""
    raw = (line or "").rstrip("\r\n")
    if not raw.strip():
        return None, "Dòng trống"

    if "\t" in raw:
        return _parse_structured_cells(raw.split("\t"), line_number, raw_line=raw)

    if "," in raw:
        try:
            parsed_rows = list(csv.reader([raw]))
            if parsed_rows and len(parsed_rows[0]) >= 3:
                return _parse_structured_cells(parsed_rows[0], line_number, raw_line="\t".join(parsed_rows[0]))
        except csv.Error:
            pass

    cleaned_row = strip_leading_row_number(raw)
    if "|" in cleaned_row:
        parts = cleaned_row.split("|")
        first_email = parts[0].strip().lower()
        if EMAIL_RE.fullmatch(first_email) and len(parts) >= 2:
            raw_pwd = parts[1].strip()
            if not raw_pwd:
                return None, f"Dòng {line_number} ({first_email}): thiếu mật khẩu"
            if len(parts) >= 4 and (parts[2].startswith("M.") or len(parts[2]) > 40):
                tt_pwd = raw_pwd if raw_pwd.endswith("@123") else f"{raw_pwd}@123"
                return (
                    TikTokAccountInput(
                        email=first_email,
                        password=tt_pwd,
                        hotmail_oauth_line=cleaned_row,
                        raw_line=raw,
                    ),
                    "",
                )
            username = parts[2].strip() if len(parts) > 2 and not looks_like_hotmail_oauth_line("|".join(parts[2:])) else ""
            oauth_rest = "|".join(parts[2:]).strip() if len(parts) > 2 else ""
            oauth_line = oauth_rest if looks_like_hotmail_oauth_line(oauth_rest) else ""
            return (
                TikTokAccountInput(
                    email=first_email,
                    password=raw_pwd,
                    username=username,
                    hotmail_oauth_line=oauth_line,
                    raw_line=raw,
                ),
                "",
            )

    return None, f"Dòng {line_number}: sai định dạng tài khoản"


def parse_accounts_text(text: str) -> tuple[list[TikTokAccountInput], list[str]]:
    """Parse multiline TSV / CSV / pipe text and return (valid_accounts, skipped_reasons)."""
    content = (text or "").strip()
    if not content:
        return [], []

    first_non_comment = next(
        (ln for ln in content.splitlines() if ln.strip() and not ln.lstrip().startswith("#")),
        "",
    )

    # If the block is comma-separated CSV (e.g. exported/copied CSV with quoted fields), parse via csv.reader
    if "\t" not in first_non_comment and first_non_comment.count(",") >= 4:
        valid_csv: list[TikTokAccountInput] = []
        skipped_csv: list[str] = []
        seen_csv: set[str] = set()
        header_map: dict[str, int] | None = None
        filtered_lines = [ln for ln in content.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
        reader = csv.reader(io.StringIO("\n".join(filtered_lines)))
        for idx, row in enumerate(reader, start=1):
            if not any(c.strip() for c in row):
                continue
            if idx == 1:
                candidate_map = _normalize_header_map(row)
                if "email" in candidate_map and "password" in candidate_map:
                    header_map = candidate_map
                    continue
            acc, reason = _parse_structured_cells(row, idx, header_map=header_map, raw_line="\t".join(row))
            if acc is None:
                if reason and reason != "Dòng tiêu đề bảng":
                    skipped_csv.append(reason)
                continue
            if acc.email in seen_csv:
                skipped_csv.append(f"Dòng {idx} ({acc.email}): trùng email đã có ở trên")
                continue
            seen_csv.add(acc.email)
            valid_csv.append(acc)
        return valid_csv, skipped_csv

    valid: list[TikTokAccountInput] = []
    skipped: list[str] = []
    seen: set[str] = set()
    header_map = None

    for idx, line in enumerate(content.splitlines(), 1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if "\t" in line and idx == 1:
            candidate_map = _normalize_header_map(line.split("\t"))
            if "email" in candidate_map and "password" in candidate_map:
                header_map = candidate_map
                continue
        if "\t" in line and header_map is not None:
            acc, reason = _parse_structured_cells(line.split("\t"), idx, header_map=header_map, raw_line=line.rstrip("\r\n"))
        else:
            acc, reason = parse_account_row(line, idx)
        if acc is None:
            if reason and reason != "Dòng tiêu đề bảng":
                skipped.append(reason)
            continue
        if acc.email in seen:
            skipped.append(f"Dòng {idx} ({acc.email}): trùng email đã có ở trên")
            continue
        seen.add(acc.email)
        valid.append(acc)
    return valid, skipped


def read_accounts_from_excel(excel_path: Path | str) -> tuple[list[TikTokAccountInput], list[str]]:
    """Read Email, Mật khẩu TikTok, and 'Dòng reg.txt (đầy đủ)' directly from accounts_tracker.xlsx."""
    wb = openpyxl.load_workbook(Path(excel_path), read_only=True, data_only=True)
    try:
        sheet = wb.active
        valid: list[TikTokAccountInput] = []
        skipped: list[str] = []
        seen: set[str] = set()
        header_map: dict[str, int] | None = None

        for row_idx, row in enumerate(sheet.iter_rows(values_only=True), start=1):
            cells = [
                "" if val is None else str(val).replace("\t", " ").replace("\r", " ").replace("\n", " ").strip()
                for val in row
            ]
            if not any(cells):
                continue
            if header_map is None:
                candidate_map = _normalize_header_map(cells)
                if "email" in candidate_map and "password" in candidate_map:
                    header_map = candidate_map
                    continue
            acc, reason = _parse_structured_cells(
                cells,
                row_idx,
                header_map=header_map,
                raw_line="\t".join(cells),
            )
            if acc is None:
                if reason and reason != "Dòng tiêu đề bảng":
                    skipped.append(reason)
                continue
            if acc.email in seen:
                skipped.append(f"Dòng Excel {row_idx} ({acc.email}): trùng email")
                continue
            seen.add(acc.email)
            valid.append(acc)
        return valid, skipped
    finally:
        wb.close()


def read_accounts_file(path: Path | str) -> tuple[list[TikTokAccountInput], list[str]]:
    path = Path(path)
    if not path.exists():
        return [], [f"Không tìm thấy tệp tài khoản: {path}"]
    if path.suffix.lower() in (".xlsx", ".xlsm"):
        return read_accounts_from_excel(path)
    return parse_accounts_text(path.read_text(encoding="utf-8-sig"))


# ==============================================================================
# AUTOPOST TRACKER (JSON + EXCEL .XLSX)
# ==============================================================================

DEFAULT_RECORD_TEMPLATE: dict[str, object] = {
    "updated_at": "",
    "email": "",
    "username": "",
    "password": "",
    "reg_line": "",
    "last_login_at": "",
    "last_scheduled_count": 0,
    "last_scheduled_date": "",
    "followers_count": None,
    "likes_count": None,
    "display_name": "",
    "bio": "",
    "avatar": "",
    "proxy": "",
    "shardx_profile_id": "",
    "otp_code": "",
    "scheduled_count": 0,
    "schedule_summary": "",
    "status": "Chờ chạy",
    "stage": "",
    "note": "",
    "completed_stage": "",
}

REPORT_HEADERS = (
    "Email",
    "Username",
    "Mật khẩu",
    "Full dòng (reg.txt)",
    "Lần đăng nhập cuối",
    "Số video lên lịch lần cuối",
    "Ngày cuối cùng lên lịch",
    "Tổng số Follow hiện tại",
    "Tổng số Tym hiện tại",
    "Trạng thái",
)
REPORT_WIDTHS = (32, 22, 20, 56, 22, 24, 22, 22, 22, 18)

TRACKER_HEADERS = (
    "Thời gian cập nhật",
    "Email",
    "Username",
    "Mật khẩu",
    "Full dòng (reg.txt)",
    "Lần đăng nhập cuối",
    "Số video lên lịch lần cuối",
    "Ngày cuối cùng lên lịch",
    "Tổng số Follow hiện tại",
    "Tổng số Tym hiện tại",
    "Tên hiển thị mới",
    "Tiểu sử mới",
    "Ảnh đại diện",
    "Proxy / IP thoát",
    "ShardX Profile ID",
    "Mã OTP Login",
    "Số video đã hẹn lịch",
    "Khung giờ hẹn",
    "Trạng thái",
    "Giai đoạn cuối",
    "Ghi chú chi tiết",
    "Hoàn thành đến",
)
TRACKER_WIDTHS = (20, 32, 22, 20, 52, 22, 24, 22, 22, 22, 24, 34, 24, 28, 20, 14, 20, 32, 18, 26, 52, 30)

HEADER_FILL = PatternFill(start_color="0F766E", end_color="0F766E", fill_type="solid")
HEADER_FONT = Font(color="FFFFFF", bold=True, name="Segoe UI", size=10)
OK_FILL = PatternFill(start_color="DCFCE7", end_color="DCFCE7", fill_type="solid")
OK_FONT = Font(color="166534", bold=True, name="Segoe UI", size=10)
ERR_FILL = PatternFill(start_color="FEE2E2", end_color="FEE2E2", fill_type="solid")
ERR_FONT = Font(color="991B1B", bold=True, name="Segoe UI", size=10)
RUN_FILL = PatternFill(start_color="FEF9C3", end_color="FEF9C3", fill_type="solid")
RUN_FONT = Font(color="854D0E", bold=True, name="Segoe UI", size=10)
BODY_FONT = Font(name="Segoe UI", size=10)


class AutopostTracker:
    """Thread-safe JSON + Excel (.xlsx) tracker and report for Autopost ShardX runs."""

    def __init__(
        self,
        data_dir: Path,
        excel_path: Path | None = None,
        report_excel_path: Path | None = None,
    ):
        self.data_dir = Path(data_dir)
        self.json_path = self.data_dir / "autopost_records.json"
        self.excel_path = Path(excel_path) if excel_path is not None else (self.data_dir / "autopost_tracker.xlsx")
        self.report_excel_path = (
            Path(report_excel_path)
            if report_excel_path is not None
            else (self.data_dir / "autopost_report.xlsx")
        )
        self.records: dict[str, dict] = {}
        self._lock = threading.RLock()
        self._load()

    def _load(self) -> None:
        if not self.json_path.exists():
            return
        try:
            raw = json.loads(self.json_path.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                for item in raw:
                    if isinstance(item, dict) and isinstance(item.get("email"), str):
                        merged = dict(DEFAULT_RECORD_TEMPLATE)
                        merged.update(item)
                        key = item["email"].strip().lower()
                        merged["email"] = key
                        self.records[key] = merged
        except Exception:
            pass

    def all_records(self) -> list[dict]:
        with self._lock:
            return [dict(v) for v in self.records.values()]

    def get(self, email: str) -> dict | None:
        with self._lock:
            item = self.records.get((email or "").strip().lower())
            return dict(item) if item is not None else None

    def is_completed(self, email: str) -> bool:
        rec = self.get(email)
        if not rec:
            return False
        low_st = str(rec.get("status") or "").strip().lower()
        return "hoàn tất" in low_st or "thành công" in low_st

    def is_failed(self, email: str) -> bool:
        rec = self.get(email)
        if not rec:
            return False
        low_st = str(rec.get("status") or "").strip().lower()
        return "lỗi" in low_st or "thất bại" in low_st

    def filter_runnable_accounts(
        self, accounts: list[TikTokAccountInput]
    ) -> tuple[list[TikTokAccountInput], list[TikTokAccountInput], list[TikTokAccountInput]]:
        """So sánh danh sách tài khoản với lịch sử chạy:
        - Tài khoản đã Hoàn tất -> bỏ qua (không chạy lại).
        - Tài khoản đang Lỗi -> tạm bỏ qua cho tới khi người dùng xóa khỏi bảng kết quả để chạy lại.
        - Tài khoản chưa chạy (hoặc bị ngắt giữa chừng) -> đưa vào danh sách chạy.
        """
        runnable: list[TikTokAccountInput] = []
        skipped_completed: list[TikTokAccountInput] = []
        skipped_failed: list[TikTokAccountInput] = []
        with self._lock:
            for acc in accounts:
                if self.is_completed(acc.email):
                    skipped_completed.append(acc)
                elif self.is_failed(acc.email):
                    skipped_failed.append(acc)
                else:
                    runnable.append(acc)
        return runnable, skipped_completed, skipped_failed

    def delete_records(self, emails) -> tuple[int, bool]:
        """Xóa các tài khoản khỏi JSON, Tracker Excel và Report Excel để có thể chạy lại."""
        with self._lock:
            deleted = 0
            for raw_email in emails:
                key = str(raw_email or "").strip().lower()
                if key and key in self.records:
                    del self.records[key]
                    deleted += 1
            if deleted == 0:
                return 0, True
            self._save_json()
            excel_ok = self._export_excel()
            report_ok = self._export_report_excel()
            return deleted, bool(excel_ok and report_ok)

    def delete_failed_records(self) -> tuple[int, bool]:
        """Xóa toàn bộ các tài khoản đang có trạng thái Lỗi / Thất bại."""
        with self._lock:
            failed_keys = [k for k in list(self.records.keys()) if self.is_failed(k)]
        return self.delete_records(failed_keys)

    def upsert(self, email: str, **fields) -> tuple[dict, bool]:
        with self._lock:
            key = email.strip().lower()
            cur = dict(DEFAULT_RECORD_TEMPLATE)
            if key in self.records:
                cur.update(self.records[key])
            cur["email"] = key
            cur["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            for k, v in fields.items():
                if v is not None and k in DEFAULT_RECORD_TEMPLATE:
                    cur[k] = v
            self.records[key] = cur
            self._save_json()
            excel_ok = self._export_excel()
            report_ok = self._export_report_excel()
            return dict(cur), bool(excel_ok and report_ok)

    def export_report(self) -> bool:
        with self._lock:
            return self._export_report_excel()

    def _save_json(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        temp_path = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=self.data_dir, prefix=".ap-rec-", suffix=".tmp", delete=False
            ) as handle:
                temp_path = Path(handle.name)
                json.dump(list(self.records.values()), handle, ensure_ascii=False, indent=2)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_path, self.json_path)
            temp_path = None
        finally:
            if temp_path is not None and temp_path.exists():
                temp_path.unlink(missing_ok=True)

    @staticmethod
    def _style_status_cell(st_cell, status_txt: str) -> None:
        low_st = status_txt.lower()
        if "hoàn tất" in low_st or "thành công" in low_st:
            st_cell.fill = OK_FILL
            st_cell.font = OK_FONT
        elif "lỗi" in low_st or "thất bại" in low_st:
            st_cell.fill = ERR_FILL
            st_cell.font = ERR_FONT
        else:
            st_cell.fill = RUN_FILL
            st_cell.font = RUN_FONT
        st_cell.alignment = Alignment(horizontal="center", vertical="center")

    @staticmethod
    def _save_workbook_atomic(wb: openpyxl.Workbook, target_path: Path, prefix: str) -> bool:
        target_path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = None
        try:
            with tempfile.NamedTemporaryFile(
                dir=target_path.parent, prefix=prefix, suffix=".xlsx", delete=False
            ) as handle:
                temp_path = Path(handle.name)
            wb.save(temp_path)
            os.replace(temp_path, target_path)
            temp_path = None
            return True
        except PermissionError:
            return False
        finally:
            if temp_path is not None and temp_path.exists():
                temp_path.unlink(missing_ok=True)

    def _export_excel(self) -> bool:
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "AutopostShardX"
        ws.freeze_panes = "A2"
        ws.append(list(TRACKER_HEADERS))

        for col_idx, width in enumerate(TRACKER_WIDTHS, start=1):
            cell = ws.cell(row=1, column=col_idx)
            cell.fill = HEADER_FILL
            cell.font = HEADER_FONT
            cell.alignment = Alignment(horizontal="center", vertical="center")
            ws.column_dimensions[get_column_letter(col_idx)].width = width
        ws.row_dimensions[1].height = 24

        status_col_idx = TRACKER_HEADERS.index("Trạng thái") + 1
        for row_idx, item in enumerate(self.records.values(), start=2):
            status_txt = str(item.get("status", ""))
            followers_val = item.get("followers_count")
            likes_val = item.get("likes_count")
            values = [
                item.get("updated_at", ""),
                item.get("email", ""),
                item.get("username", ""),
                item.get("password", ""),
                item.get("reg_line", ""),
                item.get("last_login_at", ""),
                int(item.get("last_scheduled_count", 0) or 0),
                item.get("last_scheduled_date", ""),
                followers_val if followers_val is not None else "",
                likes_val if likes_val is not None else "",
                item.get("display_name", ""),
                item.get("bio", ""),
                item.get("avatar", ""),
                item.get("proxy", ""),
                item.get("shardx_profile_id", ""),
                item.get("otp_code", ""),
                item.get("scheduled_count", 0),
                item.get("schedule_summary", ""),
                status_txt,
                item.get("stage", ""),
                item.get("note", ""),
                item.get("completed_stage", ""),
            ]
            ws.append(values)
            for col_idx in range(1, len(TRACKER_HEADERS) + 1):
                c = ws.cell(row=row_idx, column=col_idx)
                c.font = BODY_FONT
                c.alignment = Alignment(vertical="center")
            self._style_status_cell(ws.cell(row=row_idx, column=status_col_idx), status_txt)

        last_col = get_column_letter(len(TRACKER_HEADERS))
        ws.auto_filter.ref = f"A1:{last_col}{max(2, len(self.records) + 1)}"
        return self._save_workbook_atomic(wb, self.excel_path, ".ap-xlsx-")

    def _export_report_excel(self) -> bool:
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "BaoCaoTaiKhoan"
        ws.freeze_panes = "A2"
        ws.append(list(REPORT_HEADERS))

        for col_idx, width in enumerate(REPORT_WIDTHS, start=1):
            cell = ws.cell(row=1, column=col_idx)
            cell.fill = HEADER_FILL
            cell.font = HEADER_FONT
            cell.alignment = Alignment(horizontal="center", vertical="center")
            ws.column_dimensions[get_column_letter(col_idx)].width = width
        ws.row_dimensions[1].height = 24

        status_col_idx = REPORT_HEADERS.index("Trạng thái") + 1
        for row_idx, item in enumerate(self.records.values(), start=2):
            status_txt = str(item.get("status", ""))
            followers_val = item.get("followers_count")
            likes_val = item.get("likes_count")
            values = [
                item.get("email", ""),
                item.get("username", ""),
                item.get("password", ""),
                item.get("reg_line", ""),
                item.get("last_login_at", ""),
                int(item.get("last_scheduled_count", 0) or 0),
                item.get("last_scheduled_date", ""),
                followers_val if followers_val is not None else "",
                likes_val if likes_val is not None else "",
                status_txt,
            ]
            ws.append(values)
            for col_idx in range(1, len(REPORT_HEADERS) + 1):
                c = ws.cell(row=row_idx, column=col_idx)
                c.font = BODY_FONT
                c.alignment = Alignment(vertical="center")
            self._style_status_cell(ws.cell(row=row_idx, column=status_col_idx), status_txt)

        last_col = get_column_letter(len(REPORT_HEADERS))
        ws.auto_filter.ref = f"A1:{last_col}{max(2, len(self.records) + 1)}"
        return self._save_workbook_atomic(wb, self.report_excel_path, ".ap-rep-")
