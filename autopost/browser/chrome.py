"""Own one Chrome session backed by a given profile directory."""
import os
from contextlib import suppress

from selenium import webdriver
from selenium.common.exceptions import InvalidSessionIdException, NoSuchWindowException, WebDriverException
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
        self.driver = webdriver.Chrome(options=options, service=service)
        self.driver.set_page_load_timeout(45)
        return self.driver

    def close(self):
        if self.driver is not None:
            with suppress(WebDriverException):
                self.driver.quit()
            self.driver = None
