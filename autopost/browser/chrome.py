"""Own one Chrome session backed by a given profile directory."""
import os
from contextlib import suppress

from selenium import webdriver
from selenium.common.exceptions import (
    InvalidSessionIdException, NoSuchWindowException, SessionNotCreatedException, WebDriverException,
)
from selenium.webdriver.chrome.service import Service


class Chrome:
    def __init__(self, profile, driver_path):
        self.profile = profile
        self.driver_path = driver_path
        self.driver = None

    def open(self):
        if self.driver is not None:
            try:
                self.driver.switch_to.window(self.driver.window_handles[0])
                return self.driver
            except (IndexError, InvalidSessionIdException, NoSuchWindowException):
                self.close()
        options = webdriver.ChromeOptions()
        options.add_argument(f"--user-data-dir={self.profile}")
        options.add_argument("--lang=en-US")
        options.add_argument("--no-first-run")
        options.add_experimental_option("prefs", {
            "credentials_enable_service": False,
            "profile.password_manager_enabled": False,
            "intl.accept_languages": "en-US,en,vi",
        })
        os.environ.setdefault("SE_SKIP_DRIVER_IN_PATH", "true")
        os.environ.setdefault("SE_TIMEOUT", "30")
        service = Service()
        if self.driver_path.is_file():
            service = Service(executable_path=str(self.driver_path))
        try:
            self.driver = webdriver.Chrome(options=options, service=service)
        except SessionNotCreatedException as exc:
            if not self.driver_path.is_file() or "only supports Chrome version" not in (exc.msg or ""):
                raise
            self.driver = webdriver.Chrome(options=options, service=Service())
        self.driver.set_page_load_timeout(45)
        return self.driver

    def close(self):
        if self.driver is not None:
            with suppress(WebDriverException):
                self.driver.quit()
            self.driver = None


class BrowserProfiles:
    def __init__(self, data_dir):
        self.data_dir = data_dir
        self.account_id = None
        self.chrome = None

    def for_account(self, account_id, account_key):
        if account_id != self.account_id:
            self.close()
            profile = self.data_dir / "chrome" if account_id == 1 else self.data_dir / "profiles" / account_key
            self.chrome = Chrome(profile, self.data_dir / "chromedriver.exe")
            self.account_id = account_id
        return self.chrome

    def close(self):
        if self.chrome is not None:
            self.chrome.close()
