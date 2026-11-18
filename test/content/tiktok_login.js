/**
 * Content Script hỗ trợ điền thông tin đăng nhập TikTok tùy chọn
 * (chỉ thực thi khi người dùng chủ động cấu hình Tự đăng nhập cho kênh trong Extension).
 * Kế thừa từ autopost/platforms/tiktok.py & srcold/2_login_tiktok.py.
 */
(() => {
  if (window.__AUTOPOST_TIKTOK_LOGIN_LOADED__) return;
  window.__AUTOPOST_TIKTOK_LOGIN_LOADED__ = true;

  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

  function isVisible(el) {
    if (!el) return false;
    const style = window.getComputedStyle(el);
    if (style.display === "none" || style.visibility === "hidden" || Number(style.opacity) === 0) {
      return false;
    }
    const rect = el.getBoundingClientRect();
    return rect.width > 0 && rect.height > 0;
  }

  function setReactInputValue(input, value) {
    input.focus();
    const descriptor = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value");
    if (descriptor && descriptor.set) {
      descriptor.set.call(input, value);
    } else {
      input.value = value;
    }
    input.dispatchEvent(new Event("input", { bubbles: true }));
    input.dispatchEvent(new Event("change", { bubbles: true }));
  }

  async function waitForSelector(selectors, timeoutMs = 15000) {
    const deadline = Date.now() + timeoutMs;
    while (Date.now() < deadline) {
      for (const sel of selectors) {
        const nodes = document.querySelectorAll(sel);
        for (const n of nodes) {
          if (isVisible(n) && !n.disabled && n.getAttribute("aria-disabled") !== "true") {
            return n;
          }
        }
      }
      await sleep(300);
    }
    return null;
  }

  async function autoFillLogin(username, password) {
    if (!username || !password) {
      return { ok: false, error: "Chưa cấu hình tài khoản/mật khẩu tự đăng nhập." };
    }

    // Xử lý cookie banner nếu che nút đăng nhập
    try {
      const cookieShadow = document.querySelector("tiktok-cookie-banner")?.shadowRoot;
      if (cookieShadow) {
        const btns = cookieShadow.querySelectorAll("button");
        if (btns.length) btns[btns.length - 1].click();
      }
    } catch (_) {}

    const userField = await waitForSelector(
      [
        "input[name='username']",
        "input[placeholder*='Email' i]",
        "input[placeholder*=' TikTok ID' i]",
        "input[type='text']"
      ],
      15000
    );

    const passField = await waitForSelector(["input[type='password']"], 12000);

    if (!userField || !passField) {
      return {
        ok: false,
        error: "Không tìm thấy ô nhập Email/Mật khẩu trên trang đăng nhập TikTok."
      };
    }

    setReactInputValue(userField, username);
    await sleep(450);
    setReactInputValue(passField, password);
    await sleep(500);

    const submitBtn = await waitForSelector(
      [
        "button[data-e2e='login-button']",
        "button[type='submit']"
      ],
      8000
    );

    if (!submitBtn) {
      return { ok: false, error: "Không tìm thấy nút Đăng nhập." };
    }

    submitBtn.click();

    // Chờ chuyển trang hoặc người dùng giải CAPTCHA (tối đa 45s như 2_login_tiktok.py)
    const waitDeadline = Date.now() + 45000;
    while (Date.now() < waitDeadline) {
      await sleep(1500);
      if (!location.pathname.toLowerCase().includes("/login")) {
        return { ok: true };
      }
    }

    return {
      ok: false,
      needsCaptcha: true,
      error: "TikTok yêu cầu xác minh CAPTCHA/OTP. Hãy hoàn tất trong trình duyệt GPMLogin rồi bấm Start."
    };
  }

  chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
    if (!msg || typeof msg !== "object") return false;
    if (msg.type === "PING_LOGIN") {
      sendResponse({ ok: true, url: location.href });
      return false;
    }
    if (msg.type === "AUTO_FILL_LOGIN") {
      autoFillLogin(msg.username, msg.password)
        .then(sendResponse)
        .catch((err) => sendResponse({ ok: false, error: err?.message || String(err) }));
      return true;
    }
    return false;
  });
})();
