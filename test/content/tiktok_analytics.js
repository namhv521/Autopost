/**
 * Content Script thu thập số liệu lượt xem TikTok Studio Analytics.
 * Kế thừa trực tiếp SNAPSHOT_JS, CLICK_TEXT_JS và _scroll_rows từ autopost/platforms/analytics.py & tiktok.py.
 */
(() => {
  if (window.__AUTOPOST_TIKTOK_ANALYTICS_LOADED__) return;
  window.__AUTOPOST_TIKTOK_ANALYTICS_LOADED__ = true;

  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

  function clean(value) {
    return String(value == null ? "" : value).replace(/\s+/g, " ").trim();
  }

  function unique(items) {
    return Array.from(new Set(items.map(clean).filter(Boolean)));
  }

  function readRows(rows) {
    return rows
      .map((row) =>
        Array.from(
          row.querySelectorAll("th, td, [role='columnheader'], [role='gridcell'], [role='cell']")
        ).map((cell) => clean(cell.innerText || cell.textContent))
      )
      .filter((row) => row.some(Boolean));
  }

  function captureSnapshot() {
    const tables = Array.from(document.querySelectorAll("table")).map((table) => {
      const rows = readRows(Array.from(table.querySelectorAll("tr")));
      return { headers: rows.length ? rows[0] : [], rows: rows.slice(1) };
    });

    const grids = Array.from(document.querySelectorAll("[role='grid'], [role='table']")).map((grid) => {
      const rows = readRows(Array.from(grid.querySelectorAll("[role='row']")));
      return { headers: rows.length ? rows[0] : [], rows: rows.slice(1) };
    });

    const labelled = unique(
      Array.from(document.querySelectorAll("[aria-label], [title]")).map(
        (el) => `${el.getAttribute("aria-label") || ""} | ${el.getAttribute("title") || ""}`
      )
    )
      .filter(
        (text) =>
          /\d/.test(text) &&
          /view|lượt|xem|jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec/i.test(text)
      )
      .slice(0, 2000);

    const dataE2e = Array.from(document.querySelectorAll("[data-e2e]"))
      .map((el) => ({
        name: el.getAttribute("data-e2e") || "",
        text: clean(el.innerText || el.textContent).slice(0, 200)
      }))
      .filter((item) => /\d/.test(item.text) && item.text.length < 120)
      .slice(0, 1200);

    const bodyText = (document.body && (document.body.innerText || document.body.textContent)) || "";

    return {
      url: location.href,
      title: document.title,
      text: clean(bodyText).slice(0, 80000),
      lines: bodyText
        .split(/\n+/)
        .map(clean)
        .filter(Boolean)
        .slice(0, 2500),
      tables,
      grids,
      labelled,
      data_e2e: dataE2e
    };
  }

  async function waitAnalyticsReady(timeoutMs = 35000) {
    const deadline = Date.now() + timeoutMs;
    while (Date.now() < deadline) {
      if (location.pathname.includes("/login")) {
        throw new Error("Phiên TikTok chưa đăng nhập. Hãy đăng nhập trong GPMLogin trước khi quét số liệu.");
      }
      const text = (document.body && (document.body.innerText || "")) || "";
      const low = text.toLowerCase();
      if (
        ["analytics", "lượt xem", "video views", "total views", "phân tích"].some((w) =>
          low.includes(w)
        ) &&
        /\d/.test(text)
      ) {
        await sleep(1200);
        return true;
      }
      await sleep(700);
    }
    throw new Error("Không đọc được số liệu TikTok Analytics. Hãy kiểm tra trang Analytics trong tab rồi thử lại.");
  }

  function clickTabByLabels(labels) {
    const wanted = (labels || []).map((l) => l.toLowerCase().trim());
    const nodes = Array.from(
      document.querySelectorAll("button, a, [role='tab'], [role='button'], [role='menuitem'], div, span")
    );
    for (const node of nodes) {
      const text = clean(node.innerText || node.textContent).toLowerCase();
      if (!text || text.length > 48) continue;
      if (wanted.includes(text)) {
        const target =
          node.closest("button, a, [role='tab'], [role='button'], [role='menuitem']") || node;
        target.click();
        return text;
      }
    }
    return "";
  }

  async function scrollRows(rounds = 4) {
    window.scrollTo(0, document.body.scrollHeight);
    await sleep(900);
    for (let i = 0; i < rounds; i++) {
      window.scrollBy(0, 2200);
      await sleep(650);
    }
  }

  chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
    if (!msg || typeof msg !== "object") return false;

    if (msg.type === "PING_ANALYTICS") {
      sendResponse({ ok: true, url: location.href });
      return false;
    }

    if (msg.type === "CAPTURE_OVERVIEW_SNAPSHOT") {
      (async () => {
        await waitAnalyticsReady(35000);
        const snap = captureSnapshot();
        sendResponse({ ok: true, snapshot: snap });
      })().catch((err) => sendResponse({ ok: false, error: err?.message || String(err) }));
      return true;
    }

    if (msg.type === "CAPTURE_CONTENT_SNAPSHOT") {
      (async () => {
        const clicked = clickTabByLabels(["Content", "Nội dung", "Video", "Bài viết"]);
        if (clicked) {
          await sleep(2200);
        } else {
          await waitAnalyticsReady(20000).catch(() => {});
        }
        await scrollRows(4);
        const snap = captureSnapshot();
        sendResponse({ ok: true, clicked, snapshot: snap });
      })().catch((err) => sendResponse({ ok: false, error: err?.message || String(err) }));
      return true;
    }

    return false;
  });
})();
