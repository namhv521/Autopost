"""
FILE 2: Login TikTok + gọi thẳng file 3 với driver đang dùng
- Không tạo driver mới ở file 3
- Truyền driver trực tiếp sang file 3
"""

import csv
import io
import time
import os
import sys
import shutil
import importlib.util
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

# ============================================================
# CẤU HÌNH
# ============================================================
CSV_FILE         = os.path.join(os.path.dirname(__file__), "acc_login_tiktok.csv")
CHROME_USER_DATA = r"C:\Users\Lenovo\AppData\Local\Google\Chrome\User Data"
TEMP_PROFILE_DIR = r"C:\Temp\ChromeProfiles"
TIKTOK_UPLOAD_URL = "https://www.tiktok.com/tiktokstudio/upload"
USE_WEBDRIVER_MANAGER = True
CHROMEDRIVER_PATH = r"C:\chromedriver\chromedriver.exe"
WAIT_TIMEOUT     = 30
BASE_DEBUG_PORT  = 9222
# ============================================================


def read_accounts(csv_file: str) -> list:
    accounts = []
    with open(csv_file, newline='', encoding='utf-8-sig') as f:
        content = f.read().strip()
    lines = [l.strip() for l in content.splitlines() if l.strip()]
    if not lines:
        print("[X] File CSV rong!"); return accounts
    print(f"[i] Dong dau: {lines[0]}")
    headers = csv.DictReader(io.StringIO(content)).fieldnames or []
    print(f"[i] Headers: {headers}")
    user_col = pass_col = profile_col = None
    for h in headers:
        hl = h.lower().strip()
        if hl in ['username','user','email','account']:  user_col = h
        if hl in ['password','pass','pw','pwd']:         pass_col = h
        if hl in ['profile','chrome_profile']:           profile_col = h
    if user_col and pass_col:
        for row in csv.DictReader(io.StringIO(content)):
            u = row[user_col].strip()
            p = row[pass_col].strip()
            prof = row[profile_col].strip() if profile_col else ""
            if u: accounts.append({'username': u, 'password': p, 'profile': prof})
    else:
        for i, row in enumerate(csv.reader(io.StringIO(content))):
            if i == 0: continue
            if len(row) >= 2:
                accounts.append({'username': row[0].strip(), 'password': row[1].strip(),
                                  'profile': row[2].strip() if len(row) >= 3 else f"Profile {i}"})
    for i, acc in enumerate(accounts):
        if not acc.get('profile'):
            acc['profile'] = "Default" if i == 0 else f"Profile {i}"
    print(f"[OK] {len(accounts)} tai khoan:")
    for acc in accounts:
        print(f"    -> {acc['username']}  profile:[{acc['profile']}]")
    return accounts


def copy_profile_to_temp(original_user_data: str, temp_base: str, profile_name: str) -> str:
    safe_name = profile_name.replace(" ", "_")
    temp_user_data = os.path.join(temp_base, safe_name)
    src_profile = os.path.join(original_user_data, profile_name)
    if os.path.exists(temp_user_data):
        try: shutil.rmtree(temp_user_data)
        except: pass
    os.makedirs(temp_user_data, exist_ok=True)
    if os.path.exists(src_profile):
        dest = os.path.join(temp_user_data, profile_name)
        print(f"[->] Copy profile [{profile_name}] -> tam...")
        try:
            shutil.copytree(src_profile, dest,
                ignore=shutil.ignore_patterns('SingletonLock','SingletonCookie',
                                               'SingletonSocket','*.lock','LOCK'))
            print(f"[OK] Copy xong")
        except Exception as e:
            print(f"[!] Loi copy: {e}")
    else:
        print(f"[!] Khong thay profile goc, dung profile trong")
    return temp_user_data


def get_service():
    if USE_WEBDRIVER_MANAGER:
        try:
            from webdriver_manager.chrome import ChromeDriverManager
            return Service(ChromeDriverManager().install())
        except ImportError:
            print("[!] pip install webdriver-manager")
    return Service(executable_path=CHROMEDRIVER_PATH)


def create_driver(temp_user_data: str, profile_name: str, debug_port: int) -> webdriver.Chrome:
    options = Options()
    options.add_argument(f"--user-data-dir={temp_user_data}")
    options.add_argument(f"--profile-directory={profile_name}")
    options.add_argument(f"--remote-debugging-port={debug_port}")
    options.add_experimental_option("excludeSwitches", ["enable-automation"])
    options.add_experimental_option("useAutomationExtension", False)
    options.add_argument("--disable-blink-features=AutomationControlled")
    options.add_argument("--start-maximized")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--disable-gpu")
    options.add_argument("--disable-notifications")
    options.add_experimental_option("prefs", {
        "credentials_enable_service": False,
        "profile.password_manager_enabled": False
    })
    print(f"[->] Mo Chrome | profile:[{profile_name}] | port:{debug_port}")
    return webdriver.Chrome(service=get_service(), options=options)


def login_tiktok(drv: webdriver.Chrome, username: str, password: str) -> bool:
    print(f"\n[->] Dang nhap: {username}")
    try:
        drv.get("https://www.tiktok.com/login/phone-or-email/email")
        time.sleep(4)
        try:
            u_inp = WebDriverWait(drv, 15).until(EC.element_to_be_clickable((By.NAME, "username")))
            u_inp.clear(); u_inp.send_keys(username); time.sleep(0.8)
        except Exception: print("[!] Khong tim thay o username")
        try:
            p_inp = WebDriverWait(drv, 10).until(EC.element_to_be_clickable((By.XPATH, "//input[@type='password']")))
            p_inp.clear(); p_inp.send_keys(password); time.sleep(0.8)
        except Exception: print("[!] Khong tim thay o password")
        try:
            WebDriverWait(drv, 10).until(EC.element_to_be_clickable((By.XPATH,
                "//button[@data-e2e='login-button'] | "
                "//button[contains(text(),'Dang nhap')] | "
                "//button[contains(text(),'Log in')]"))).click()
        except Exception: print("[!] Khong tim thay nut Login")

        time.sleep(6)
        if "login" not in drv.current_url.lower():
            print("[OK] Dang nhap thanh cong!")
            return True

        print("[!] Co the bi captcha - xu ly thu cong trong 60s...")
        for i in range(60, 0, -10):
            print(f"    Con {i}s...")
            time.sleep(10)
            if "login" not in drv.current_url.lower():
                print("[OK] Dang nhap thanh cong sau xac minh!")
                return True
        print("[X] That bai sau 60s")
        return False
    except Exception as e:
        print(f"[X] Loi: {e}"); return False


def run_upload(drv: webdriver.Chrome, account_idx: int, total: int, profile: str):
    """Goi thang file 3 voi driver dang dung - KHONG tao driver moi."""
    script_dir = os.path.dirname(os.path.abspath(__file__))

    print(f"[->] Mo trang upload: {TIKTOK_UPLOAD_URL}")
    drv.get(TIKTOK_UPLOAD_URL)
    time.sleep(4)

    # Import file 3 va goi ham main_with_driver()
    spec3 = importlib.util.spec_from_file_location(
        "script3", os.path.join(script_dir, "3_select_video.py"))
    mod3 = importlib.util.module_from_spec(spec3)
    spec3.loader.exec_module(mod3)

    # Goi ham upload voi driver co san
    mod3.main_with_driver(drv, account_idx)


def main():
    print("=" * 60)
    print("BUOC 2: Dang nhap TikTok & Upload Video")
    print("=" * 60)

    os.makedirs(TEMP_PROFILE_DIR, exist_ok=True)

    accounts = read_accounts(CSV_FILE)
    if not accounts:
        print("[X] Khong co tai khoan!"); sys.exit(1)

    for idx, acc in enumerate(accounts):
        profile    = acc.get('profile', 'Default').strip()
        debug_port = BASE_DEBUG_PORT + idx

        print(f"\n{'='*40}")
        print(f"Tai khoan {idx+1}/{len(accounts)}: {acc['username']}")
        print(f"Profile: [{profile}]  |  Port: {debug_port}")
        print(f"{'='*40}")

        temp_dir = copy_profile_to_temp(CHROME_USER_DATA, TEMP_PROFILE_DIR, profile)

        try:
            drv = create_driver(temp_dir, profile, debug_port)
        except Exception as e:
            print(f"[X] Khong mo duoc Chrome: {e}")
            continue

        try:
            if not login_tiktok(drv, acc['username'], acc['password']):
                print(f"[X] Bo qua: {acc['username']}")
                drv.quit()
                continue

            # Truyen thang driver sang file 3
            run_upload(drv, idx, len(accounts), profile)

        except Exception as e:
            print(f"[X] Loi: {e}")
            import traceback; traceback.print_exc()
        finally:
            try: drv.quit()
            except: pass

        try: shutil.rmtree(temp_dir)
        except: pass

        if idx < len(accounts) - 1:
            print("[->] Nghi 3s..."); time.sleep(3)

    print("\n[OK] Hoan thanh tat ca tai khoan!")


if __name__ == "__main__":
    main()