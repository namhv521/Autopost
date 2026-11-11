"""
FILE 3: Upload video SP1 -> SP50
- Nhan driver tu file 2 qua ham main_with_driver()
- KHONG tu tao Chrome driver moi
"""

import os
import sys
import time
import glob
import importlib.util
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

# ============================================================
# CAU HINH
# ============================================================
BASE_FOLDER       = r"C:\Su\tk\run\run2_ditrenmaychaybo\Up_video\Upload_1"
TIKTOK_UPLOAD_URL = "https://www.tiktok.com/tiktokstudio/upload"
TOTAL_SP_FOLDERS  = 50
WAIT_TIMEOUT      = 60
# ============================================================


def get_first_video(folder: str):
    videos = []
    for ext in ['*.mp4','*.MP4','*.mov','*.MOV','*.avi','*.AVI','*.mkv','*.MKV']:
        videos.extend(glob.glob(os.path.join(folder, ext)))
    videos.sort()
    return videos[0] if videos else None


def upload_video(drv: webdriver.Chrome, video_path: str) -> bool:
    print(f"[->] Upload: {os.path.basename(video_path)}")
    time.sleep(3)

    # Gui thang path vao input[type=file] - KHONG click de tranh mo Windows dialog
    # input nay bi an, can hien ra truoc khi send_keys
    try:
        file_input = WebDriverWait(drv, 20).until(
            EC.presence_of_element_located((By.XPATH, "//input[@type='file']"))
        )
        # Hien input an bang JS
        drv.execute_script("""
            arguments[0].style.display = 'block';
            arguments[0].style.visibility = 'visible';
            arguments[0].style.opacity = '1';
            arguments[0].style.width = '100px';
            arguments[0].style.height = '100px';
        """, file_input)
        time.sleep(0.5)
        # Gui duong dan file truc tiep
        file_input.send_keys(video_path)
        print("[OK] Da gui file vao input")
        return True
    except Exception as e:
        print(f"[X] Loi upload: {e}")
        return False


def wait_upload_done(drv: webdriver.Chrome, timeout=300) -> bool:
    print("[->] Doi upload hoan thanh...")
    start = time.time()
    while time.time() - start < timeout:
        try:
            el = drv.find_element(By.XPATH,
                "//*[contains(text(),'Mo ta') or contains(text(),'Caption') "
                "or contains(text(),'Description') or contains(text(),'mo ta')]"
            )
            if el.is_displayed():
                print("[OK] Upload xong!")
                time.sleep(2)
                return True
        except Exception:
            pass
        time.sleep(3)
    print("[!] Timeout upload")
    return False


def delete_video(video_path: str):
    try:
        os.remove(video_path)
        print(f"[OK] Da xoa: {os.path.basename(video_path)}")
    except Exception as e:
        print(f"[!] Khong xoa duoc: {e}")


def main_with_driver(drv: webdriver.Chrome, account_idx: int):
    """
    Ham chinh - duoc goi tu file 2 voi driver co san.
    Khong tao Chrome moi.
    """
    script_dir = os.path.dirname(os.path.abspath(__file__))
    cycle_num = 0
    total_uploaded = 0

    while True:
        cycle_num += 1
        

        print("=" * 60)
        print(f"BUOC 3: Upload SP1->SP50 (Vong {cycle_num})")
        print(f"Thu muc video: {BASE_FOLDER}")
        print("=" * 60)

        for sp_num in range(1, TOTAL_SP_FOLDERS + 1):
            sp_folder = os.path.join(BASE_FOLDER, f"SP{sp_num}")

            if not os.path.exists(sp_folder):
                print(f"[!] Khong thay: {sp_folder} -> bo qua")
                continue

            video_path = get_first_video(sp_folder)
            if not video_path:
                print(f"[!] SP{sp_num} khong co video -> bo qua")
                continue

            print(f"\n{'_'*40}")
            print(f"SP{sp_num}: {os.path.basename(video_path)}")
            print(f"{'_'*40}")

            try:
                # Mo trang upload
                drv.get(TIKTOK_UPLOAD_URL)
                time.sleep(4)

                if not upload_video(drv, video_path):
                    print(f"[X] Upload that bai SP{sp_num}")
                    continue

                if not wait_upload_done(drv):
                    print(f"[!] Timeout SP{sp_num}")
                    continue

                # Luu state
                with open(os.path.join(script_dir, ".upload_state.txt"), "w", encoding='utf-8') as f:
                    f.write(f"sp_index={sp_num}\nvideo_path={video_path}\n")

                # Goi script 4 voi driver co san
                spec4 = importlib.util.spec_from_file_location(
                    "s4", os.path.join(script_dir, "4_add_hashtag_product.py"))
                mod4 = importlib.util.module_from_spec(spec4)
                spec4.loader.exec_module(mod4)
                ok4 = mod4.add_hashtag_and_product(drv, sp_num)

                if ok4:
                    # Cho 60s truoc khi len lich
                    print("[->] Cho 60s truoc khi Schedule...")
                    for i in range(60, 0, -10):
                        print(f"    Con {i}s...")
                        time.sleep(1)
                    print("[OK] Bat dau Schedule!")

                    # Goi script 5 voi driver co san
                    spec5 = importlib.util.spec_from_file_location(
                        "s5", os.path.join(script_dir, "5_schedule_post.py"))
                    mod5 = importlib.util.module_from_spec(spec5)
                    spec5.loader.exec_module(mod5)
                    mod5.schedule_video(drv, total_uploaded)

                delete_video(video_path)
                total_uploaded += 1
                print(f"[OK] SP{sp_num} xong! Tong: {total_uploaded}")

            except Exception as e:
                print(f"[X] Loi SP{sp_num}: {e}")
                import traceback; traceback.print_exc()

            time.sleep(2)

        print(f"\n[OK] Hoan thanh vong {cycle_num}! {total_uploaded} video da len lich.")
        print(f"[->] Bat dau lai tu SP1...\n")


# Chay doc lap de test (se tu tao driver)
if __name__ == "__main__":
    print("Chay doc lap - can chay qua file 2 de su dung driver co san")
    print(f"Thu muc video: {BASE_FOLDER}")
    # Kiem tra cac folder SP co ton tai khong
    found = 0
    for i in range(1, TOTAL_SP_FOLDERS + 1):
        folder = os.path.join(BASE_FOLDER, f"SP{i}")
        if os.path.exists(folder):
            v = get_first_video(folder)
            if v:
                print(f"  [OK] SP{i}: {os.path.basename(v)}")
                found += 1
    print(f"Tong cong: {found} folder co video")