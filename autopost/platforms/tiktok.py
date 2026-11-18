"""TikTok Studio automation adapted from srcold scripts 2–5."""
import re
import time
from urllib.parse import urlsplit

from selenium.common.exceptions import TimeoutException, WebDriverException
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait

from autopost.platforms import LoginRequired, Unconfirmed
from autopost.platforms import analytics as analytics

LOGIN = "https://www.tiktok.com/login"
PASSWORD_LOGIN = LOGIN + "/phone-or-email/email"
UPLOAD = "https://www.tiktok.com/tiktokstudio/upload"
STUDIO = "https://www.tiktok.com/tiktokstudio/content"
ANALYTICS = "https://www.tiktok.com/tiktokstudio/analytics/overview"
ANALYTICS_CONTENT = "https://www.tiktok.com/tiktokstudio/analytics/content"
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

    def login_with_password(self, username, password):
        driver = self.chrome.open()
        driver.get(PASSWORD_LOGIN)
        wait = WebDriverWait(driver, 15)
        try:
            def login_field(drv, selector):
                if urlsplit(drv.current_url).hostname != "www.tiktok.com":
                    raise LoginRequired("TikTok đã chuyển trang đăng nhập. Hãy hoàn tất trong Chrome.")
                return visible(drv, By.CSS_SELECTOR, selector, enabled=True)

            user_field = wait.until(lambda drv: login_field(drv, "input[name='username']"))
            password_field = wait.until(lambda drv: login_field(drv, "input[type='password']"))
            user_field.clear()
            user_field.send_keys(username)
            password_field.clear()
            password_field.send_keys(password)
            wait.until(lambda drv: login_field(drv, "button[data-e2e='login-button'], button[type='submit']")).click()
            WebDriverWait(driver, 25).until(lambda drv: "/login" not in urlsplit(drv.current_url).path)
        except TimeoutException as exc:
            raise LoginRequired("TikTok chưa hoàn tất đăng nhập. Kiểm tra mật khẩu hoặc xác minh trong Chrome rồi bấm Start.") from exc
        self.check_login()

    def open_studio(self):
        self.chrome.open().get(STUDIO)

    def open_analytics(self):
        self.chrome.open().get(ANALYTICS)

    def _analytics_snapshot(self, driver):
        return driver.execute_script(analytics.SNAPSHOT_JS)

    def _analytics_ready(self, driver):
        def ready(drv):
            if "/login" in urlsplit(drv.current_url).path:
                raise LoginRequired(
                    "Phiên TikTok cần đăng nhập. Đăng nhập trong Chrome rồi bấm Start để tải số liệu."
                )
            try:
                text = drv.execute_script("return (document.body && (document.body.innerText || '')) || ''")
            except WebDriverException:
                return False
            low = text.lower()
            return (any(word in low for word in ("analytics", "lượt xem", "video views", "total views"))
                    and re.search(r"\d", text))

        try:
            WebDriverWait(driver, 45).until(ready)
        except TimeoutException as exc:
            raise RuntimeError(
                "Không đọc được số liệu TikTok Analytics. Hãy bấm Mở TikTok Analytics "
                "và kiểm tra đăng nhập trong Chrome rồi thử lại."
            ) from exc

    def _scroll_rows(self, driver, rounds=4):
        driver.execute_script("window.scrollTo(0, document.body.scrollHeight)")
        time.sleep(1.0)
        for _ in range(rounds):
            driver.execute_script("window.scrollBy(0, 2200)")
            time.sleep(0.7)

    def analytics(self, progress):
        driver = self.chrome.open()
        progress("Đang mở TikTok Analytics…")
        driver.get(ANALYTICS)
        self._analytics_ready(driver)

        overview = self._analytics_snapshot(driver)
        result = analytics.parse_snapshot(overview, include_total=True)
        result["url"] = overview.get("url", ANALYTICS)

        progress("Đang đọc lượt xem từng video…")
        clicked = driver.execute_script(analytics.CLICK_TEXT_JS, ["Content", "Nội dung", "Video", "Bài viết"])
        if clicked:
            time.sleep(2.5)
            self._scroll_rows(driver, 4)
        else:
            driver.get(ANALYTICS_CONTENT)
            try:
                self._analytics_ready(driver)
            except RuntimeError:
                pass
            self._scroll_rows(driver, 4)

        content = self._analytics_snapshot(driver)
        content_result = analytics.parse_snapshot(content, include_total=False)
        if content_result["videos"]:
            result["videos"] = content_result["videos"]
        if content_result["daily"] and not result["daily"]:
            result["daily"] = content_result["daily"]

        if result["total_views"] is None and result["videos"]:
            result["total_views"] = sum(item["views"] for item in result["videos"])
            result["note"] = "Tổng lượt xem được tính từ danh sách video đang hiển thị."
        elif result["total_views"] is not None:
            result["note"] = "Số liệu do TikTok Studio cung cấp."
        return result

    def upload_page(self):
        driver = self.chrome.open()
        driver.get(UPLOAD)

        def file_input(drv):
            if "/login" in drv.current_url:
                raise LoginRequired("Phiên TikTok cần đăng nhập. Đăng nhập trong Chrome rồi bấm Start.")
            return next(iter(drv.find_elements(By.CSS_SELECTOR, FILE_INPUT)), None)

        try:
            field = WebDriverWait(driver, 30).until(file_input)
        except TimeoutException as exc:
            raise LoginRequired(
                "Không thấy ô tải video TikTok Studio. Kiểm tra Chrome, rồi bấm Start."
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
