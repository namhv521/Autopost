"""TikTok Studio automation adapted from srcold scripts 2–5."""
from selenium.common.exceptions import TimeoutException, WebDriverException
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait

from autopost.platforms import LoginRequired, Unconfirmed

LOGIN = "https://www.tiktok.com/login"
UPLOAD = "https://www.tiktok.com/tiktokstudio/upload"
STUDIO = "https://www.tiktok.com/tiktokstudio/content"
FILE_INPUT = "input[type=file]"
CAPTION = "[data-e2e='caption-input'][contenteditable=true], [data-e2e='caption-input'] [contenteditable=true]"
POST = (
    "//button[(@data-e2e='post-btn' or normalize-space(.)='Post' "
    "or normalize-space(.)='Đăng') and not(ancestor::*[@role='dialog'])]"
)
SUCCESS = (
    "//*[normalize-space(text())='Your video has been uploaded' "
    "or normalize-space(text())='Your video has been posted' "
    "or normalize-space(text())='Video posted' or normalize-space(text())='Video posted!' "
    "or normalize-space(text())='Video đã được đăng']"
)


def visible(driver, by, selector, enabled=False):
    return next(
        (element for element in driver.find_elements(by, selector)
         if element.is_displayed() and
         (not enabled or (element.is_enabled() and element.get_attribute("aria-disabled") != "true"))),
        None,
    )


class TikTok:
    def __init__(self, chrome):
        self.chrome = chrome

    def open_login(self):
        self.chrome.open().get(LOGIN)

    def open_studio(self):
        self.chrome.open().get(STUDIO)

    def upload_page(self):
        driver = self.chrome.open()
        driver.get(UPLOAD)

        def file_input(drv):
            if "/login" in drv.current_url:
                raise LoginRequired("Phiên TikTok cần đăng nhập. Đăng nhập trong Chrome rồi bấm Kiểm tra phiên.")
            return next(iter(drv.find_elements(By.CSS_SELECTOR, FILE_INPUT)), None)

        try:
            field = WebDriverWait(driver, 30).until(file_input)
        except TimeoutException as exc:
            raise LoginRequired(
                "Không thấy ô tải video TikTok Studio. Kiểm tra Chrome, rồi bấm Kiểm tra phiên."
            ) from exc
        return driver, field

    def check_login(self):
        self.upload_page()

    def publish(self, path, caption, progress):
        if not path.is_file() or path.stat().st_size == 0:
            raise RuntimeError("Video không còn ở đường dẫn đã chọn hoặc tệp rỗng.")
        driver, field = self.upload_page()
        progress("Đang tải video lên TikTok Studio…")
        field.send_keys(str(path))

        try:
            editor = WebDriverWait(driver, 180).until(
                lambda drv: visible(drv, By.CSS_SELECTOR, CAPTION, enabled=True)
                or visible(drv, By.CSS_SELECTOR, "[contenteditable=true]", enabled=True)
            )
            editor.click()
            editor.send_keys(Keys.CONTROL, "a")
            editor.send_keys(Keys.BACKSPACE)
            if caption:
                for index, line in enumerate(caption.split("\n")):
                    if index:
                        editor.send_keys(Keys.SHIFT, Keys.ENTER)
                    if line:
                        driver.execute_cdp_cmd("Input.insertText", {"text": line})
            button = WebDriverWait(driver, 300).until(
                lambda drv: visible(drv, By.XPATH, POST, enabled=True)
            )
        except TimeoutException as exc:
            raise RuntimeError("TikTok Studio chưa sẵn sàng đăng. Kiểm tra upload và cảnh báo trong Chrome.") from exc

        progress("Đang chờ TikTok phản hồi. Nếu có hộp xác nhận, xem trong Chrome.")
        try:
            button.click()
            WebDriverWait(driver, 45).until(
                lambda drv: "/tiktokstudio/content" in drv.current_url
                or visible(drv, By.XPATH, SUCCESS)
            )
        except WebDriverException as exc:
            raise Unconfirmed(
                "Đã tới bước gửi bài. Kiểm tra TikTok Studio trước khi tạo lại bài để tránh trùng."
            ) from exc
