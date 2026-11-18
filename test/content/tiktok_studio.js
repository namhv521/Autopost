/**
 * Content Script chính trên TikTok Studio (https://www.tiktok.com/tiktokstudio/*):
 * 1. Nhận stream file video dung lượng lớn từ Background Service Worker qua Port.
 * 2. Xác thực DOM trước khi tương tác, dọn banner cookie / popup hướng dẫn (joyride).
 * 3. Tự động nạp video -> điền Caption & Hashtag -> Gắn giỏ hàng TikTok Shop (tùy chọn Có hoặc Không)
 *    -> Đặt lịch hẹn giờ gốc TikTok Studio (Ngày + Giờ + Phút bội số 5) hoặc Đăng ngay!
 * 4. Tích hợp Thanh Trợ Lý Nổi (Floating Studio Companion) bằng Shadow DOM phục vụ chế độ Bán tự động 1-Click.
 *
 * Kế thừa & nâng cấp toàn diện từ:
 * - autopost/platforms/tiktok.py
 * - srcold/3_select_video.py
 * - srcold/4_add_hashtag_product.py
 * - srcold/5_schedule_post.py
 * - PRD.md & SPEC.md
 */
(() => {
  if (window.__AUTOPOST_TIKTOK_STUDIO_LOADED__) return;
  window.__AUTOPOST_TIKTOK_STUDIO_LOADED__ = true;

  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

  /* ============================================================================
   * TIỆN ÍCH KIỂM TRA & TƯƠNG TÁC DOM AN TOÀN
   * ========================================================================== */

  function isVisible(el) {
    if (!el || !el.isConnected) return false;
    const style = window.getComputedStyle(el);
    if (style.display === "none" || style.visibility === "hidden" || Number(style.opacity) === 0) {
      return false;
    }
    const rect = el.getBoundingClientRect();
    return rect.width > 1 && rect.height > 1;
  }

  function isEnabled(el) {
    if (!el) return false;
    if (el.disabled) return false;
    if (el.getAttribute("aria-disabled") === "true") return false;
    return true;
  }

  function normText(value) {
    return String(value == null ? "" : value).replace(/\s+/g, " ").trim();
  }

  function humanClick(el) {
    if (!el) return false;
    el.scrollIntoView({ block: "center", inline: "nearest" });
    const rect = el.getBoundingClientRect();
    const cx = rect.left + rect.width / 2;
    const cy = rect.top + rect.height / 2;
    const eventInit = { bubbles: true, cancelable: true, clientX: cx, clientY: cy, view: window };
    el.dispatchEvent(new MouseEvent("mousedown", eventInit));
    el.dispatchEvent(new MouseEvent("mouseup", eventInit));
    el.click();
    return true;
  }

  function setNativeInputValue(input, value) {
    input.scrollIntoView({ block: "center" });
    input.focus();
    const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")?.set;
    if (setter) {
      setter.call(input, value);
    } else {
      input.value = value;
    }
    input.dispatchEvent(new InputEvent("input", { bubbles: true, data: value, inputType: "insertText" }));
    input.dispatchEvent(new Event("change", { bubbles: true }));
  }

  function pressKey(el, key, keyCode) {
    const init = {
      key,
      code: key,
      keyCode,
      which: keyCode,
      bubbles: true,
      cancelable: true
    };
    el.dispatchEvent(new KeyboardEvent("keydown", init));
    el.dispatchEvent(new KeyboardEvent("keypress", init));
    el.dispatchEvent(new KeyboardEvent("keyup", init));
  }

  /**
   * Đóng các banner cookie hoặc popup hướng dẫn Joyride của TikTok Studio (không đóng modal giỏ hàng).
   */
  async function dismissBlockingPopups({ insideModal = false } = {}) {
    try {
      // Cookie banner (Shadow DOM trên TikTok)
      const cookieBanner = document.querySelector("tiktok-cookie-banner");
      if (cookieBanner && cookieBanner.shadowRoot) {
        const btns = cookieBanner.shadowRoot.querySelectorAll("button");
        if (btns.length) btns[btns.length - 1].click();
      }
    } catch (_) {}

    try {
      // Xóa lớp phủ hướng dẫn Joyride (từ srcold/4_add_hashtag_product.py)
      const overlays = document.querySelectorAll(
        "[data-test-id='overlay'], .react-joyride__overlay, [class*='joyride']"
      );
      overlays.forEach((ov) => ov.remove());

      if (!insideModal) {
        const dismissLabels = ["got it", "đã hiểu", "ok, got it", "skip", "bỏ qua"];
        const buttons = document.querySelectorAll("button");
        for (const btn of buttons) {
          if (!isVisible(btn)) continue;
          const txt = normText(btn.innerText || btn.textContent).toLowerCase();
          if (dismissLabels.includes(txt)) {
            btn.click();
            await sleep(250);
          }
        }
      }
    } catch (_) {}
  }

  /* ============================================================================
   * BƯỚC 1: NẠP FILE VIDEO VÀO TIKTOK STUDIO UPLOAD
   * ========================================================================== */

  async function findFileInput(timeoutMs = 25000) {
    const deadline = Date.now() + timeoutMs;
    while (Date.now() < deadline) {
      if (location.pathname.toLowerCase().includes("/login")) {
        const err = new Error("Phiên TikTok chưa đăng nhập. Hãy đăng nhập tài khoản trong GPMLogin rồi bấm Start.");
        err.code = "LOGIN_REQUIRED";
        throw err;
      }
      await dismissBlockingPopups();
      const fileInput =
        document.querySelector("input[type='file'][accept*='video']") ||
        document.querySelector("input[type='file']");
      if (fileInput) return fileInput;
      await sleep(400);
    }
    const err = new Error("Không tìm thấy ô tải video trên TikTok Studio. Hãy kiểm tra trang TikTok Studio trong GPMLogin.");
    err.code = "LOGIN_REQUIRED";
    throw err;
  }

  async function injectVideoFile(videoFile, reportProgress) {
    reportProgress(`Đang nạp tệp video "${videoFile.name}" (${(videoFile.size / 1048576).toFixed(1)} MB) vào TikTok Studio…`);
    const fileInput = await findFileInput(25000);

    const dt = new DataTransfer();
    dt.items.add(videoFile);

    const nativeFilesSetter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "files")?.set;
    if (nativeFilesSetter) {
      nativeFilesSetter.call(fileInput, dt.files);
    } else {
      fileInput.files = dt.files;
    }

    fileInput.dispatchEvent(new Event("input", { bubbles: true }));
    fileInput.dispatchEvent(new Event("change", { bubbles: true }));

    // Kiểm tra sau 3.5 giây nếu trang chưa bắt đầu nhận file thì fallback bằng sự kiện kéo-thả (Drop)
    await sleep(3500);
    const stillOnSelectCard =
      !findCaptionEditor() &&
      Boolean(document.querySelector("[data-e2e='select_video_button'], .upload-card, input[type='file']"));

    if (stillOnSelectCard) {
      const dropTarget =
        document.querySelector("[data-e2e='select_video_button']")?.parentElement ||
        fileInput.parentElement ||
        document.body;
      for (const evtName of ["dragenter", "dragover", "drop"]) {
        dropTarget.dispatchEvent(
          new DragEvent(evtName, {
            bubbles: true,
            cancelable: true,
            dataTransfer: dt
          })
        );
      }
    }
  }

  /* ============================================================================
   * BƯỚC 2: CHỜ EDITOR & ĐIỀN MÔ TẢ (CAPTION) + HASHTAG
   * ========================================================================== */

  function findCaptionEditor() {
    const selectors = [
      "[data-e2e='caption-input'][contenteditable='true']",
      "[data-e2e='caption-input'] [contenteditable='true']",
      ".notranslate.public-DraftEditor-content[contenteditable='true']",
      "[role='combobox'][contenteditable='true']",
      "[role='textbox'][contenteditable='true']",
      "div[contenteditable='true']"
    ];
    for (const sel of selectors) {
      const nodes = document.querySelectorAll(sel);
      for (const node of nodes) {
        if (isVisible(node) && !node.closest("[role='dialog']")) {
          return node;
        }
      }
    }
    return null;
  }

  async function waitForEditorReady(timeoutMs = 180000, reportProgress) {
    reportProgress("Đang chờ TikTok Studio khởi tạo trình biên tập bài đăng…");
    const deadline = Date.now() + timeoutMs;
    while (Date.now() < deadline) {
      await dismissBlockingPopups();
      const editor = findCaptionEditor();
      if (editor) {
        await sleep(800);
        return editor;
      }
      await sleep(1000);
    }
    throw new Error("Quá thời gian chờ tải video lên TikTok Studio (180s). Kiểm tra kết nối mạng/proxy của GPMLogin.");
  }

  async function fillCaptionAndHashtags(editor, fullText, reportProgress) {
    await dismissBlockingPopups();
    editor.scrollIntoView({ block: "center" });
    await sleep(300);
    humanClick(editor);
    editor.focus();
    await sleep(300);

    // Xóa tên file mặc định mà TikTok tự điền sẵn vào ô mô tả
    try {
      const sel = window.getSelection();
      const range = document.createRange();
      range.selectNodeContents(editor);
      sel.removeAllRanges();
      sel.addRange(range);
      document.execCommand("selectAll", false, null);
      document.execCommand("delete", false, null);
      pressKey(editor, "Backspace", 8);
      await sleep(250);
    } catch (_) {}

    const trimmed = String(fullText || "").trim();
    if (!trimmed) return;

    reportProgress("Đang nhập mô tả (Caption) và Hashtag…");

    // Điền từng dòng để tương thích tốt với Draft.js / Lexical của TikTok Studio
    const lines = trimmed.split(/\r?\n/);
    for (let i = 0; i < lines.length; i++) {
      if (i > 0) {
        document.execCommand("insertLineBreak", false, null);
        await sleep(100);
      }
      const line = lines[i];
      if (line) {
        // Thêm dấu cách cuối để đóng gợi ý hashtag tự động nếu kết thúc bằng #hashtag
        const textToInsert = line.endsWith(" ") ? line : `${line} `;
        const inserted = document.execCommand("insertText", false, textToInsert);
        if (!inserted) {
          const pasteDt = new DataTransfer();
          pasteDt.setData("text/plain", textToInsert);
          editor.dispatchEvent(
            new ClipboardEvent("paste", {
              clipboardData: pasteDt,
              bubbles: true,
              cancelable: true
            })
          );
        }
        await sleep(200);
      }
    }

    // Đóng hộp gợi ý hashtag thả xuống nếu đang mở
    await sleep(350);
    pressKey(editor, "Escape", 27);
    await sleep(300);
  }

  /* ============================================================================
   * BƯỚC 3: GẮN GIỎ HÀNG TIKTOK SHOP (TÙY CHỌN: CÓ HOẶC KHÔNG)
   * Kế thừa & nâng cấp từ srcold/4_add_hashtag_product.py
   * ========================================================================== */

  function getActiveModal() {
    const candidates = Array.from(
      document.querySelectorAll(
        "[role='dialog'], .TUXModal, [class*='TUXModal'], [class*='modal-content' i], [class*='ModalContent' i], [class*='DialogContent' i]"
      )
    ).filter(isVisible);
    return candidates.length ? candidates[candidates.length - 1] : null;
  }

  /**
   * Tìm chính xác nút "+ Add" / "+ Thêm" của phần Liên kết Sản phẩm (Giỏ hàng TikTok Shop).
   */
  function findAddProductEntryButton() {
    // 1. Theo thuộc tính data-e2e chuyên biệt
    const directSelectors = [
      "[data-e2e='add-link-btn']",
      "[data-e2e='add-product-btn']",
      "[data-e2e*='product'] button"
    ];
    for (const sel of directSelectors) {
      const btn = document.querySelector(sel);
      if (isVisible(btn) && isEnabled(btn)) return btn;
    }

    // 2. Ưu tiên nút "+ Add" / "+ Thêm" nằm trong khối có nhãn Product / Sản phẩm / Add link / Thêm liên kết
    const productKeywords = [
      "add link",
      "product",
      "products",
      "showcase",
      "tiktok shop",
      "thêm liên kết",
      "sản phẩm",
      "giỏ hàng"
    ];
    const addBtnLabels = ["add", "+ add", "thêm", "+ thêm", "add product", "thêm sản phẩm"];

    const allButtons = Array.from(document.querySelectorAll("button")).filter(
      (b) => isVisible(b) && isEnabled(b) && !b.closest("[role='dialog']")
    );

    let bestBtn = null;
    let bestScore = 0;

    for (const btn of allButtons) {
      const label = normText(btn.innerText || btn.textContent).toLowerCase();
      const hasPlusIcon = Boolean(btn.querySelector("[data-icon='Plus'], svg"));
      const matchesAddLabel = addBtnLabels.some((w) => label === w || label.includes(w));
      if (!matchesAddLabel) continue;

      let score = 1;
      if (hasPlusIcon) score += 2;
      if ((btn.className || "").includes("neutral") || btn.getAttribute("data-type") === "neutral") {
        score += 2;
      }

      // Kiểm tra văn bản của vùng chứa cha (2–4 cấp)
      let parent = btn.parentElement;
      for (let depth = 0; depth < 4 && parent; depth++) {
        const pText = normText(parent.innerText || "").toLowerCase();
        if (pText.length < 400 && productKeywords.some((kw) => pText.includes(kw))) {
          score += 10 - depth;
          break;
        }
        parent = parent.parentElement;
      }

      if (score > bestScore) {
        bestScore = score;
        bestBtn = btn;
      }
    }

    return bestBtn;
  }

  function findModalButtonsByLabels(modal, labels) {
    const scope = modal || document;
    const wanted = labels.map((l) => l.toLowerCase());
    return Array.from(scope.querySelectorAll("button")).filter((btn) => {
      if (!isVisible(btn)) return false;
      const txt = normText(btn.innerText || btn.textContent).toLowerCase();
      return wanted.some((w) => txt === w || txt.startsWith(`${w} `) || txt.endsWith(` ${w}`));
    });
  }

  function findProductSearchInput(modal) {
    const scope = modal || document;
    const selectors = [
      "input[placeholder*='Search products' i]",
      "input[placeholder*='Tìm kiếm sản phẩm' i]",
      "input[placeholder*='Search' i]",
      "input[placeholder*='Tìm kiếm' i]",
      "input[placeholder*='sản phẩm' i]",
      "input[placeholder*='ID' i]",
      "input[type='search']",
      "input.TUXTextInputCore-input",
      "input[type='text']"
    ];
    for (const sel of selectors) {
      const inputs = scope.querySelectorAll(sel);
      for (const inp of inputs) {
        if (isVisible(inp) && isEnabled(inp)) return inp;
      }
    }
    return null;
  }

  async function attachTikTokCartProduct(payload, reportProgress) {
    const query = String(payload.productQuery || "").trim();
    if (!query) {
      throw new Error("Đã bật gắn giỏ hàng nhưng chưa nhập Tên hoặc Mã sản phẩm cần tìm.");
    }

    reportProgress(`🛒 Đang mở mục gắn giỏ hàng TikTok Shop cho sản phẩm: "${query}"…`);

    // Cuộn trang để hiển thị khu vực "+ Add" Product Link
    window.scrollTo({ top: document.body.scrollHeight * 0.65, behavior: "instant" });
    await sleep(900);

    let addEntryBtn = findAddProductEntryButton();
    if (!addEntryBtn) {
      window.scrollTo({ top: document.body.scrollHeight, behavior: "instant" });
      await sleep(900);
      addEntryBtn = findAddProductEntryButton();
    }

    if (!addEntryBtn) {
      throw new Error(
        "Không tìm thấy nút '+ Add / + Thêm' sản phẩm trên TikTok Studio. Kiểm tra xem tài khoản đã mở quyền giỏ hàng TikTok Shop chưa."
      );
    }

    humanClick(addEntryBtn);
    await sleep(2200);

    // Kiểm tra xem Modal bước 1 (chọn loại liên kết -> bấm Next/Tiếp) hay vào thẳng ô tìm kiếm sản phẩm
    let modal = getActiveModal();
    let searchInput = findProductSearchInput(modal);

    if (!searchInput) {
      reportProgress("🛒 Đang xác nhận loại liên kết sản phẩm (Next / Tiếp)…");
      const step1NextBtns = findModalButtonsByLabels(modal, ["next", "tiếp", "tiếp theo"]);
      const step1Btn = step1NextBtns[step1NextBtns.length - 1];
      if (step1Btn && isEnabled(step1Btn)) {
        humanClick(step1Btn);
        await sleep(2400);
      }
      modal = getActiveModal();
      const waitSearchDeadline = Date.now() + 8000;
      while (Date.now() < waitSearchDeadline && !searchInput) {
        modal = getActiveModal();
        searchInput = findProductSearchInput(modal);
        if (!searchInput) await sleep(400);
      }
    }

    if (!searchInput) {
      throw new Error("Không tìm thấy ô tìm kiếm sản phẩm trong hộp thoại Giỏ hàng TikTok.");
    }

    // Nhập tên hoặc ID sản phẩm vào ô tìm kiếm
    reportProgress(`🛒 Đang tìm sản phẩm "${query}" trong giỏ hàng…`);
    setNativeInputValue(searchInput, "");
    await sleep(200);
    setNativeInputValue(searchInput, query);
    await sleep(450);

    // Bấm icon kính lúp tìm kiếm hoặc nhấn phím Enter (từ srcold/4_add_hashtag_product.py)
    const searchScope = searchInput.closest("div")?.parentElement || modal || document;
    const searchIcon =
      searchScope.querySelector(".product-search-icon") ||
      searchScope.querySelector(".TUXTextInputCore-trailingIconWrapper") ||
      searchScope.querySelector("[aria-label='search' i], [aria-label='Tìm kiếm' i]");

    if (searchIcon && isVisible(searchIcon)) {
      humanClick(searchIcon);
    }
    pressKey(searchInput, "Enter", 13);

    // Chờ kết quả sản phẩm tải xong và chọn radio/checkbox tương ứng BÊN TRONG modal
    await sleep(2500);
    const targetIdx = Math.max(0, Number(payload.productIndex || 0));
    let productSelected = false;
    const radioDeadline = Date.now() + 14000;

    while (Date.now() < radioDeadline && !productSelected) {
      modal = getActiveModal() || document;
      const radios = Array.from(
        modal.querySelectorAll(
          "input.TUXRadioStandalone-input, input[type='radio'], input[type='checkbox'], [role='radio'], .TUXRadio"
        )
      ).filter((el) => {
        // Loại trừ các radio nằm ngoài modal (như nút Schedule/Post trên trang nền!)
        if (modal !== document && !modal.contains(el)) return false;
        const rect = (el.closest("tr, label, [class*='Radio' i]") || el).getBoundingClientRect();
        return rect.width > 0 && rect.height > 0;
      });

      if (radios.length > 0) {
        const chosen = radios[Math.min(targetIdx, radios.length - 1)];
        const clickableTarget = chosen.closest("label, [class*='TUXRadio']") || chosen;
        clickableTarget.scrollIntoView({ block: "center" });
        await sleep(250);
        humanClick(clickableTarget);
        if (clickableTarget !== chosen) {
          try {
            chosen.click();
          } catch (_) {}
        }
        await sleep(600);
        productSelected = true;
        break;
      }
      await sleep(600);
    }

    if (!productSelected) {
      throw new Error(`Không tìm thấy sản phẩm khớp với "${query}" trong danh sách giỏ hàng.`);
    }

    reportProgress("🛒 Đã chọn sản phẩm, đang chuyển bước xác nhận liên kết…");

    // Bấm nút Next / Tiếp ở góc phải dưới của Modal
    let clickedNext2 = false;
    const next2Deadline = Date.now() + 18000;
    while (Date.now() < next2Deadline && !clickedNext2) {
      modal = getActiveModal();
      const nextBtns = findModalButtonsByLabels(modal, ["next", "tiếp", "tiếp theo"]);
      if (nextBtns.length) {
        const btn = nextBtns[nextBtns.length - 1];
        if (isEnabled(btn)) {
          humanClick(btn);
          clickedNext2 = true;
          break;
        }
      }
      await sleep(600);
    }

    if (!clickedNext2) {
      throw new Error("Nút 'Next / Tiếp' sau khi chọn sản phẩm vẫn bị khóa hoặc không phản hồi.");
    }

    await sleep(2200);

    // Tùy chọn đổi tên hiển thị rút gọn trên giỏ hàng (nếu người dùng cấu hình productAlias)
    modal = getActiveModal();
    if (payload.productAlias && modal) {
      const aliasInputs = Array.from(modal.querySelectorAll("input[type='text'], input.TUXTextInputCore-input")).filter(
        (inp) => isVisible(inp) && isEnabled(inp)
      );
      if (aliasInputs.length) {
        setNativeInputValue(aliasInputs[0], String(payload.productAlias).slice(0, 30));
        await sleep(400);
      }
    }

    // Bấm nút Add / Thêm / Xác nhận cuối cùng trong Modal
    reportProgress("🛒 Đang hoàn tất gắn sản phẩm vào video…");
    let clickedFinalAdd = false;
    const addDeadline = Date.now() + 14000;
    while (Date.now() < addDeadline && !clickedFinalAdd) {
      modal = getActiveModal();
      if (!modal) {
        // Modal đã tự đóng sau bước trước
        clickedFinalAdd = true;
        break;
      }
      const addBtns = findModalButtonsByLabels(modal, [
        "add",
        "thêm",
        "submit",
        "confirm",
        "xác nhận",
        "hoàn tất",
        "done"
      ]);
      const primaryBtn =
        addBtns.find((b) => (b.className || "").toLowerCase().includes("primary")) ||
        addBtns[addBtns.length - 1];
      if (primaryBtn && isEnabled(primaryBtn)) {
        humanClick(primaryBtn);
        clickedFinalAdd = true;
        break;
      }
      await sleep(500);
    }

    if (!clickedFinalAdd) {
      throw new Error("Không bấm được nút 'Add / Thêm' xác nhận gắn giỏ hàng cuối cùng.");
    }

    // Chờ modal đóng hẳn
    const closeDeadline = Date.now() + 8000;
    while (Date.now() < closeDeadline && getActiveModal()) {
      await sleep(400);
    }
    await sleep(800);
    reportProgress(`✅ Đã gắn giỏ hàng sản phẩm "${query}" thành công!`);
  }

  /**
   * Đóng modal giỏ hàng an toàn nếu người dùng chọn chế độ 'skip_cart' khi không tìm thấy sản phẩm.
   */
  async function closeCartModalSafely() {
    const modal = getActiveModal();
    if (!modal) return;
    const closeBtn =
      modal.querySelector("[aria-label='Close' i], [aria-label='Đóng' i]") ||
      findModalButtonsByLabels(modal, ["cancel", "hủy", "close", "đóng"])[0];
    if (closeBtn) {
      humanClick(closeBtn);
      await sleep(600);
    } else {
      pressKey(document.body, "Escape", 27);
      await sleep(600);
    }
  }

  /* ============================================================================
   * BƯỚC 4: ĐẶT LỊCH HẸN GIỜ GỐC TIKTOK STUDIO HOẶC ĐĂNG NGAY
   * Kế thừa & nâng cấp từ srcold/5_schedule_post.py & autopost/platforms/tiktok.py
   * ========================================================================== */

  function findScheduleToggle() {
    const direct = document.querySelector("[data-e2e='schedule-toggle'], input[type='radio'][value='schedule']");
    if (direct && isVisible(direct)) return direct;

    const scheduleLabels = ["schedule", "lên lịch", "hẹn giờ"];
    const candidates = Array.from(document.querySelectorAll("label, span, div"));
    for (const el of candidates) {
      if (!isVisible(el) || el.closest("[role='dialog']")) continue;
      const txt = normText(el.innerText || el.textContent).toLowerCase();
      if (scheduleLabels.includes(txt)) {
        const labelParent = el.closest("label");
        return labelParent || el;
      }
    }
    return null;
  }

  /**
   * Chọn Ngày và Giờ:Phút (bội số 5 phút) trên bộ chọn lịch của TikTok Studio.
   * Hỗ trợ cả khi bài hẹn nhảy sang ngày hôm sau hoặc tháng tiếp theo!
   */
  async function configureTikTokNativeSchedule(targetParts, reportProgress) {
    const { year, month, day, hour, minute, isoDate } = targetParts;
    const minuteRounded = Math.floor(minute / 5) * 5;
    const hourStr = String(hour).padStart(2, "0");
    const minStr = String(minuteRounded).padStart(2, "0");

    reportProgress(`⏰ Đang bật chế độ Hẹn giờ TikTok Studio (${String(day).padStart(2, "0")}/${String(month).padStart(2, "0")}/${year} ${hourStr}:${minStr})…`);

    const toggle = findScheduleToggle();
    if (!toggle) {
      throw new Error("Không tìm thấy tùy chọn 'Schedule / Lên lịch' trên trang TikTok Studio.");
    }
    humanClick(toggle);
    await sleep(1500);

    // Xử lý hộp xác nhận cho phép bật lên lịch lần đầu (nếu TikTok hỏi "Allow scheduling?")
    const allowModal = getActiveModal();
    if (allowModal) {
      const allowBtns = findModalButtonsByLabels(allowModal, ["allow", "cho phép", "confirm", "ok"]);
      if (allowBtns.length) {
        humanClick(allowBtns[allowBtns.length - 1]);
        await sleep(1000);
      }
    }

    // Tìm 2 ô input Ngày và Giờ hiển thị sau khi bật Schedule
    const allInputs = Array.from(
      document.querySelectorAll("input.TUXTextInputCore-input, input[readonly], input[type='text']")
    ).filter((inp) => isVisible(inp) && !inp.closest("[role='dialog']"));

    const dateInput = allInputs.find((inp) => /\d{4}[-/]\d{2}[-/]\d{2}|\d{2}[-/]\d{2}[-/]\d{4}/.test(inp.value || ""));
    const timeInput = allInputs.find((inp) => /^\d{1,2}:\d{2}$/.test((inp.value || "").trim()));

    // 1. Chọn NGÀY trên lịch nếu khác ngày đang hiển thị mặc định
    if (dateInput) {
      const currentVal = (dateInput.value || "").trim();
      const dmyAlt = `${String(day).padStart(2, "0")}/${String(month).padStart(2, "0")}/${year}`;
      const dmyDash = `${String(day).padStart(2, "0")}-${String(month).padStart(2, "0")}-${year}`;
      if (currentVal !== isoDate && currentVal !== dmyAlt && currentVal !== dmyDash) {
        reportProgress(`📅 Đang chọn ngày hẹn đăng: ${dmyAlt}…`);
        humanClick(dateInput);
        await sleep(900);

        // Nếu tháng mục tiêu lớn hơn tháng hiện tại của ô input, bấm mũi tên sang tháng kế tiếp
        let currentInputMonth = null;
        const mIso = currentVal.match(/^(\d{4})[-/](\d{2})[-/](\d{2})$/);
        const mDmy = currentVal.match(/^(\d{2})[-/](\d{2})[-/](\d{4})$/);
        if (mIso) currentInputMonth = Number(mIso[1]) * 12 + Number(mIso[2]);
        else if (mDmy) currentInputMonth = Number(mDmy[3]) * 12 + Number(mDmy[2]);

        const targetTotalMonth = year * 12 + month;
        const monthDiff = currentInputMonth != null ? Math.max(0, targetTotalMonth - currentInputMonth) : 0;

        for (let step = 0; step < monthDiff && step < 3; step++) {
          const nextMonthArrows = Array.from(
            document.querySelectorAll(
              "[class*='calendar' i] span[class*='arrow' i], [class*='datepicker' i] button, [class*='calendar' i] button"
            )
          ).filter(isVisible);
          if (nextMonthArrows.length) {
            humanClick(nextMonthArrows[nextMonthArrows.length - 1]);
            await sleep(500);
          }
        }

        // Bấm vào ô ngày hợp lệ khớp với day
        const dayCandidates = Array.from(
          document.querySelectorAll(
            "span[class*='day' i], div[class*='day' i], button[class*='day' i], td"
          )
        ).filter((el) => {
          if (!isVisible(el)) return false;
          const cls = (el.className || "").toLowerCase();
          if (cls.includes("disabled") || cls.includes("invalid") || cls.includes("header") || cls.includes("week")) {
            return false;
          }
          if (el.getAttribute("aria-disabled") === "true") return false;
          return normText(el.innerText || el.textContent) === String(day);
        });

        if (dayCandidates.length) {
          humanClick(dayCandidates[0]);
          await sleep(700);
        }
      }
    }

    // 2. Chọn GIỜ và PHÚT trên Timepicker (từ srcold/5_schedule_post.py)
    reportProgress(`🕒 Đang đặt giờ hẹn đăng: ${hourStr}:${minStr}…`);
    if (timeInput) {
      const iconWrapper =
        timeInput.parentElement?.querySelector(".TUXTextInputCore-trailingIconWrapper") || timeInput;
      humanClick(iconWrapper);
    } else {
      const icons = Array.from(document.querySelectorAll(".TUXTextInputCore-trailingIconWrapper")).filter(isVisible);
      if (!icons.length) {
        throw new Error("Không mở được bảng chọn giờ (Timepicker) của TikTok Studio.");
      }
      humanClick(icons[icons.length - 1]);
    }
    await sleep(900);

    // Chọn cột GIỜ (tiktok-timepicker-left hoặc cột cuộn đầu tiên)
    let hourEl = Array.from(document.querySelectorAll("span.tiktok-timepicker-left, [class*='timepicker-left' i]")).find(
      (el) => isVisible(el) && normText(el.innerText || el.textContent) === hourStr
    );
    if (!hourEl) {
      const timeOptions = Array.from(document.querySelectorAll("[class*='timepicker' i] span, [class*='timepicker' i] div, [role='option']")).filter(
        (el) => isVisible(el) && normText(el.innerText || el.textContent) === hourStr
      );
      hourEl = timeOptions[0] || null;
    }
    if (!hourEl) {
      throw new Error(`Không chọn được giờ ${hourStr} trên Timepicker TikTok Studio.`);
    }
    hourEl.scrollIntoView({ block: "center" });
    await sleep(300);
    humanClick(hourEl);
    await sleep(450);

    // Chọn cột PHÚT (tiktok-timepicker-right hoặc cột cuộn thứ hai)
    let minEl = Array.from(document.querySelectorAll("span.tiktok-timepicker-right, [class*='timepicker-right' i]")).find(
      (el) => isVisible(el) && normText(el.innerText || el.textContent) === minStr
    );
    if (!minEl) {
      const minOptions = Array.from(document.querySelectorAll("[class*='timepicker' i] span, [class*='timepicker' i] div, [role='option']")).filter(
        (el) => isVisible(el) && normText(el.innerText || el.textContent) === minStr
      );
      minEl = minOptions[minOptions.length - 1] || null;
    }
    if (!minEl) {
      throw new Error(`Không chọn được phút ${minStr} trên Timepicker TikTok Studio.`);
    }
    minEl.scrollIntoView({ block: "center" });
    await sleep(300);
    humanClick(minEl);
    await sleep(500);

    // Đóng dropdown timepicker gọn gàng
    pressKey(document.body, "Escape", 27);
    await sleep(400);
  }

  function findPrimarySubmitButton(isSchedule) {
    const directSelectors = [
      "button[data-e2e='post_video_button']",
      "button[data-e2e='post-btn']",
      "button[data-e2e='schedule-btn']"
    ];
    for (const sel of directSelectors) {
      const btn = document.querySelector(sel);
      if (isVisible(btn) && !btn.closest("[role='dialog']")) return btn;
    }

    const wantedLabels = isSchedule
      ? ["schedule", "lên lịch", "hẹn giờ", "post", "đăng"]
      : ["post", "đăng"];

    const buttons = Array.from(document.querySelectorAll("button")).filter(
      (b) => isVisible(b) && !b.closest("[role='dialog']")
    );

    // Ưu tiên nút primary ở cuối form
    for (let i = buttons.length - 1; i >= 0; i--) {
      const b = buttons[i];
      const txt = normText(b.innerText || b.textContent).toLowerCase();
      const cls = (b.className || "").toLowerCase();
      if (wantedLabels.includes(txt) && (cls.includes("primary") || b.getAttribute("data-type") === "primary")) {
        return b;
      }
    }
    for (let i = buttons.length - 1; i >= 0; i--) {
      const b = buttons[i];
      const txt = normText(b.innerText || b.textContent).toLowerCase();
      if (wantedLabels.includes(txt)) return b;
    }
    return null;
  }

  function hasSuccessConfirmation() {
    if (location.pathname.includes("/tiktokstudio/content") || location.pathname.includes("/creator-center/content")) {
      return true;
    }
    const successPhrases = [
      "your video has been uploaded",
      "your video has been posted",
      "your video has been scheduled",
      "video posted",
      "video scheduled",
      "manage your posts",
      "upload another video",
      "video đã được đăng",
      "video đã được tải lên",
      "video đã được lên lịch",
      "quản lý bài đăng",
      "tải video khác lên"
    ];
    const bodyText = normText(document.body?.innerText || "").toLowerCase();
    return successPhrases.some((p) => bodyText.includes(p));
  }

  async function submitPostOrSchedule(isSchedule, reportProgress) {
    window.scrollTo({ top: document.body.scrollHeight, behavior: "instant" });
    await sleep(800);

    reportProgress("⏳ Đang chờ TikTok hoàn tất tải video 100% và mở khóa nút gửi bài…");
    let submitBtn = null;
    const readyDeadline = Date.now() + 300000; // Tối đa 5 phút cho video nặng

    while (Date.now() < readyDeadline) {
      const candidate = findPrimarySubmitButton(isSchedule);
      if (candidate && isEnabled(candidate)) {
        submitBtn = candidate;
        break;
      }
      await sleep(1200);
    }

    if (!submitBtn) {
      throw new Error("Quá thời gian chờ nút Đăng/Lên lịch sẵn sàng. Kiểm tra tiến độ upload trên TikTok Studio.");
    }

    reportProgress(isSchedule ? "🚀 Đang bấm nút Lên lịch (Schedule)…" : "🚀 Đang bấm nút Đăng (Post)…");
    humanClick(submitBtn);

    // Chờ TikTok xác nhận đã nhận bài (xử lý hộp thoại "Continue to post?" nếu có)
    const confirmDeadline = Date.now() + 45000;
    while (Date.now() < confirmDeadline) {
      await sleep(1000);
      if (hasSuccessConfirmation()) {
        return true;
      }
      // Nếu xuất hiện dialog xác nhận đăng tiếp (ví dụ cảnh báo kiểm tra nhạc vẫn cho đăng)
      const dialog = getActiveModal();
      if (dialog) {
        const confirmBtns = findModalButtonsByLabels(dialog, [
          "post now",
          "schedule",
          "continue",
          "post",
          "đăng ngay",
          "lên lịch",
          "tiếp tục",
          "xác nhận"
        ]);
        const primaryConfirm = confirmBtns[confirmBtns.length - 1];
        if (primaryConfirm && isEnabled(primaryConfirm)) {
          humanClick(primaryConfirm);
          await sleep(1500);
        }
      }
    }

    const unconfirmedErr = new Error(
      "Đã bấm gửi bài nhưng chưa nhận phản hồi cuối cùng từ TikTok Studio. Hãy đối chiếu trong mục Nội dung trước khi thử lại để tránh trùng."
    );
    unconfirmedErr.code = "UNCONFIRMED";
    throw unconfirmedErr;
  }

  /* ============================================================================
   * LUỒNG ĐIỀU PHỐI NHẬN VIDEO STREAM & THỰC THI TÁC VỤ QUA PORT
   * ========================================================================== */

  function base64ToUint8Array(base64) {
    const binary = atob(base64);
    const len = binary.length;
    const bytes = new Uint8Array(len);
    for (let i = 0; i < len; i++) {
      bytes[i] = binary.charCodeAt(i);
    }
    return bytes;
  }

  chrome.runtime.onConnect.addListener((port) => {
    if (port.name !== "autopost-upload-stream") return;

    let videoMeta = null;
    let chunks = [];
    let heartbeatTimer = null;

    const sendSafe = (msg) => {
      try {
        port.postMessage(msg);
      } catch (_) {}
    };

    const startHeartbeat = () => {
      stopHeartbeat();
      heartbeatTimer = setInterval(() => {
        sendSafe({ event: "HEARTBEAT", ts: Date.now() });
      }, 10000);
    };

    const stopHeartbeat = () => {
      if (heartbeatTimer) {
        clearInterval(heartbeatTimer);
        heartbeatTimer = null;
      }
    };

    port.onDisconnect.addListener(() => {
      stopHeartbeat();
      chunks = [];
    });

    port.onMessage.addListener(async (msg) => {
      if (!msg || typeof msg !== "object") return;

      if (msg.action === "INIT_VIDEO") {
        videoMeta = {
          name: msg.name || "video.mp4",
          mimeType: msg.mimeType || "video/mp4",
          totalSize: msg.totalSize || 0,
          totalChunks: msg.totalChunks || 1
        };
        chunks = [];
        sendSafe({ event: "INIT_ACK" });
        return;
      }

      if (msg.action === "VIDEO_CHUNK") {
        chunks.push(base64ToUint8Array(msg.data));
        sendSafe({ event: "CHUNK_ACK", index: msg.index });
        return;
      }

      if (msg.action === "INJECT_VIDEO_ONLY") {
        // Dành cho chế độ Trợ lý 1-Click: chỉ nạp file video vào trang TikTok Studio để người dùng thao tác tiếp
        startHeartbeat();
        try {
          const file = new File(chunks, videoMeta?.name || "video.mp4", {
            type: videoMeta?.mimeType || "video/mp4",
            lastModified: Date.now()
          });
          chunks = [];
          await injectVideoFile(file, (text) => sendSafe({ event: "PROGRESS", message: text }));
          updateCompanionStatus(`Đã nạp video "${file.name}" vào ô tải lên!`);
          sendSafe({ event: "INJECT_DONE", ok: true });
        } catch (err) {
          sendSafe({ event: "INJECT_DONE", ok: false, error: err?.message || String(err) });
        } finally {
          stopHeartbeat();
        }
        return;
      }

      if (msg.action === "EXECUTE_POST") {
        startHeartbeat();
        const payload = msg.payload || {};
        const reportProgress = (text) => {
          updateCompanionStatus(text);
          sendSafe({ event: "PROGRESS", message: text });
        };

        try {
          const videoFile = new File(chunks, videoMeta?.name || "video.mp4", {
            type: videoMeta?.mimeType || "video/mp4",
            lastModified: Date.now()
          });
          chunks = [];

          // 1. Nạp video
          await injectVideoFile(videoFile, reportProgress);

          // 2. Chờ Editor & Điền Caption + Hashtag
          const editor = await waitForEditorReady(180000, reportProgress);
          await fillCaptionAndHashtags(editor, payload.fullCaption || "", reportProgress);

          // 3. Gắn giỏ hàng TikTok Shop (nếu attachCart = true)
          let cartNote = "Không gắn giỏ hàng";
          if (payload.attachCart) {
            try {
              await attachTikTokCartProduct(payload, reportProgress);
              cartNote = `Đã gắn giỏ hàng: ${payload.productQuery}`;
            } catch (cartErr) {
              if (payload.onCartMissing === "skip_cart") {
                reportProgress(`⚠️ Không gắn được giỏ hàng (${cartErr.message}) -> Tiếp tục đăng không giỏ hàng.`);
                await closeCartModalSafely();
                cartNote = `Bỏ qua giỏ hàng (${cartErr.message})`;
              } else {
                throw cartErr;
              }
            }
          }

          // 4. Đặt lịch hẹn giờ gốc TikTok Studio hoặc Đăng ngay
          const isNativeSchedule = payload.scheduleMode === "tiktok_native";
          if (isNativeSchedule) {
            await configureTikTokNativeSchedule(payload.targetDateParts, reportProgress);
          }

          await submitPostOrSchedule(isNativeSchedule, reportProgress);

          const finalStatus = isNativeSchedule ? "scheduled_native" : "posted";
          const finalDetail = isNativeSchedule
            ? `Đã hẹn giờ trên TikTok Studio lúc ${payload.formattedDue} (${cartNote}).`
            : `Đã đăng video thành công (${cartNote}).`;

          updateCompanionStatus(`✅ ${finalDetail}`);
          sendSafe({
            event: "RESULT",
            status: finalStatus,
            detail: finalDetail
          });
        } catch (err) {
          const code = err?.code || "";
          let status = "failed";
          if (code === "LOGIN_REQUIRED") status = "login_required";
          else if (code === "UNCONFIRMED") status = "unknown";

          const errMsg = err?.message || String(err);
          updateCompanionStatus(`❌ ${errMsg}`);
          sendSafe({
            event: "RESULT",
            status,
            detail: errMsg
          });
        } finally {
          stopHeartbeat();
        }
      }
    });
  });

  chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
    if (!msg || typeof msg !== "object") return false;
    if (msg.type === "PING_STUDIO") {
      sendResponse({
        ok: true,
        url: location.href,
        isLogin: location.pathname.toLowerCase().includes("/login")
      });
      return false;
    }
    if (msg.type === "COMPANION_REFRESH") {
      refreshCompanionSummary();
      sendResponse({ ok: true });
      return false;
    }
    return false;
  });

  /* ============================================================================
   * FLOATING STUDIO COMPANION WIDGET (TRỢ LÝ NỔI TRÊN TIKTOK STUDIO - SHADOW DOM)
   * Kế thừa từ PRD.md & SPEC.md (Assisted Studio Companion Mode)
   * ========================================================================== */

  let companionRefs = null;

  function updateCompanionStatus(text) {
    if (companionRefs?.statusText) {
      companionRefs.statusText.textContent = text;
    }
  }

  async function refreshCompanionSummary() {
    if (!companionRefs) return;
    try {
      const res = await chrome.runtime.sendMessage({ type: "GET_QUICK_SUMMARY" });
      if (!res || !res.ok) return;
      if (!res.showFloatingCompanion) {
        companionRefs.host.style.display = "none";
        return;
      }
      companionRefs.host.style.display = "block";
      companionRefs.badge.textContent = `${res.waitingCount} chờ`;
      if (res.nextPost) {
        const p = res.nextPost;
        companionRefs.nextTitle.textContent = `Bài tiếp: ${p.videoName}`;
        companionRefs.nextMeta.textContent = p.attachCart
          ? `🛒 SP: ${p.productQuery || "(chưa nhập)"} · ${p.formattedDue}`
          : `Không giỏ hàng · ${p.formattedDue}`;
        companionRefs.copyCaptionBtn.onclick = async () => {
          await navigator.clipboard.writeText(p.fullCaption || "");
          updateCompanionStatus("📋 Đã copy Caption + Hashtag vào Clipboard!");
        };
        companionRefs.copyProductBtn.onclick = async () => {
          await navigator.clipboard.writeText(p.productQuery || "");
          updateCompanionStatus(`📋 Đã copy tên sản phẩm: "${p.productQuery || ""}"`);
        };
        companionRefs.injectBtn.onclick = () => {
          updateCompanionStatus("⏳ Đang nạp tệp video vào ô Upload…");
          chrome.runtime.sendMessage({ type: "COMPANION_INJECT_VIDEO", postId: p.id });
        };
        companionRefs.actionsRow.style.display = "flex";
      } else {
        companionRefs.nextTitle.textContent = "Hàng đợi hiện tại đang trống";
        companionRefs.nextMeta.textContent = "Mở Bảng điều khiển để thêm bài hoặc lên lịch lô 50 video.";
        companionRefs.actionsRow.style.display = "none";
      }
    } catch (_) {}
  }

  function mountFloatingCompanion() {
    if (document.getElementById("__autopost_companion_host__")) return;
    const host = document.createElement("div");
    host.id = "__autopost_companion_host__";
    host.style.cssText = "position:fixed;right:18px;bottom:18px;z-index:2147483646;font-family:'Segoe UI',system-ui,sans-serif;";
    const shadow = host.attachShadow({ mode: "open" });

    shadow.innerHTML = `
      <style>
        .box {
          width: 310px;
          background: #ffffff;
          color: #1E2A38;
          border: 1px solid #D9E0EA;
          border-radius: 12px;
          box-shadow: 0 10px 28px rgba(15, 23, 42, 0.16);
          overflow: hidden;
          font-size: 12.5px;
        }
        .box.minimized .body { display: none; }
        .box.minimized { width: auto; }
        .hdr {
          display: flex;
          align-items: center;
          justify-content: space-between;
          gap: 8px;
          background: linear-gradient(135deg, #0E8A75, #0A6959);
          color: #fff;
          padding: 9px 12px;
          cursor: pointer;
          user-select: none;
        }
        .brand { font-weight: 700; font-size: 13px; display: flex; align-items: center; gap: 6px; }
        .pill {
          background: rgba(255,255,255,0.22);
          padding: 2px 8px;
          border-radius: 999px;
          font-size: 11px;
          font-weight: 600;
        }
        .body { padding: 11px 12px; display: flex; flex-direction: column; gap: 8px; }
        .next-box {
          background: #F3F6FA;
          border-radius: 8px;
          padding: 8px 10px;
          border: 1px solid #E2E8F0;
        }
        .next-title { font-weight: 600; color: #1E2A38; margin-bottom: 3px; word-break: break-all; }
        .next-meta { font-size: 11.5px; color: #5F6B7A; }
        .btns { display: flex; flex-wrap: wrap; gap: 6px; }
        button {
          border: 1px solid #D9E0EA;
          background: #EDF1F7;
          color: #1E2A38;
          border-radius: 6px;
          padding: 5px 8px;
          font-size: 11.5px;
          font-weight: 600;
          cursor: pointer;
        }
        button:hover { background: #E0E7F1; }
        button.primary {
          background: #0E8A75;
          border-color: #0E8A75;
          color: #fff;
        }
        button.primary:hover { background: #12A28A; }
        .status {
          font-size: 11.5px;
          color: #0E8A75;
          line-height: 1.35;
          min-height: 16px;
        }
        .footer { display: flex; justify-content: space-between; align-items: center; padding-top: 4px; border-top: 1px solid #EEF2F6; }
      </style>
      <div class="box" id="card">
        <div class="hdr" id="toggleHdr" title="Bấm để thu gọn / mở rộng">
          <div class="brand">🎵 Autopost GPMLogin</div>
          <span class="pill" id="badge">0 chờ</span>
        </div>
        <div class="body">
          <div class="next-box">
            <div class="next-title" id="nextTitle">Đang tải hàng đợi…</div>
            <div class="next-meta" id="nextMeta">Sẵn sàng trên TikTok Studio</div>
          </div>
          <div class="btns" id="actionsRow">
            <button class="primary" id="injectBtn">⬆ Nạp Video</button>
            <button id="copyCaptionBtn">📋 Copy Mô tả</button>
            <button id="copyProductBtn">🛒 Copy Tên SP</button>
          </div>
          <div class="status" id="statusText">Sẵn sàng tự động đăng video.</div>
          <div class="footer" style="gap: 5px; flex-wrap: wrap;">
            <button id="runQueueBtn" class="primary">▶ Chạy lịch</button>
            <button id="openBatch50Btn">📁 Lên lịch 50 Video</button>
            <button id="openDashBtn">⚙ Quản lý</button>
          </div>
        </div>
      </div>
    `;

    document.documentElement.appendChild(host);

    const card = shadow.getElementById("card");
    shadow.getElementById("toggleHdr").addEventListener("click", () => {
      card.classList.toggle("minimized");
    });
    shadow.getElementById("openBatch50Btn").addEventListener("click", () => {
      chrome.runtime.sendMessage({ type: "OPEN_DASHBOARD", targetTab: "tab-batch" });
    });
    shadow.getElementById("openDashBtn").addEventListener("click", () => {
      chrome.runtime.sendMessage({ type: "OPEN_DASHBOARD" });
    });
    shadow.getElementById("runQueueBtn").addEventListener("click", () => {
      updateCompanionStatus("⏳ Đang kích hoạt chạy hàng đợi…");
      chrome.runtime.sendMessage({ type: "TRIGGER_DISPATCH_NOW" });
    });

    companionRefs = {
      host,
      badge: shadow.getElementById("badge"),
      nextTitle: shadow.getElementById("nextTitle"),
      nextMeta: shadow.getElementById("nextMeta"),
      actionsRow: shadow.getElementById("actionsRow"),
      injectBtn: shadow.getElementById("injectBtn"),
      copyCaptionBtn: shadow.getElementById("copyCaptionBtn"),
      copyProductBtn: shadow.getElementById("copyProductBtn"),
      statusText: shadow.getElementById("statusText")
    };

    refreshCompanionSummary();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", mountFloatingCompanion);
  } else {
    mountFloatingCompanion();
  }
})();
