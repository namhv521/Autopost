"""
Script kiểm tra nguyên nhân lỗi Chrome không mở được
Chạy: python check_chrome.py
"""

import subprocess
import os
import sys

print("=" * 60)
print("KIỂM TRA CHROME & CHROMEDRIVER")
print("=" * 60)

# 1. Kiểm tra phiên bản Chrome
print("\n[1] Phiên bản Chrome:")
chrome_paths = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Users\Lenovo\AppData\Local\Google\Chrome\Application\chrome.exe",
]
chrome_found = False
for path in chrome_paths:
    if os.path.exists(path):
        result = subprocess.run([path, "--version"], capture_output=True, text=True)
        print(f"    ✓ {path}")
        print(f"    Version: {result.stdout.strip()}")
        chrome_found = True
        break
if not chrome_found:
    print("    ✗ Không tìm thấy Chrome!")

# 2. Kiểm tra ChromeDriver từ webdriver-manager
print("\n[2] ChromeDriver từ webdriver-manager:")
try:
    from webdriver_manager.chrome import ChromeDriverManager
    path = ChromeDriverManager().install()
    print(f"    ✓ ChromeDriver path: {path}")
    result = subprocess.run([path, "--version"], capture_output=True, text=True)
    print(f"    Version: {result.stdout.strip()}")
except Exception as e:
    print(f"    ✗ Lỗi: {e}")

# 3. Thử mở Chrome KHÔNG dùng profile
print("\n[3] Thử mở Chrome không dùng profile:")
try:
    from selenium import webdriver
    from selenium.webdriver.chrome.options import Options
    from selenium.webdriver.chrome.service import Service
    from webdriver_manager.chrome import ChromeDriverManager

    options = Options()
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    # KHÔNG dùng --user-data-dir để test

    service = Service(ChromeDriverManager().install())
    drv = webdriver.Chrome(service=service, options=options)
    drv.get("https://www.google.com")
    print(f"    ✓ Chrome mở OK! Title: {drv.title}")
    drv.quit()
    print("    ✓ Chrome đóng OK!")
except Exception as e:
    print(f"    ✗ Lỗi mở Chrome cơ bản: {e}")

# 4. Thử mở Chrome CÓ dùng profile
print("\n[4] Thử mở Chrome CÓ profile:")
try:
    from selenium import webdriver
    from selenium.webdriver.chrome.options import Options
    from selenium.webdriver.chrome.service import Service
    from webdriver_manager.chrome import ChromeDriverManager

    CHROME_USER_DATA = r"C:\Users\Lenovo\AppData\Local\Google\Chrome\User Data"
    PROFILE = "Profile 1"

    options = Options()
    options.add_argument(f"--user-data-dir={CHROME_USER_DATA}")
    options.add_argument(f"--profile-directory={PROFILE}")
    options.add_argument("--no-sandbox")
    options.add_argument("--remote-debugging-port=9222")

    service = Service(ChromeDriverManager().install())
    drv = webdriver.Chrome(service=service, options=options)
    drv.get("https://www.tiktok.com")
    print(f"    ✓ Chrome + Profile mở OK! URL: {drv.current_url}")
    import time; time.sleep(3)
    drv.quit()
except Exception as e:
    print(f"    ✗ Lỗi mở Chrome + Profile: {e}")

print("\n" + "=" * 60)
print("Kiểm tra xong! Gửi kết quả này để debug tiếp.")
print("=" * 60)