# """
# FILE 5: Schedule đăng bài TikTok
# Trình duyệt: Google Chrome

# Thời gian:
#   Video 1 → 03:00
#   Video 2 → 03:22
#   Video 3 → 03:44
#   Video n → 03:00 + (n-1) * 22 phút
# """

# import time
# from selenium import webdriver
# from selenium.webdriver.common.by import By
# from selenium.webdriver.support.ui import WebDriverWait
# from selenium.webdriver.support import expected_conditions as EC
# from selenium.webdriver.common.keys import Keys

# # ============================================================
# START_HOUR = 19
# START_MIN  = 0
# INTERVAL   = 20   # phut
# WAIT_TIMEOUT = 30
# # ============================================================

# driver: webdriver.Chrome = None


# def calculate_time(video_index: int) -> tuple:
#     """Tính giờ:phút cho video thứ video_index (0-based)."""
#     total = START_HOUR * 60 + START_MIN + video_index * INTERVAL
#     return (total // 60) % 24, total % 60


# def click_schedule_toggle(drv: webdriver.Chrome):
#     print("[->] Click radio Schedule...")
#     selectors = [
#         # Chinh xac theo HTML: span TUXText chua chu Schedule
#         "//span[contains(@class,'TUXText') and text()='Schedule']",
#         # Input radio truoc chu Schedule
#         "//input[@type='radio'][following-sibling::*[contains(text(),'Schedule')] or following::span[text()='Schedule']]",
#         # Label bao quanh Schedule
#         "//label[.//span[text()='Schedule'] or contains(.,'Schedule')]",
#         "//*[@data-e2e='schedule-toggle']",
#     ]
#     for sel in selectors:
#         try:
#             el = WebDriverWait(drv, 5).until(EC.element_to_be_clickable((By.XPATH, sel)))
#             drv.execute_script("arguments[0].scrollIntoView({block:'center'});", el)
#             drv.execute_script("arguments[0].click();", el)
#             print("[OK] Da click Schedule")
#             time.sleep(1)
#             return True
#         except Exception:
#             continue
#     print("[!] Khong tim thay radio Schedule")
#     return False


# def set_schedule_time(drv: webdriver.Chrome, hour: int, minute: int):
#     """
#     Click TUXTextInputCore-trailingIconWrapper de mo timepicker,
#     sau do click dung gio (cot tiktok-timepicker-left)
#     va dung phut (cot tiktok-timepicker-right).
#     Phut chi co: 00,05,10,15,20,25,30,35,40,45,50,55
#     -> lam tron phut xuong boi 5 gan nhat.
#     """
#     # Lam tron phut xuong boi 5 gan nhat
#     minute_rounded = (minute // 5) * 5
#     print(f"[->] Dat gio: {hour:02d}:{minute_rounded:02d}")
#     hour_str   = f"{hour:02d}"
#     minute_str = f"{minute_rounded:02d}"

#     # BUOC 1: Scroll den khu vuc timepicker
#     try:
#         icon = WebDriverWait(drv, 10).until(EC.element_to_be_clickable((By.XPATH,
#             "//*[contains(@class,'TUXTextInputCore-trailingIconWrapper')]"
#         )))
#         drv.execute_script("arguments[0].scrollIntoView({block:'center'});", icon)
#         time.sleep(0.5)

#         # BUOC 2: Click de mo dropdown timepicker
#         drv.execute_script("arguments[0].click();", icon)
#         print("[OK] Da mo timepicker")
#         time.sleep(1)
#     except Exception as e:
#         print(f"[!] Khong mo duoc timepicker: {e}")
#         return False

#     # BUOC 3: Chon GIO - cot co class tiktok-timepicker-left
#     try:
#         hour_option = WebDriverWait(drv, 5).until(EC.presence_of_element_located((By.XPATH,
#             f"//span[contains(@class,'tiktok-timepicker-left') and normalize-space(text())='{hour_str}']"
#         )))
#         drv.execute_script("arguments[0].scrollIntoView({block:'center'});", hour_option)
#         time.sleep(0.3)
#         drv.execute_script("arguments[0].click();", hour_option)
#         print(f"[OK] Da chon gio: {hour_str}")
#     except Exception as e:
#         print(f"[!] Khong chon duoc gio {hour_str}: {e}")
#         return False

#     # BUOC 4: Chon PHUT - cot co class tiktok-timepicker-right
#     try:
#         minute_option = WebDriverWait(drv, 5).until(EC.presence_of_element_located((By.XPATH,
#             f"//span[contains(@class,'tiktok-timepicker-right') and normalize-space(text())='{minute_str}']"
#         )))
#         drv.execute_script("arguments[0].scrollIntoView({block:'center'});", minute_option)
#         time.sleep(0.3)
#         drv.execute_script("arguments[0].click();", minute_option)
#         print(f"[OK] Da chon phut: {minute_str}")
#     except Exception as e:
#         print(f"[!] Khong chon duoc phut {minute_str}: {e}")
#         return False

#     print(f"[OK] Xong dat gio: {hour_str}:{minute_str}")
#     time.sleep(0.5)
#     return True


# def click_schedule_submit(drv: webdriver.Chrome):
#     print("[->] Click nut Schedule cuoi trang...")
#     drv.execute_script("window.scrollTo(0, document.body.scrollHeight);")
#     time.sleep(1)

#     selectors = [
#         # Chinh xac: Button__content--type-primary chua span TUXText "Schedule"
#         "//button[contains(@class,'Button__root--type-primary') and .//span[contains(@class,'TUXText') and text()='Schedule']]",
#         "//button[contains(@class,'Button__root') and contains(@class,'primary') and .//span[text()='Schedule']]",
#         # Fallback class Button__content--type-primary
#         "//*[contains(@class,'Button__content--type-primary') and .//span[text()='Schedule']]",
#         "//*[@data-e2e='schedule-btn']",
#     ]
#     for sel in selectors:
#         try:
#             btn = WebDriverWait(drv, 8).until(EC.element_to_be_clickable((By.XPATH, sel)))
#             drv.execute_script("arguments[0].scrollIntoView({block:'center'});", btn)
#             time.sleep(0.5)
#             drv.execute_script("arguments[0].click();", btn)
#             print("[OK] Da Schedule thanh cong!")
#             time.sleep(3)
#             return True
#         except Exception:
#             continue

#     # Last resort: tim tat ca button co chu Schedule
#     all_btns = drv.find_elements(By.XPATH, "//button")
#     for btn in reversed(all_btns):
#         try:
#             if 'schedule' in btn.text.lower():
#                 cls = btn.get_attribute('class') or ''
#                 if 'primary' in cls:
#                     drv.execute_script("arguments[0].click();", btn)
#                     print("[OK] Schedule (last resort primary)")
#                     time.sleep(3)
#                     return True
#         except Exception:
#             continue
#     # Last last resort: bat ky button Schedule
#     for btn in reversed(all_btns):
#         try:
#             if 'schedule' in btn.text.lower():
#                 drv.execute_script("arguments[0].click();", btn)
#                 print("[OK] Schedule (last resort any)")
#                 time.sleep(3)
#                 return True
#         except Exception:
#             continue

#     print("[!] Khong tim thay nut Schedule")
#     return False


# def schedule_video(drv: webdriver.Chrome, video_index: int) -> bool:
#     """Ham chinh - duoc goi tu script 3."""
#     hour, minute = calculate_time(video_index)
#     print(f"\n{'_'*40}")
#     print(f"BUOC 5: Schedule video #{video_index+1} luc {hour:02d}:{minute:02d}")
#     print(f"{'_'*40}")

#     # 1. Click radio Schedule
#     click_schedule_toggle(drv)
#     time.sleep(2)

#     # 2. Dat gio (KHONG scroll truoc, de ham tu xu ly)
#     set_schedule_time(drv, hour, minute)
#     time.sleep(1)

#     # 3. Scroll xuong de thay nut Submit
#     drv.execute_script("window.scrollTo(0, document.body.scrollHeight);")
#     time.sleep(1)

#     # 4. Click nut Schedule (submit)
#     success = click_schedule_submit(drv)

#     if success:
#         print(f"[OK] Video #{video_index+1} -> {hour:02d}:{minute:02d}")
#     return success


# if __name__ == "__main__":
#     print("Kiểm tra thời gian Schedule:")
#     for i in range(10):
#         h, m = calculate_time(i)
#         print(f"  Video {i+1:2d}: {h:02d}:{m:02d}")



"""
FILE 5: Schedule đăng bài TikTok
Trình duyệt: Google Chrome

Thời gian:
  Video 1 → 03:00
  Video 2 → 03:00 + random(20..27) phút
  Video 3 → Video 2 + random(20..27) phút
  Video n → Video (n-1) + random(20..27) phút
"""

import time
import random
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.common.keys import Keys

# ============================================================
START_HOUR   = 6
START_MIN    = 45
INTERVAL_MIN = 20   # khoang cach toi thieu (phut)
INTERVAL_MAX = 27   # khoang cach toi da (phut)
WAIT_TIMEOUT = 30
# ============================================================

driver: webdriver.Chrome = None

# Cache danh sach thoi gian da tinh (tranh tinh lai moi lan goi)
_schedule_cache: list = []  # luu tong phut ke tu 00:00


def _get_schedule_minutes(video_index: int) -> int:
    """Tra ve tong so phut ke tu 00:00 cho video_index (0-based), co cache."""
    while len(_schedule_cache) <= video_index:
        if len(_schedule_cache) == 0:
            _schedule_cache.append(START_HOUR * 60 + START_MIN)
        else:
            interval = random.randint(INTERVAL_MIN, INTERVAL_MAX)
            _schedule_cache.append(_schedule_cache[-1] + interval)
    return _schedule_cache[video_index]


def calculate_time(video_index: int) -> tuple:
    """Tính giờ:phút cho video thứ video_index (0-based)."""
    total = _get_schedule_minutes(video_index)
    return (total // 60) % 24, total % 60


def click_schedule_toggle(drv: webdriver.Chrome):
    print("[->] Click radio Schedule...")
    selectors = [
        # Chinh xac theo HTML: span TUXText chua chu Schedule
        "//span[contains(@class,'TUXText') and text()='Schedule']",
        # Input radio truoc chu Schedule
        "//input[@type='radio'][following-sibling::*[contains(text(),'Schedule')] or following::span[text()='Schedule']]",
        # Label bao quanh Schedule
        "//label[.//span[text()='Schedule'] or contains(.,'Schedule')]",
        "//*[@data-e2e='schedule-toggle']",
    ]
    for sel in selectors:
        try:
            el = WebDriverWait(drv, 5).until(EC.element_to_be_clickable((By.XPATH, sel)))
            drv.execute_script("arguments[0].scrollIntoView({block:'center'});", el)
            drv.execute_script("arguments[0].click();", el)
            print("[OK] Da click Schedule")
            time.sleep(1)
            return True
        except Exception:
            continue
    print("[!] Khong tim thay radio Schedule")
    return False


def set_schedule_time(drv: webdriver.Chrome, hour: int, minute: int):
    """
    Click TUXTextInputCore-trailingIconWrapper de mo timepicker,
    sau do click dung gio (cot tiktok-timepicker-left)
    va dung phut (cot tiktok-timepicker-right).
    Phut chi co: 00,05,10,15,20,25,30,35,40,45,50,55
    -> lam tron phut xuong boi 5 gan nhat.
    """
    # Lam tron phut xuong boi 5 gan nhat
    minute_rounded = (minute // 5) * 5
    print(f"[->] Dat gio: {hour:02d}:{minute_rounded:02d}")
    hour_str   = f"{hour:02d}"
    minute_str = f"{minute_rounded:02d}"

    # BUOC 1: Scroll den khu vuc timepicker
    try:
        icon = WebDriverWait(drv, 10).until(EC.element_to_be_clickable((By.XPATH,
            "//*[contains(@class,'TUXTextInputCore-trailingIconWrapper')]"
        )))
        drv.execute_script("arguments[0].scrollIntoView({block:'center'});", icon)
        time.sleep(0.5)

        # BUOC 2: Click de mo dropdown timepicker
        drv.execute_script("arguments[0].click();", icon)
        print("[OK] Da mo timepicker")
        time.sleep(1)
    except Exception as e:
        print(f"[!] Khong mo duoc timepicker: {e}")
        return False

    # BUOC 3: Chon GIO - cot co class tiktok-timepicker-left
    try:
        hour_option = WebDriverWait(drv, 5).until(EC.presence_of_element_located((By.XPATH,
            f"//span[contains(@class,'tiktok-timepicker-left') and normalize-space(text())='{hour_str}']"
        )))
        drv.execute_script("arguments[0].scrollIntoView({block:'center'});", hour_option)
        time.sleep(0.3)
        drv.execute_script("arguments[0].click();", hour_option)
        print(f"[OK] Da chon gio: {hour_str}")
    except Exception as e:
        print(f"[!] Khong chon duoc gio {hour_str}: {e}")
        return False

    # BUOC 4: Chon PHUT - cot co class tiktok-timepicker-right
    try:
        minute_option = WebDriverWait(drv, 5).until(EC.presence_of_element_located((By.XPATH,
            f"//span[contains(@class,'tiktok-timepicker-right') and normalize-space(text())='{minute_str}']"
        )))
        drv.execute_script("arguments[0].scrollIntoView({block:'center'});", minute_option)
        time.sleep(0.3)
        drv.execute_script("arguments[0].click();", minute_option)
        print(f"[OK] Da chon phut: {minute_str}")
    except Exception as e:
        print(f"[!] Khong chon duoc phut {minute_str}: {e}")
        return False

    print(f"[OK] Xong dat gio: {hour_str}:{minute_str}")
    time.sleep(0.5)
    return True


def click_schedule_submit(drv: webdriver.Chrome):
    print("[->] Click nut Schedule cuoi trang...")
    drv.execute_script("window.scrollTo(0, document.body.scrollHeight);")
    time.sleep(1)

    selectors = [
        # Chinh xac: Button__content--type-primary chua span TUXText "Schedule"
        "//button[contains(@class,'Button__root--type-primary') and .//span[contains(@class,'TUXText') and text()='Schedule']]",
        "//button[contains(@class,'Button__root') and contains(@class,'primary') and .//span[text()='Schedule']]",
        # Fallback class Button__content--type-primary
        "//*[contains(@class,'Button__content--type-primary') and .//span[text()='Schedule']]",
        "//*[@data-e2e='schedule-btn']",
    ]
    for sel in selectors:
        try:
            btn = WebDriverWait(drv, 8).until(EC.element_to_be_clickable((By.XPATH, sel)))
            drv.execute_script("arguments[0].scrollIntoView({block:'center'});", btn)
            time.sleep(0.5)
            drv.execute_script("arguments[0].click();", btn)
            print("[OK] Da Schedule thanh cong!")
            time.sleep(3)
            return True
        except Exception:
            continue

    # Last resort: tim tat ca button co chu Schedule
    all_btns = drv.find_elements(By.XPATH, "//button")
    for btn in reversed(all_btns):
        try:
            if 'schedule' in btn.text.lower():
                cls = btn.get_attribute('class') or ''
                if 'primary' in cls:
                    drv.execute_script("arguments[0].click();", btn)
                    print("[OK] Schedule (last resort primary)")
                    time.sleep(3)
                    return True
        except Exception:
            continue
    # Last last resort: bat ky button Schedule
    for btn in reversed(all_btns):
        try:
            if 'schedule' in btn.text.lower():
                drv.execute_script("arguments[0].click();", btn)
                print("[OK] Schedule (last resort any)")
                time.sleep(3)
                return True
        except Exception:
            continue

    print("[!] Khong tim thay nut Schedule")
    return False


def schedule_video(drv: webdriver.Chrome, video_index: int) -> bool:
    """Ham chinh - duoc goi tu script 3."""
    hour, minute = calculate_time(video_index)
    print(f"\n{'_'*40}")
    print(f"BUOC 5: Schedule video #{video_index+1} luc {hour:02d}:{minute:02d}")
    print(f"{'_'*40}")

    # 1. Click radio Schedule
    click_schedule_toggle(drv)
    time.sleep(2)

    # 2. Dat gio (KHONG scroll truoc, de ham tu xu ly)
    set_schedule_time(drv, hour, minute)
    time.sleep(1)

    # 3. Scroll xuong de thay nut Submit
    drv.execute_script("window.scrollTo(0, document.body.scrollHeight);")
    time.sleep(1)

    # 4. Click nut Schedule (submit)
    success = click_schedule_submit(drv)

    if success:
        print(f"[OK] Video #{video_index+1} -> {hour:02d}:{minute:02d}")
    return success


if __name__ == "__main__":
    print("Kiểm tra thời gian Schedule:")
    for i in range(10):
        h, m = calculate_time(i)
        print(f"  Video {i+1:2d}: {h:02d}:{m:02d}")