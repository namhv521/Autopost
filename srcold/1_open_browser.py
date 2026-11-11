"""
FILE 1: Mở Firefox với profile có sẵn
- Khởi động Firefox với profile được chỉ định
- Sau khi mở xong, gọi tiếp file login
"""

from selenium import webdriver
from selenium.webdriver.firefox.options import Options
from selenium.webdriver.firefox.service import Service
import subprocess
import sys
import os

# ============================================================
# CẤU HÌNH - Chỉnh sửa theo máy của bạn
# ============================================================
FIREFOX_PROFILE_PATH = r"C:\Users\Lenovo\AppData\Roaming\Mozilla\Firefox\Profiles\syzocmhd.default-release"
# Ví dụ Windows: r"C:\Users\Admin\AppData\Roaming\Mozilla\Firefox\Profiles\abc123.default"
# Ví dụ Linux:   "/home/user/.mozilla/firefox/abc123.default"

GECKODRIVER_PATH = r"C:\geckodriver\geckodriver.exe"
# Tải geckodriver tại: https://github.com/mozilla/geckodriver/releases

NEXT_SCRIPT = os.path.join(os.path.dirname(__file__), "2_login_tiktok.py")
# ============================================================


def open_firefox_with_profile(profile_path: str, geckodriver_path: str) -> webdriver.Firefox:
    """Mở Firefox với profile có sẵn và trả về driver."""
    options = Options()
    options.profile = webdriver.FirefoxProfile(profile_path)

    # Bật chạy có giao diện (không headless)
    options.headless = False

    service = Service(executable_path=geckodriver_path)
    driver = webdriver.Firefox(service=service, options=options)
    driver.maximize_window()
    print(f"[✓] Firefox đã mở với profile: {profile_path}")
    return driver


def save_session_info(driver: webdriver.Firefox):
    """Lưu thông tin session để các script sau dùng chung."""
    # Lưu port của remote debugger để tái sử dụng driver (nếu cần)
    session_file = os.path.join(os.path.dirname(__file__), ".session_info.txt")
    with open(session_file, "w") as f:
        f.write(f"session_id={driver.session_id}\n")
        f.write(f"command_executor={driver.command_executor._url}\n")
    print(f"[✓] Đã lưu session info vào {session_file}")


if __name__ == "__main__":
    print("=" * 60)
    print("BƯỚC 1: Mở Firefox với profile có sẵn")
    print("=" * 60)

    driver = open_firefox_with_profile(FIREFOX_PROFILE_PATH, GECKODRIVER_PATH)
    save_session_info(driver)

    print(f"\n[→] Chuyển sang bước 2: {NEXT_SCRIPT}")
    # Gọi script tiếp theo, truyền driver qua biến môi trường
    # (Script 2 sẽ import hàm này và nhận driver)
    subprocess.run([sys.executable, NEXT_SCRIPT], check=True)