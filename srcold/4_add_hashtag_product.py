# """
# FILE 4: Thêm hashtag và liên kết sản phẩm
# Trình duyệt: Google Chrome
# """

# import csv
# import time
# import os
# from selenium import webdriver
# from selenium.webdriver.common.by import By
# from selenium.webdriver.support.ui import WebDriverWait
# from selenium.webdriver.support import expected_conditions as EC
# from selenium.webdriver.common.keys import Keys

# # ============================================================
# SP_CSV_FILE = os.path.join(os.path.dirname(__file__), "SP.csv")
# HASHTAGS = "#viral #trending #fyp" #quan
# WAIT_TIMEOUT = 30
# # ============================================================


# def dismiss_overlay(drv):
#     """Dong popup tutorial/overlay cua TikTok neu co."""
#     try:
#         # Bam ESC de dong overlay
#         from selenium.webdriver.common.keys import Keys as K
#         drv.find_element('tag name', 'body').send_keys(K.ESCAPE)
#         time.sleep(0.5)
#     except Exception:
#         pass
#     try:
#         # Click nut X hoac Skip hoac Got it
#         for sel in [
#             "//*[@data-test-id='overlay' or contains(@class,'joyride')]",
#             "//button[contains(text(),'Got it') or contains(text(),'Skip') or contains(text(),'Close')]",
#             "//*[@aria-label='Close' or @aria-label='Dong']",
#         ]:
#             els = drv.find_elements('xpath', sel)
#             if els:
#                 try:
#                     drv.execute_script("arguments[0].remove();", els[0])
#                 except Exception:
#                     pass
#     except Exception:
#         pass
#     # Xoa overlay bang JS
#     try:
#         drv.execute_script("""
#             var overlays = document.querySelectorAll(
#                 '[data-test-id="overlay"], .react-joyride__overlay, [class*="joyride"]');
#             overlays.forEach(function(el) { el.remove(); });
#         """)
#         time.sleep(0.3)
#     except Exception:
#         pass

# driver: webdriver.Chrome = None
# sp_index: int = 1


# def read_product_name(sp_csv: str, sp_number: int) -> str:
#     try:
#         with open(sp_csv, newline='', encoding='utf-8-sig') as f:
#             rows = list(csv.reader(f))
#         start = 1 if rows and rows[0][0].lower().strip() in ['product_name','tên sản phẩm','name','sp'] else 0
#         data = rows[start:]
#         if sp_number <= len(data):
#             name = data[sp_number - 1][0].strip()
#             print(f"[✓] Sản phẩm SP{sp_number}: {name}")
#             return name
#         print(f"[!] SP{sp_number} không có trong SP.csv")
#         return ""
#     except Exception as e:
#         print(f"[✗] Lỗi đọc SP.csv: {e}")
#         return ""


# def safe_click(drv, by, selector, timeout=WAIT_TIMEOUT):
#     el = WebDriverWait(drv, timeout).until(EC.element_to_be_clickable((by, selector)))
#     drv.execute_script("arguments[0].scrollIntoView({block:'center'});", el)
#     time.sleep(0.3)
#     el.click()
#     return el


# def add_hashtag(drv: webdriver.Chrome):
#     print("[→] Thêm hashtag...")
#     selectors = [
#         "//div[@contenteditable='true'][1]",
#         "//div[@data-e2e='caption-input']",
#         "//*[contains(@class,'TUXText') and @contenteditable]",
#         "//*[@contenteditable='true']",
#     ]
#     caption = None
#     for sel in selectors:
#         try:
#             caption = WebDriverWait(drv, 5).until(EC.element_to_be_clickable((By.XPATH, sel)))
#             break
#         except Exception:
#             continue

#     if caption is None:
#         els = drv.find_elements(By.XPATH, "//*[@contenteditable='true']")
#         caption = els[0] if els else None

#     if caption:
#         dismiss_overlay(drv)
#         drv.execute_script("arguments[0].scrollIntoView({block:'center'});", caption)
#         time.sleep(0.5)
#         # Dung JS click de tranh bi overlay chan
#         drv.execute_script("arguments[0].click();", caption)
#         time.sleep(0.5)
#         caption.send_keys(Keys.END)
#         caption.send_keys(f" {HASHTAGS}")
#         print(f"[OK] Da them hashtag: {HASHTAGS}")
#         return True
#     print("[✗] Không tìm thấy ô mô tả")
#     return False


# def click_add_link(drv: webdriver.Chrome):
#     print("[->] Click '+ Add' link...")
#     drv.execute_script("window.scrollTo(0, document.body.scrollHeight);")
#     time.sleep(1)
#     selectors = [
#         # Chinh xac theo HTML: Button__root--type-neutral chua chu Add
#         "//button[contains(@class,'Button__root--type-neutral') and .//div[contains(@class,'Button__content') and contains(text(),'Add')]]",
#         # data-icon=Plus ben canh chu Add
#         "//button[contains(@class,'Button__root') and .//*[@data-icon='Plus'] and .//div[contains(@class,'Button__content')]]",
#         # Don gian hon: button co Plus icon va text Add
#         "//button[@data-type='neutral' and .//div[contains(@class,'Button__content')]]",
#         # Fallback
#         "//button[.//div[contains(@class,'Button__content') and contains(.,'Add')]]",
#         "//*[@data-e2e='add-link-btn']",
#     ]
#     for sel in selectors:
#         try:
#             btn = WebDriverWait(drv, 5).until(EC.element_to_be_clickable((By.XPATH, sel)))
#             drv.execute_script("arguments[0].scrollIntoView({block:'center'});", btn)
#             drv.execute_script("arguments[0].click();", btn)
#             print("[OK] Da click '+ Add'")
#             return True
#         except Exception:
#             continue
#     print("[!] Khong tim thay '+ Add'")
#     return False


# def click_next_red(drv: webdriver.Chrome, timeout=20):
#     print("[→] Click 'Tiếp'...")
#     selectors = [
#         "//*[contains(@class,'TUXButton-label') and (contains(text(),'Tiếp') or contains(text(),'Next'))]",
#         "//button[contains(@class,'primary')]//*[contains(text(),'Tiếp') or contains(text(),'Next')]",
#     ]
#     for sel in selectors:
#         try:
#             btn = WebDriverWait(drv, 5).until(EC.element_to_be_clickable((By.XPATH, sel)))
#             drv.execute_script("arguments[0].scrollIntoView({block:'center'});", btn)
#             btn.click()
#             print("[✓] Đã click 'Tiếp'")
#             return True
#         except Exception:
#             continue
#     # Fallback
#     btns = drv.find_elements(By.XPATH, "//*[contains(@class,'TUXButton-label')]")
#     for btn in reversed(btns):
#         if 'tiếp' in btn.text.lower() or 'next' in btn.text.lower():
#             btn.click()
#             print("[✓] Đã click 'Tiếp' (fallback)")
#             return True
#     print("[!] Không tìm thấy 'Tiếp'")
#     return False


# def search_product(drv: webdriver.Chrome, product_name: str):
#     print(f"[→] Nhập sản phẩm: {product_name}")
#     selectors = [
#         "//input[contains(@class,'TUXTextInputCore-input')]",
#         "//input[contains(@placeholder,'Tìm kiếm') or contains(@placeholder,'Search')]",
#         "//input[@type='search']",
#     ]
#     for sel in selectors:
#         try:
#             inp = WebDriverWait(drv, 8).until(EC.element_to_be_clickable((By.XPATH, sel)))
#             drv.execute_script("arguments[0].scrollIntoView({block:'center'});", inp)
#             inp.click()
#             inp.clear()
#             inp.send_keys(product_name)
#             print(f"[✓] Đã nhập: {product_name}")
#             return True
#         except Exception:
#             continue
#     print("[✗] Không tìm thấy ô tìm kiếm")
#     return False


# def click_search_icon(drv: webdriver.Chrome):
#     print("[→] Click icon tìm kiếm...")
#     selectors = [
#         "//*[contains(@class,'TUXTextInputCore-trailingIconWrapper')]",
#         "//*[@aria-label='search' or @aria-label='Tìm kiếm']",
#     ]
#     for sel in selectors:
#         try:
#             icon = WebDriverWait(drv, 8).until(EC.element_to_be_clickable((By.XPATH, sel)))
#             icon.click()
#             print("[✓] Đã click kính lúp")
#             return True
#         except Exception:
#             continue
#     # Fallback: nhấn Enter
#     inps = drv.find_elements(By.XPATH, "//input[contains(@class,'TUXTextInputCore-input')]")
#     if inps:
#         inps[-1].send_keys(Keys.ENTER)
#         print("[✓] Nhấn Enter tìm kiếm")
#         return True
#     return False


# def select_first_radio(drv: webdriver.Chrome):
#     print("[→] Chọn sản phẩm đầu tiên...")
#     selectors = [
#         "(//div[contains(@class,'TUXRadio')])[1]",
#         "(//input[@type='radio'])[1]",
#         "(//*[@role='radio'])[1]",
#     ]
#     for sel in selectors:
#         try:
#             radio = WebDriverWait(drv, 8).until(EC.presence_of_element_located((By.XPATH, sel)))
#             drv.execute_script("arguments[0].scrollIntoView({block:'center'});", radio)
#             try:
#                 radio.click()
#             except Exception:
#                 drv.execute_script("arguments[0].click();", radio)
#             try:
#                 drv.execute_script("arguments[0].checked = true;", radio)
#             except Exception:
#                 pass
#             print("[✓] Đã chọn radio")
#             return True
#         except Exception:
#             continue
#     print("[!] Không tìm thấy radio")
#     return False


# def click_add_button(drv: webdriver.Chrome):
#     print("[→] Click 'Thêm'...")
#     selectors = [
#         "//*[contains(@class,'TUXButton-label') and (contains(text(),'Thêm') or contains(text(),'Add'))]",
#         "//button[contains(text(),'Thêm') or contains(text(),'Add')]",
#     ]
#     for sel in selectors:
#         try:
#             btn = WebDriverWait(drv, 8).until(EC.element_to_be_clickable((By.XPATH, sel)))
#             drv.execute_script("arguments[0].scrollIntoView({block:'center'});", btn)
#             btn.click()
#             print("[✓] Đã click 'Thêm'")
#             return True
#         except Exception:
#             continue
#     print("[!] Không tìm thấy 'Thêm'")
#     return False


# def click_next_button(drv: webdriver.Chrome, label="Next", timeout=15):
#     """Click nut Next / Tiep bat ky."""
#     print(f"[->] Click nut '{label}'...")
#     selectors = [
#         f"//button[contains(@class,'Button__root--type-primary') and .//span[text()='{label}']]",
#         f"//button[contains(@class,'primary') and .//span[contains(text(),'{label}')]]",
#         f"//button[.//span[text()='{label}']]",
#         f"//button[contains(text(),'{label}')]",
#         f"//*[contains(@class,'TUXButton-label') and contains(text(),'{label}')]",
#     ]
#     for sel in selectors:
#         try:
#             btn = WebDriverWait(drv, timeout).until(EC.element_to_be_clickable((By.XPATH, sel)))
#             drv.execute_script("arguments[0].scrollIntoView({block:'center'});", btn)
#             time.sleep(0.3)
#             drv.execute_script("arguments[0].click();", btn)
#             print(f"[OK] Da click '{label}'")
#             time.sleep(2)
#             return True
#         except Exception:
#             continue
#     # Fallback: tim tat ca button primary
#     try:
#         btns = drv.find_elements(By.XPATH, "//button[contains(@class,'primary')]")
#         for btn in reversed(btns):
#             txt = btn.text.strip()
#             if label.lower() in txt.lower():
#                 drv.execute_script("arguments[0].click();", btn)
#                 print(f"[OK] '{label}' fallback")
#                 time.sleep(2)
#                 return True
#     except Exception:
#         pass
#     print(f"[!] Khong tim thay nut '{label}'")
#     return False



# def add_hashtag_and_product(drv: webdriver.Chrome, sp_num: int) -> bool:
#     """
#     Luong chinh:
#     1. Them hashtag vao caption
#     2. Click '+ Add' -> cho 3s
#     3. Click Next lan 1 -> cho 3s
#     4. Click o 'Search products' -> nhap ten SP tu SP.csv
#     5. Cho 3s -> click icon kinh lup (fallback: Enter)
#     6. Cho 3s -> chon radio dau tien
#     7. Cho 3s -> Click Next lan 2
#     8. Cho 3s -> Click Add primary
#     """
#     print(f"\n{'_'*40}")
#     print(f"BUOC 4: Hashtag & san pham SP{sp_num}")
#     print(f"{'_'*40}")

#     # Doc ten san pham tu SP.csv theo so thu tu sp_num
#     product_name = read_product_name(SP_CSV_FILE, sp_num)

#     # 1. Them hashtag vao caption
#     add_hashtag(drv)
#     time.sleep(1)

#     # 2. Click '+ Add' -> cho 3s
#     click_add_link(drv)
#     time.sleep(3)

#     # 3. Click Next lan 1 -> cho 3s
#     print("[->] Click Next lan 1...")
#     try:
#         btn = WebDriverWait(drv, 10).until(EC.element_to_be_clickable((By.XPATH,
#             "//div[contains(@class,'TUXButton-label') and text()='Next']"
#         )))
#         drv.execute_script("arguments[0].click();", btn)
#         print("[OK] Click Next lan 1")
#     except Exception as e:
#         print(f"[!] Loi Next lan 1: {e}")
#         click_next_button(drv, "Next")
#     time.sleep(3)

#     # 4. Click vao o Search products va nhap ten san pham
#     if product_name:
#         print(f"[->] Tim o input 'Search products'...")
#         inp = None
#         for sel in [
#             "//input[@placeholder='Search products']",
#             "//input[contains(@class,'TUXTextInputCore-input') and @placeholder='Search products']",
#             "//input[contains(@class,'TUXTextInputCore-input') and contains(@placeholder,'Search')]",
#             "//input[contains(@class,'TUXTextInputCore-input') and contains(@placeholder,'Tim kiem')]",
#             "//input[contains(@class,'TUXTextInputCore-input')]",
#         ]:
#             try:
#                 el = WebDriverWait(drv, 6).until(EC.presence_of_element_located((By.XPATH, sel)))
#                 if el.is_displayed():
#                     inp = el
#                     print(f"[OK] Tim thay input: placeholder='{inp.get_attribute('placeholder')}'")
#                     break
#             except Exception:
#                 continue

#         if inp:
#             drv.execute_script("arguments[0].scrollIntoView({block:'center'});", inp)
#             time.sleep(0.3)
#             drv.execute_script("arguments[0].click();", inp)
#             time.sleep(0.3)
#             inp.click()
#             time.sleep(0.3)
#             inp.clear()
#             for ch in product_name:
#                 inp.send_keys(ch)
#                 time.sleep(0.04)
#             print(f"[OK] Da nhap: {product_name}")
#         else:
#             print("[!] Khong tim thay o input Search products")

#         # 5. Click ngay icon kinh lup (div.product-search-icon / TUXTextInputCore-trailingIconWrapper)
#         print("[->] Click icon kinh lup tim kiem...")
#         clicked_icon = False
#         for icon_sel in [
#             "//div[contains(@class,'product-search-icon')]",
#             "//div[contains(@class,'TUXTextInputCore-trailingIconWrapper')]",
#             "//*[contains(@class,'TUXTextInputCore-trailingIconWrapper')]",
#         ]:
#             try:
#                 icon = WebDriverWait(drv, 5).until(EC.element_to_be_clickable((By.XPATH, icon_sel)))
#                 drv.execute_script("arguments[0].scrollIntoView({block:'center'});", icon)
#                 drv.execute_script("arguments[0].click();", icon)
#                 print("[OK] Da click icon kinh lup")
#                 clicked_icon = True
#                 break
#             except Exception:
#                 continue
#         if not clicked_icon:
#             try:
#                 target = inp if inp else drv.find_element(By.XPATH,
#                     "//input[contains(@class,'TUXTextInputCore-input')]")
#                 target.send_keys(Keys.ENTER)
#                 print("[OK] Nhan Enter tim kiem (fallback)")
#             except Exception as e:
#                 print(f"[!] Khong tim kiem duoc: {e}")

#         # 6. Cho 3s -> chon radio dau tien (class TUXRadioStandalone-input)
#         print("[->] Cho 3s truoc khi chon radio...")
#         time.sleep(3)
#         print("[->] Chon radio san pham dau tien...")
#         selected = False
#         for sel in [
#             "(//input[contains(@class,'TUXRadioStandalone-input')])[1]",
#             "(//input[@type='radio'])[1]",
#             "(//div[contains(@class,'TUXRadio')])[1]",
#             "(//*[@role='radio'])[1]",
#         ]:
#             try:
#                 radio = WebDriverWait(drv, 8).until(EC.presence_of_element_located((By.XPATH, sel)))
#                 drv.execute_script("arguments[0].scrollIntoView({block:'center'});", radio)
#                 time.sleep(0.3)
#                 try:
#                     radio.click()
#                 except Exception:
#                     drv.execute_script("arguments[0].click();", radio)
#                 print("[OK] Da chon radio dau tien")
#                 selected = True
#                 break
#             except Exception:
#                 continue
#         if not selected:
#             print("[!] Khong tim thay radio")

#     # 7. Click nut Next goc duoi phai cua modal "Add product links"
#     print("[->] Tim va click nut Next goc phai man hinh (modal Add product links)...")
#     time.sleep(1)
#     clicked_next2 = False

#     # Uu tien: tim button Next nam cuoi cung trong DOM (goc phai modal)
#     next_selectors = [
#         # Button Next nam trong footer/bottom cua modal
#         "//div[contains(@class,'modal') or contains(@class,'Modal') or contains(@class,'dialog') or contains(@class,'Dialog')]"
#         "//button[contains(@class,'TUXButton--primary') and .//div[text()='Next']]",
#         # Lay button Next CUOI CUNG trong trang (goc phai)
#         "(//button[contains(@class,'TUXButton--primary') and .//div[contains(@class,'TUXButton-label') and text()='Next']])[last()]",
#         # Fallback: bat ky button Next primary nao
#         "(//button[contains(@class,'TUXButton--primary') and .//div[text()='Next']])[last()]",
#         # Fallback don gian hon
#         "(//button[.//div[text()='Next']])[last()]",
#     ]

#     deadline = time.time() + 20
#     while time.time() < deadline and not clicked_next2:
#         for sel in next_selectors:
#             try:
#                 btn = drv.find_element(By.XPATH, sel)
#                 if not btn.is_displayed():
#                     continue
#                 aria_disabled = btn.get_attribute("aria-disabled")
#                 print(f"[..] Tim thay Next, aria-disabled={aria_disabled}")
#                 if aria_disabled == "true":
#                     print("[..] Next con disabled, cho 1s...")
#                     time.sleep(1)
#                     break  # thu lai vong while
#                 # Click bang JS (tranh bi overlay che)
#                 drv.execute_script("arguments[0].scrollIntoView({block:'nearest'});", btn)
#                 time.sleep(0.3)
#                 drv.execute_script("arguments[0].click();", btn)
#                 print("[OK] Click button Next (goc phai) thanh cong")
#                 clicked_next2 = True
#                 break
#             except Exception:
#                 continue
#         if not clicked_next2:
#             time.sleep(1)

#     if not clicked_next2:
#         print("[!] Het timeout, khong click duoc Next lan 2")


#     # 8. Cho 3s -> Click nut Add primary
#     print("[->] Cho 3s truoc khi Click Add...")
#     time.sleep(3)
#     print("[->] Click nut Add (primary)...")
#     clicked_add = False
#     for sel in [
#         "//button[contains(@class,'TUXButton--primary') and .//div[contains(@class,'TUXButton-label') and text()='Add']]",
#         "//button[contains(@class,'primary') and .//div[text()='Add']]",
#         "//button[.//div[contains(@class,'TUXButton-label') and text()='Add']]",
#     ]:
#         try:
#             btn = WebDriverWait(drv, 8).until(EC.element_to_be_clickable((By.XPATH, sel)))
#             drv.execute_script("arguments[0].scrollIntoView({block:'center'});", btn)
#             drv.execute_script("arguments[0].click();", btn)
#             print("[OK] Da click nut Add!")
#             clicked_add = True
#             break
#         except Exception:
#             continue
#     if not clicked_add:
#         print("[!] Khong tim thay nut Add primary")
#     time.sleep(2)

#     print(f"[OK] Xong buoc 4 SP{sp_num}")
#     return True

"""
FILE 4: Thêm hashtag và liên kết sản phẩm
Trình duyệt: Google Chrome
"""

import csv
import time
import os
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.common.keys import Keys

# ============================================================
SP_CSV_FILE = os.path.join(os.path.dirname(__file__), "SP.csv")
HASHTAGS = "#viral #trending #fyp #quanao #review #clothes #muahe #vay #matme"
WAIT_TIMEOUT = 30
# ============================================================


def dismiss_overlay(drv):
    """Dong popup tutorial/overlay cua TikTok neu co."""
    try:
        # Bam ESC de dong overlay
        from selenium.webdriver.common.keys import Keys as K
        drv.find_element('tag name', 'body').send_keys(K.ESCAPE)
        time.sleep(0.5)
    except Exception:
        pass
    try:
        # Click nut X hoac Skip hoac Got it
        for sel in [
            "//*[@data-test-id='overlay' or contains(@class,'joyride')]",
            "//button[contains(text(),'Got it') or contains(text(),'Skip') or contains(text(),'Close')]",
            "//*[@aria-label='Close' or @aria-label='Dong']",
        ]:
            els = drv.find_elements('xpath', sel)
            if els:
                try:
                    drv.execute_script("arguments[0].remove();", els[0])
                except Exception:
                    pass
    except Exception:
        pass
    # Xoa overlay bang JS
    try:
        drv.execute_script("""
            var overlays = document.querySelectorAll(
                '[data-test-id="overlay"], .react-joyride__overlay, [class*="joyride"]');
            overlays.forEach(function(el) { el.remove(); });
        """)
        time.sleep(0.3)
    except Exception:
        pass

driver: webdriver.Chrome = None
sp_index: int = 1


def read_product_name(sp_csv: str, sp_number: int) -> str:
    try:
        with open(sp_csv, newline='', encoding='utf-8-sig') as f:
            rows = list(csv.reader(f))
        start = 1 if rows and rows[0][0].lower().strip() in ['product_name','tên sản phẩm','name','sp'] else 0
        data = rows[start:]
        if sp_number <= len(data):
            name = data[sp_number - 1][0].strip()
            print(f"[✓] Sản phẩm SP{sp_number}: {name}")
            return name
        print(f"[!] SP{sp_number} không có trong SP.csv")
        return ""
    except Exception as e:
        print(f"[✗] Lỗi đọc SP.csv: {e}")
        return ""


def safe_click(drv, by, selector, timeout=WAIT_TIMEOUT):
    el = WebDriverWait(drv, timeout).until(EC.element_to_be_clickable((by, selector)))
    drv.execute_script("arguments[0].scrollIntoView({block:'center'});", el)
    time.sleep(0.3)
    el.click()
    return el


def add_hashtag(drv: webdriver.Chrome):
    print("[→] Thêm hashtag...")
    selectors = [
        "//div[@contenteditable='true'][1]",
        "//div[@data-e2e='caption-input']",
        "//*[contains(@class,'TUXText') and @contenteditable]",
        "//*[@contenteditable='true']",
    ]
    caption = None
    for sel in selectors:
        try:
            caption = WebDriverWait(drv, 5).until(EC.element_to_be_clickable((By.XPATH, sel)))
            break
        except Exception:
            continue

    if caption is None:
        els = drv.find_elements(By.XPATH, "//*[@contenteditable='true']")
        caption = els[0] if els else None

    if caption:
        dismiss_overlay(drv)
        drv.execute_script("arguments[0].scrollIntoView({block:'center'});", caption)
        time.sleep(0.5)
        # Dung JS click de tranh bi overlay chan
        drv.execute_script("arguments[0].click();", caption)
        time.sleep(0.5)
        caption.send_keys(Keys.END)
        caption.send_keys(f" {HASHTAGS}")
        print(f"[OK] Da them hashtag: {HASHTAGS}")
        return True
    print("[✗] Không tìm thấy ô mô tả")
    return False


def click_add_link(drv: webdriver.Chrome):
    print("[->] Click '+ Add' link...")
    drv.execute_script("window.scrollTo(0, document.body.scrollHeight);")
    time.sleep(1)
    selectors = [
        # Chinh xac theo HTML: Button__root--type-neutral chua chu Add
        "//button[contains(@class,'Button__root--type-neutral') and .//div[contains(@class,'Button__content') and contains(text(),'Add')]]",
        # data-icon=Plus ben canh chu Add
        "//button[contains(@class,'Button__root') and .//*[@data-icon='Plus'] and .//div[contains(@class,'Button__content')]]",
        # Don gian hon: button co Plus icon va text Add
        "//button[@data-type='neutral' and .//div[contains(@class,'Button__content')]]",
        # Fallback
        "//button[.//div[contains(@class,'Button__content') and contains(.,'Add')]]",
        "//*[@data-e2e='add-link-btn']",
    ]
    for sel in selectors:
        try:
            btn = WebDriverWait(drv, 5).until(EC.element_to_be_clickable((By.XPATH, sel)))
            drv.execute_script("arguments[0].scrollIntoView({block:'center'});", btn)
            drv.execute_script("arguments[0].click();", btn)
            print("[OK] Da click '+ Add'")
            return True
        except Exception:
            continue
    print("[!] Khong tim thay '+ Add'")
    return False


def click_next_red(drv: webdriver.Chrome, timeout=20):
    print("[→] Click 'Tiếp'...")
    selectors = [
        "//*[contains(@class,'TUXButton-label') and (contains(text(),'Tiếp') or contains(text(),'Next'))]",
        "//button[contains(@class,'primary')]//*[contains(text(),'Tiếp') or contains(text(),'Next')]",
    ]
    for sel in selectors:
        try:
            btn = WebDriverWait(drv, 5).until(EC.element_to_be_clickable((By.XPATH, sel)))
            drv.execute_script("arguments[0].scrollIntoView({block:'center'});", btn)
            btn.click()
            print("[✓] Đã click 'Tiếp'")
            return True
        except Exception:
            continue
    # Fallback
    btns = drv.find_elements(By.XPATH, "//*[contains(@class,'TUXButton-label')]")
    for btn in reversed(btns):
        if 'tiếp' in btn.text.lower() or 'next' in btn.text.lower():
            btn.click()
            print("[✓] Đã click 'Tiếp' (fallback)")
            return True
    print("[!] Không tìm thấy 'Tiếp'")
    return False


def search_product(drv: webdriver.Chrome, product_name: str):
    print(f"[→] Nhập sản phẩm: {product_name}")
    selectors = [
        "//input[contains(@class,'TUXTextInputCore-input')]",
        "//input[contains(@placeholder,'Tìm kiếm') or contains(@placeholder,'Search')]",
        "//input[@type='search']",
    ]
    for sel in selectors:
        try:
            inp = WebDriverWait(drv, 8).until(EC.element_to_be_clickable((By.XPATH, sel)))
            drv.execute_script("arguments[0].scrollIntoView({block:'center'});", inp)
            inp.click()
            inp.clear()
            inp.send_keys(product_name)
            print(f"[✓] Đã nhập: {product_name}")
            return True
        except Exception:
            continue
    print("[✗] Không tìm thấy ô tìm kiếm")
    return False


def click_search_icon(drv: webdriver.Chrome):
    print("[→] Click icon tìm kiếm...")
    selectors = [
        "//*[contains(@class,'TUXTextInputCore-trailingIconWrapper')]",
        "//*[@aria-label='search' or @aria-label='Tìm kiếm']",
    ]
    for sel in selectors:
        try:
            icon = WebDriverWait(drv, 8).until(EC.element_to_be_clickable((By.XPATH, sel)))
            icon.click()
            print("[✓] Đã click kính lúp")
            return True
        except Exception:
            continue
    # Fallback: nhấn Enter
    inps = drv.find_elements(By.XPATH, "//input[contains(@class,'TUXTextInputCore-input')]")
    if inps:
        inps[-1].send_keys(Keys.ENTER)
        print("[✓] Nhấn Enter tìm kiếm")
        return True
    return False


def select_first_radio(drv: webdriver.Chrome):
    print("[→] Chọn sản phẩm đầu tiên...")
    selectors = [
        "(//div[contains(@class,'TUXRadio')])[1]",
        "(//input[@type='radio'])[1]",
        "(//*[@role='radio'])[1]",
    ]
    for sel in selectors:
        try:
            radio = WebDriverWait(drv, 8).until(EC.presence_of_element_located((By.XPATH, sel)))
            drv.execute_script("arguments[0].scrollIntoView({block:'center'});", radio)
            try:
                radio.click()
            except Exception:
                drv.execute_script("arguments[0].click();", radio)
            try:
                drv.execute_script("arguments[0].checked = true;", radio)
            except Exception:
                pass
            print("[✓] Đã chọn radio")
            return True
        except Exception:
            continue
    print("[!] Không tìm thấy radio")
    return False


def click_add_button(drv: webdriver.Chrome):
    print("[→] Click 'Thêm'...")
    selectors = [
        "//*[contains(@class,'TUXButton-label') and (contains(text(),'Thêm') or contains(text(),'Add'))]",
        "//button[contains(text(),'Thêm') or contains(text(),'Add')]",
    ]
    for sel in selectors:
        try:
            btn = WebDriverWait(drv, 8).until(EC.element_to_be_clickable((By.XPATH, sel)))
            drv.execute_script("arguments[0].scrollIntoView({block:'center'});", btn)
            btn.click()
            print("[✓] Đã click 'Thêm'")
            return True
        except Exception:
            continue
    print("[!] Không tìm thấy 'Thêm'")
    return False


def click_next_button(drv: webdriver.Chrome, label="Next", timeout=15):
    """Click nut Next / Tiep bat ky."""
    print(f"[->] Click nut '{label}'...")
    selectors = [
        f"//button[contains(@class,'Button__root--type-primary') and .//span[text()='{label}']]",
        f"//button[contains(@class,'primary') and .//span[contains(text(),'{label}')]]",
        f"//button[.//span[text()='{label}']]",
        f"//button[contains(text(),'{label}')]",
        f"//*[contains(@class,'TUXButton-label') and contains(text(),'{label}')]",
    ]
    for sel in selectors:
        try:
            btn = WebDriverWait(drv, timeout).until(EC.element_to_be_clickable((By.XPATH, sel)))
            drv.execute_script("arguments[0].scrollIntoView({block:'center'});", btn)
            time.sleep(0.3)
            drv.execute_script("arguments[0].click();", btn)
            print(f"[OK] Da click '{label}'")
            time.sleep(2)
            return True
        except Exception:
            continue
    # Fallback: tim tat ca button primary
    try:
        btns = drv.find_elements(By.XPATH, "//button[contains(@class,'primary')]")
        for btn in reversed(btns):
            txt = btn.text.strip()
            if label.lower() in txt.lower():
                drv.execute_script("arguments[0].click();", btn)
                print(f"[OK] '{label}' fallback")
                time.sleep(2)
                return True
    except Exception:
        pass
    print(f"[!] Khong tim thay nut '{label}'")
    return False



def add_hashtag_and_product(drv: webdriver.Chrome, sp_num: int) -> bool:
    """
    Luong chinh:
    1. Them hashtag vao caption
    2. Click '+ Add' -> cho 3s
    3. Click Next lan 1 -> cho 3s
    4. Click o 'Search products' -> nhap ten SP tu SP.csv
    5. Cho 3s -> click icon kinh lup (fallback: Enter)
    6. Cho 3s -> chon radio dau tien
    7. Cho 3s -> Click Next lan 2
    8. Cho 3s -> Click Add primary
    """
    print(f"\n{'_'*40}")
    print(f"BUOC 4: Hashtag & san pham SP{sp_num}")
    print(f"{'_'*40}")

    # Doc ten san pham tu SP.csv theo so thu tu sp_num
    product_name = read_product_name(SP_CSV_FILE, sp_num)

    # 1. Them hashtag vao caption
    add_hashtag(drv)
    time.sleep(1)

    # 2. Click '+ Add' -> cho 3s
    click_add_link(drv)
    time.sleep(3)

    # 3. Click Next lan 1 -> cho 3s
    print("[->] Click Next lan 1...")
    try:
        btn = WebDriverWait(drv, 10).until(EC.element_to_be_clickable((By.XPATH,
            "//div[contains(@class,'TUXButton-label') and text()='Next']"
        )))
        drv.execute_script("arguments[0].click();", btn)
        print("[OK] Click Next lan 1")
    except Exception as e:
        print(f"[!] Loi Next lan 1: {e}")
        click_next_button(drv, "Next")
    time.sleep(3)

    # 4. Click vao o Search products va nhap ten san pham
    if product_name:
        print(f"[->] Tim o input 'Search products'...")
        inp = None
        for sel in [
            "//input[@placeholder='Search products']",
            "//input[contains(@class,'TUXTextInputCore-input') and @placeholder='Search products']",
            "//input[contains(@class,'TUXTextInputCore-input') and contains(@placeholder,'Search')]",
            "//input[contains(@class,'TUXTextInputCore-input') and contains(@placeholder,'Tim kiem')]",
            "//input[contains(@class,'TUXTextInputCore-input')]",
        ]:
            try:
                el = WebDriverWait(drv, 6).until(EC.presence_of_element_located((By.XPATH, sel)))
                if el.is_displayed():
                    inp = el
                    print(f"[OK] Tim thay input: placeholder='{inp.get_attribute('placeholder')}'")
                    break
            except Exception:
                continue

        if inp:
            drv.execute_script("arguments[0].scrollIntoView({block:'center'});", inp)
            time.sleep(0.3)
            drv.execute_script("arguments[0].click();", inp)
            time.sleep(0.3)
            inp.click()
            time.sleep(0.3)
            inp.clear()
            for ch in product_name:
                inp.send_keys(ch)
                time.sleep(0.04)
            print(f"[OK] Da nhap: {product_name}")
        else:
            print("[!] Khong tim thay o input Search products")

        # 5. Click ngay icon kinh lup (div.product-search-icon / TUXTextInputCore-trailingIconWrapper)
        print("[->] Click icon kinh lup tim kiem...")
        clicked_icon = False
        for icon_sel in [
            "//div[contains(@class,'product-search-icon')]",
            "//div[contains(@class,'TUXTextInputCore-trailingIconWrapper')]",
            "//*[contains(@class,'TUXTextInputCore-trailingIconWrapper')]",
        ]:
            try:
                icon = WebDriverWait(drv, 5).until(EC.element_to_be_clickable((By.XPATH, icon_sel)))
                drv.execute_script("arguments[0].scrollIntoView({block:'center'});", icon)
                drv.execute_script("arguments[0].click();", icon)
                print("[OK] Da click icon kinh lup")
                clicked_icon = True
                break
            except Exception:
                continue
        if not clicked_icon:
            try:
                target = inp if inp else drv.find_element(By.XPATH,
                    "//input[contains(@class,'TUXTextInputCore-input')]")
                target.send_keys(Keys.ENTER)
                print("[OK] Nhan Enter tim kiem (fallback)")
            except Exception as e:
                print(f"[!] Khong tim kiem duoc: {e}")

        # 6. Cho 3s -> chon radio dau tien (class TUXRadioStandalone-input)
        print("[->] Cho 3s truoc khi chon radio...")
        time.sleep(3)
        print("[->] Chon radio san pham dau tien...")
        selected = False
        for sel in [
            "(//input[contains(@class,'TUXRadioStandalone-input')])[1]",
            "(//input[@type='radio'])[1]",
            "(//div[contains(@class,'TUXRadio')])[1]",
            "(//*[@role='radio'])[1]",
        ]:
            try:
                radio = WebDriverWait(drv, 8).until(EC.presence_of_element_located((By.XPATH, sel)))
                drv.execute_script("arguments[0].scrollIntoView({block:'center'});", radio)
                time.sleep(0.3)
                try:
                    radio.click()
                except Exception:
                    drv.execute_script("arguments[0].click();", radio)
                print("[OK] Da chon radio dau tien")
                selected = True
                break
            except Exception:
                continue
        if not selected:
            print("[!] Khong tim thay radio")

    # 7. Click nut Next goc duoi phai modal
    print("[->] Tim tat ca button Next de debug va click...")
    time.sleep(1)
    clicked_next2 = False

    # DEBUG: in ra tat ca buttons dang hien thi
    try:
        all_btns = drv.find_elements(By.XPATH, "//button")
        print(f"[DEBUG] Tong button: {len(all_btns)}")
        for i, b in enumerate(all_btns):
            try:
                if b.is_displayed():
                    cls = (b.get_attribute("class") or "")[:70]
                    txt = b.text.strip()[:30]
                    dis = b.get_attribute("aria-disabled")
                    print(f"  [b{i}] text='{txt}' aria-disabled={dis} class={cls}")
            except Exception:
                pass
    except Exception as ex:
        print(f"[DEBUG ERR] {ex}")

    deadline = time.time() + 20
    while time.time() < deadline and not clicked_next2:
        try:
            all_btns = drv.find_elements(By.XPATH, "//button")
            next_btns = [b for b in all_btns
                         if b.is_displayed() and "next" in (b.text or "").lower()]
            print(f"[..] Co {len(next_btns)} button 'Next' hien thi")
            if not next_btns:
                time.sleep(1)
                continue
            btn = next_btns[-1]  # lay cuoi cung = goc phai
            aria_dis = btn.get_attribute("aria-disabled")
            print(f"[..] Next[-1] aria-disabled={aria_dis}")
            if aria_dis == "true":
                time.sleep(1)
                continue
            # Thu click truc tiep truoc
            try:
                btn.click()
                print("[OK] Click Next truc tiep OK")
                clicked_next2 = True
            except Exception:
                try:
                    drv.execute_script("arguments[0].click();", btn)
                    print("[OK] Click Next JS OK")
                    clicked_next2 = True
                except Exception as e2:
                    print(f"[!] Click Next that bai: {e2}")
                    time.sleep(1)
        except Exception as ex:
            print(f"[!] Loi: {ex}")
            time.sleep(1)

    if not clicked_next2:
        print("[!] Het timeout, khong click duoc Next lan 2")


    # 8. Cho 3s -> Click nut Add primary
    print("[->] Cho 3s truoc khi Click Add...")
    time.sleep(3)
    print("[->] Click nut Add (primary)...")
    clicked_add = False
    for sel in [
        "//button[contains(@class,'TUXButton--primary') and .//div[contains(@class,'TUXButton-label') and text()='Add']]",
        "//button[contains(@class,'primary') and .//div[text()='Add']]",
        "//button[.//div[contains(@class,'TUXButton-label') and text()='Add']]",
    ]:
        try:
            btn = WebDriverWait(drv, 8).until(EC.element_to_be_clickable((By.XPATH, sel)))
            drv.execute_script("arguments[0].scrollIntoView({block:'center'});", btn)
            drv.execute_script("arguments[0].click();", btn)
            print("[OK] Da click nut Add!")
            clicked_add = True
            break
        except Exception:
            continue
    if not clicked_add:
        print("[!] Khong tim thay nut Add primary")
    time.sleep(2)

    print(f"[OK] Xong buoc 4 SP{sp_num}")
    return True