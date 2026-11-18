/**
 * Background Service Worker (Manifest V3) điều phối toàn bộ Hàng đợi tự động đăng & hẹn giờ,
 * truyền stream file video sang TikTok Studio, tự đăng nhập lại tùy chọn, và quét Analytics.
 */
import { TIKTOK_URLS } from "../shared/constants.js";
import {
  appendLog,
  claimNextDuePost,
  cleanupUnusedVideoBlob,
  ensureDefaultAccount,
  getAccount,
  getPost,
  getSettings,
  getVideoRecord,
  listAccounts,
  listPosts,
  recoverInterruptedPosts,
  saveAnalyticsResult,
  setAccountEnabled,
  transitionPost
} from "../shared/db.js";
import {
  buildFullCaption,
  formatVietnamDateTime,
  getVietnamDateParts,
  normalizeTikTokNativeTime
} from "../shared/scheduler.js";
import { parseSnapshot } from "../shared/analytics_parser.js";

const ALARM_TICK = "autopost-queue-tick";
const ALARM_NEXT_BATCH = "autopost-next-batch-item";
const CHUNK_SIZE = 2 * 1024 * 1024; // 2 MB mỗi gói truyền IPC mượt trên mọi bản GPMLogin

let isDispatching = false;
let liveStatusMessage = "Sẵn sàng chạy lịch.";

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function broadcastStateUpdate(extra = {}) {
  chrome.runtime
    .sendMessage({
      type: "STATE_UPDATED",
      liveStatus: liveStatusMessage,
      isDispatching,
      ...extra
    })
    .catch(() => {});

  // Cập nhật thanh trợ lý nổi trên các tab TikTok Studio đang mở
  chrome.tabs
    .query({ url: ["https://www.tiktok.com/tiktokstudio/*", "https://www.tiktok.com/creator-center/*"] })
    .then((tabs) => {
      for (const t of tabs) {
        if (t.id) {
          chrome.tabs.sendMessage(t.id, { type: "COMPANION_REFRESH" }).catch(() => {});
        }
      }
    })
    .catch(() => {});
}

async function setLiveStatus(message, level = "info", postId = null) {
  liveStatusMessage = message;
  await appendLog(message, level, postId).catch(() => {});
  broadcastStateUpdate();
}

async function setupAlarms() {
  await chrome.alarms.create(ALARM_TICK, { periodInMinutes: 0.5 });
}

chrome.runtime.onInstalled.addListener(async () => {
  await ensureDefaultAccount();
  const recovered = await recoverInterruptedPosts();
  if (recovered > 0) {
    await appendLog(
      `Khôi phục an toàn ${recovered} bài bị gián đoạn sang trạng thái 'Cần đối chiếu Studio'.`,
      "warn"
    );
  }
  await setupAlarms();
});

chrome.runtime.onStartup.addListener(async () => {
  await ensureDefaultAccount();
  await recoverInterruptedPosts();
  await setupAlarms();
  setTimeout(() => {
    dispatchQueue().catch(() => {});
  }, 3000);
});

chrome.alarms.onAlarm.addListener((alarm) => {
  if (alarm.name === ALARM_TICK || alarm.name === ALARM_NEXT_BATCH) {
    dispatchQueue().catch((err) => {
      console.error("[Autopost Alarm Error]", err);
    });
  }
});

/* ============================================================================
 * QUẢN LÝ TAB & TIÊM CONTENT SCRIPT AN TOÀN
 * ========================================================================== */

function waitForTabComplete(tabId, timeoutMs = 45000) {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => {
      chrome.tabs.onUpdated.removeListener(listener);
      resolve(); // Vẫn tiếp tục kiểm tra DOM ngay cả khi một số tài nguyên phụ tải chậm
    }, timeoutMs);

    function listener(updatedId, changeInfo) {
      if (updatedId === tabId && changeInfo.status === "complete") {
        clearTimeout(timer);
        chrome.tabs.onUpdated.removeListener(listener);
        resolve();
      }
    }

    chrome.tabs.onUpdated.addListener(listener);
    chrome.tabs.get(tabId).then((tab) => {
      if (tab && tab.status === "complete") {
        clearTimeout(timer);
        chrome.tabs.onUpdated.removeListener(listener);
        resolve();
      }
    }).catch((err) => {
      clearTimeout(timer);
      chrome.tabs.onUpdated.removeListener(listener);
      reject(err);
    });
  });
}

async function openOrNavigateTikTokTab(targetUrl, reuseTabId = null) {
  let tab = null;
  if (reuseTabId) {
    tab = await chrome.tabs.get(reuseTabId).catch(() => null);
  }
  if (!tab) {
    const existing = await chrome.tabs.query({
      url: ["https://www.tiktok.com/tiktokstudio/*", "https://www.tiktok.com/creator-center/*"]
    });
    tab = existing[0] || null;
  }

  if (tab && tab.id) {
    await chrome.tabs.update(tab.id, { url: targetUrl, active: true });
  } else {
    tab = await chrome.tabs.create({ url: targetUrl, active: true });
  }

  await waitForTabComplete(tab.id, 45000);
  await sleep(1800);
  return chrome.tabs.get(tab.id);
}

async function ensureStudioScript(tabId) {
  const ping = await chrome.tabs.sendMessage(tabId, { type: "PING_STUDIO" }).catch(() => null);
  if (ping && ping.ok) return ping;

  await chrome.scripting.executeScript({
    target: { tabId },
    files: ["content/tiktok_studio.js"]
  });
  await sleep(400);
  return chrome.tabs.sendMessage(tabId, { type: "PING_STUDIO" });
}

async function ensureLoginScript(tabId) {
  const ping = await chrome.tabs.sendMessage(tabId, { type: "PING_LOGIN" }).catch(() => null);
  if (ping && ping.ok) return ping;

  await chrome.scripting.executeScript({
    target: { tabId },
    files: ["content/tiktok_login.js"]
  });
  await sleep(400);
  return chrome.tabs.sendMessage(tabId, { type: "PING_LOGIN" });
}

async function ensureAnalyticsScript(tabId) {
  const ping = await chrome.tabs.sendMessage(tabId, { type: "PING_ANALYTICS" }).catch(() => null);
  if (ping && ping.ok) return ping;

  await chrome.scripting.executeScript({
    target: { tabId },
    files: ["content/tiktok_analytics.js"]
  });
  await sleep(400);
  return chrome.tabs.sendMessage(tabId, { type: "PING_ANALYTICS" });
}

/* ============================================================================
 * TỰ ĐỘNG ĐĂNG NHẬP LẠI TÙY CHỌN (KHI KÊNH CÓ LƯU USERNAME / PASSWORD)
 * ========================================================================== */

async function attemptAutoLoginIfConfigured(tabId, account, postId = null) {
  const settings = await getSettings();
  if (!settings.autoRetryLogin || !account?.username || !account?.password) {
    return {
      ok: false,
      detail: "Phiên TikTok cần đăng nhập. Hãy đăng nhập trực tiếp trong profile GPMLogin rồi bấm Start."
    };
  }

  await setLiveStatus(`🔐 Phiên hết hạn, đang thử tự đăng nhập kênh "${account.name}"…`, "warn", postId);
  const loginTab = await openOrNavigateTikTokTab(TIKTOK_URLS.PASSWORD_LOGIN, tabId);
  await ensureLoginScript(loginTab.id);
  const res = await chrome.tabs.sendMessage(loginTab.id, {
    type: "AUTO_FILL_LOGIN",
    username: account.username,
    password: account.password
  });

  if (!res || !res.ok) {
    return {
      ok: false,
      detail: res?.error || "Chưa hoàn tất tự đăng nhập TikTok. Hãy xác minh trong GPMLogin rồi bấm Start."
    };
  }

  await setLiveStatus(`✅ Đăng nhập lại thành công kênh "${account.name}"!`, "info", postId);
  return { ok: true, tabId: loginTab.id };
}

/* ============================================================================
 * TRUYỀN DỮ LIỆU VIDEO DUNG LƯỢNG LỚN QUA PORT CHUNKED BASE64
 * ========================================================================== */

function arrayBufferToBase64(buffer) {
  const bytes = new Uint8Array(buffer);
  const chunkStep = 0x8000;
  const parts = [];
  for (let i = 0; i < bytes.length; i += chunkStep) {
    parts.push(String.fromCharCode.apply(null, bytes.subarray(i, i + chunkStep)));
  }
  return btoa(parts.join(""));
}

async function streamVideoAndRunOnTab(tabId, videoRecord, modeAction, payload = null, onProgress = null) {
  return new Promise(async (resolve, reject) => {
    let port = null;
    let settled = false;

    const finishResolve = (val) => {
      if (settled) return;
      settled = true;
      try {
        port?.disconnect();
      } catch (_) {}
      resolve(val);
    };

    const finishReject = (err) => {
      if (settled) return;
      settled = true;
      try {
        port?.disconnect();
      } catch (_) {}
      reject(err);
    };

    try {
      port = chrome.tabs.connect(tabId, { name: "autopost-upload-stream" });
    } catch (err) {
      finishReject(err);
      return;
    }

    let pendingAckResolver = null;

    port.onDisconnect.addListener(() => {
      if (!settled) {
        const runtimeErr = chrome.runtime.lastError?.message || "";
        finishResolve({
          status: "unknown",
          detail: `Tab TikTok Studio bị đóng hoặc tải lại giữa chừng (${runtimeErr || "mất kết nối"}). Hãy kiểm tra Studio trước khi thử lại.`
        });
      }
    });

    port.onMessage.addListener((msg) => {
      if (!msg || typeof msg !== "object") return;

      if (msg.event === "INIT_ACK" || msg.event === "CHUNK_ACK") {
        if (pendingAckResolver) {
          const fn = pendingAckResolver;
          pendingAckResolver = null;
          fn();
        }
        return;
      }

      if (msg.event === "HEARTBEAT") {
        return;
      }

      if (msg.event === "PROGRESS") {
        if (onProgress && msg.message) onProgress(msg.message);
        return;
      }

      if (msg.event === "INJECT_DONE") {
        finishResolve(msg);
        return;
      }

      if (msg.event === "RESULT") {
        finishResolve(msg);
      }
    });

    const waitAck = () =>
      new Promise((res) => {
        pendingAckResolver = res;
      });

    try {
      const blob = videoRecord.blob;
      const totalSize = blob.size;
      const totalChunks = Math.max(1, Math.ceil(totalSize / CHUNK_SIZE));

      const initAck = waitAck();
      port.postMessage({
        action: "INIT_VIDEO",
        name: videoRecord.name,
        mimeType: videoRecord.type || "video/mp4",
        totalSize,
        totalChunks
      });
      await initAck;

      for (let idx = 0; idx < totalChunks; idx++) {
        const start = idx * CHUNK_SIZE;
        const end = Math.min(totalSize, start + CHUNK_SIZE);
        const ab = await blob.slice(start, end).arrayBuffer();
        const b64 = arrayBufferToBase64(ab);

        const chunkAck = waitAck();
        port.postMessage({
          action: "VIDEO_CHUNK",
          index: idx,
          data: b64
        });
        await chunkAck;

        if (totalChunks > 2 && idx % 2 === 0 && onProgress) {
          const pct = Math.round(((idx + 1) / totalChunks) * 100);
          onProgress(`Đang truyền dữ liệu video sang tab TikTok Studio: ${pct}%…`);
        }
      }

      if (modeAction === "INJECT_VIDEO_ONLY") {
        port.postMessage({ action: "INJECT_VIDEO_ONLY" });
      } else {
        port.postMessage({
          action: "EXECUTE_POST",
          payload
        });
      }
    } catch (err) {
      finishReject(err);
    }
  });
}

/* ============================================================================
 * VÒNG LẶP XỬ LÝ HÀNG ĐỢI BÀI ĐĂNG (DISPATCH LOOP)
 * ========================================================================== */

export async function dispatchQueue(forcedPostId = null) {
  if (isDispatching) return { busy: true };

  const post = await claimNextDuePost(Date.now(), forcedPostId);
  if (!post) {
    return { idle: true };
  }

  isDispatching = true;
  broadcastStateUpdate();

  try {
    const account = await getAccount(post.accountId);
    const settings = await getSettings();
    const videoRecord = await getVideoRecord(post.videoKey);

    if (!videoRecord || !videoRecord.blob || videoRecord.blob.size === 0) {
      await transitionPost(
        post.id,
        "running",
        "failed",
        "Không tìm thấy dữ liệu tệp video trong kho lưu trữ cục bộ. Hãy chọn lại tệp video cho bài này."
      );
      await setLiveStatus(`❌ Bài #${post.id} lỗi: Thiếu tệp video.`, "error", post.id);
      return { ok: false };
    }

    await setLiveStatus(
      `🚀 Bắt đầu xử lý bài #${post.id}: "${post.videoName}" (${post.attachCart ? `🛒 Có giỏ hàng: ${post.productQuery}` : "Không giỏ hàng"})…`,
      "info",
      post.id
    );

    // Mở trang TikTok Studio Upload
    let tab = await openOrNavigateTikTokTab(TIKTOK_URLS.UPLOAD);
    if (tab.url && tab.url.toLowerCase().includes("/login")) {
      const loginAttempt = await attemptAutoLoginIfConfigured(tab.id, account, post.id);
      if (!loginAttempt.ok) {
        await setAccountEnabled(post.accountId, false);
        await transitionPost(post.id, "running", "waiting", loginAttempt.detail);
        await setLiveStatus(`⚠️ ${loginAttempt.detail}`, "warn", post.id);
        return { ok: false, loginRequired: true };
      }
      tab = await openOrNavigateTikTokTab(TIKTOK_URLS.UPLOAD, loginAttempt.tabId);
    }

    const ping = await ensureStudioScript(tab.id);
    if (ping?.isLogin) {
      await setAccountEnabled(post.accountId, false);
      const msg = "Phiên TikTok chưa đăng nhập. Hãy đăng nhập trong GPMLogin rồi bấm Start.";
      await transitionPost(post.id, "running", "waiting", msg);
      await setLiveStatus(`⚠️ ${msg}`, "warn", post.id);
      return { ok: false, loginRequired: true };
    }

    // Chuẩn bị mốc giờ chuẩn nếu hẹn giờ trực tiếp trên TikTok Studio
    let effectiveDue = post.due;
    if (post.scheduleMode === "tiktok_native") {
      effectiveDue = normalizeTikTokNativeTime(
        post.due,
        Date.now(),
        settings.minNativeLeadMinutes || 22
      );
    }

    const payload = {
      postId: post.id,
      fullCaption: buildFullCaption(post.caption, post.hashtags),
      attachCart: Boolean(post.attachCart),
      productQuery: post.productQuery || "",
      productAlias: post.productAlias || "",
      productIndex: Number(post.productIndex || 0),
      onCartMissing: post.onCartMissing || "fail",
      scheduleMode: post.scheduleMode,
      scheduledAt: effectiveDue,
      formattedDue: formatVietnamDateTime(effectiveDue),
      targetDateParts: getVietnamDateParts(effectiveDue)
    };

    const result = await streamVideoAndRunOnTab(
      tab.id,
      videoRecord,
      "EXECUTE_POST",
      payload,
      async (progressText) => {
        liveStatusMessage = progressText;
        await transitionPost(post.id, "running", "running", progressText).catch(() => {});
        broadcastStateUpdate();
      }
    );

    if (result.status === "login_required") {
      await setAccountEnabled(post.accountId, false);
      await transitionPost(post.id, "running", "waiting", result.detail);
      await setLiveStatus(`⚠️ ${result.detail}`, "warn", post.id);
    } else if (result.status === "posted" || result.status === "scheduled_native") {
      await transitionPost(post.id, "running", result.status, result.detail);
      await cleanupUnusedVideoBlob(post.videoKey, post.id);
      await setLiveStatus(`✅ Bài #${post.id}: ${result.detail}`, "success", post.id);

      if (settings.closeUploadTabWhenIdle) {
        chrome.tabs.remove(tab.id).catch(() => {});
      }
    } else if (result.status === "unknown") {
      await transitionPost(post.id, "running", "unknown", result.detail);
      await setLiveStatus(`⚠️ Bài #${post.id} cần đối chiếu: ${result.detail}`, "warn", post.id);
    } else {
      await transitionPost(post.id, "running", "failed", result.detail || "Lỗi không xác định khi gửi bài.");
      await setLiveStatus(`❌ Bài #${post.id} thất bại: ${result.detail}`, "error", post.id);
    }

    // Kiểm tra xem còn bài nào đến hạn chạy tiếp không -> nghỉ cooldownSeconds rồi chạy bài kế
    const cooldownSec = Math.max(5, Number(settings.cooldownSeconds || 20));
    chrome.alarms.create(ALARM_NEXT_BATCH, { when: Date.now() + cooldownSec * 1000 });
    return { ok: true, result };
  } catch (err) {
    const detail = err?.message || String(err);
    await transitionPost(post.id, "running", "failed", detail).catch(() => {});
    await setLiveStatus(`❌ Lỗi thực thi bài #${post.id}: ${detail}`, "error", post.id);
    return { ok: false, error: detail };
  } finally {
    isDispatching = false;
    broadcastStateUpdate();
  }
}

/* ============================================================================
 * QUÉT SỐ LIỆU LƯỢT XEM TIKTOK ANALYTICS (KẾ THỪA TỪ autopost/platforms/tiktok.py)
 * ========================================================================== */

async function scanAccountAnalytics(accountId) {
  if (isDispatching) {
    throw new Error("Đang có bài đăng xử lý trên TikTok Studio. Vui lòng chờ hoàn tất trước khi quét số liệu.");
  }
  isDispatching = true;
  broadcastStateUpdate();

  try {
    await setLiveStatus("📊 Đang mở TikTok Analytics Overview để đọc tổng lượt xem…", "info");
    let tab = await openOrNavigateTikTokTab(TIKTOK_URLS.ANALYTICS_OVERVIEW);
    if (tab.url && tab.url.toLowerCase().includes("/login")) {
      throw new Error("Phiên TikTok chưa đăng nhập. Hãy đăng nhập trong GPMLogin trước khi quét số liệu.");
    }

    await ensureAnalyticsScript(tab.id);
    const overviewRes = await chrome.tabs.sendMessage(tab.id, { type: "CAPTURE_OVERVIEW_SNAPSHOT" });
    if (!overviewRes || !overviewRes.ok) {
      throw new Error(overviewRes?.error || "Không đọc được trang tổng quan Analytics.");
    }

    const parsed = parseSnapshot(overviewRes.snapshot, true);

    await setLiveStatus("📊 Đang đọc lượt xem chi tiết từng video…", "info");
    let contentRes = await chrome.tabs.sendMessage(tab.id, { type: "CAPTURE_CONTENT_SNAPSHOT" }).catch(() => null);
    if (!contentRes?.ok || !contentRes?.clicked) {
      tab = await openOrNavigateTikTokTab(TIKTOK_URLS.ANALYTICS_CONTENT, tab.id);
      await ensureAnalyticsScript(tab.id);
      contentRes = await chrome.tabs.sendMessage(tab.id, { type: "CAPTURE_CONTENT_SNAPSHOT" });
    }

    if (contentRes && contentRes.ok && contentRes.snapshot) {
      const contentParsed = parseSnapshot(contentRes.snapshot, false);
      if (contentParsed.videos?.length) {
        parsed.videos = contentParsed.videos;
      }
      if (contentParsed.daily?.length && !parsed.daily?.length) {
        parsed.daily = contentParsed.daily;
      }
    }

    if (parsed.total_views == null && parsed.videos?.length) {
      parsed.total_views = parsed.videos.reduce((sum, v) => sum + (v.views || 0), 0);
      parsed.note = "Tổng lượt xem được tính từ danh sách video đang hiển thị.";
    } else if (parsed.total_views != null) {
      parsed.note = "Số liệu do TikTok Studio cung cấp.";
    } else {
      parsed.note = "Đã quét trang nhưng chưa thấy chỉ số lượt xem hiển thị.";
    }

    await saveAnalyticsResult(accountId, parsed);
    await setLiveStatus(
      `✅ Đã cập nhật Analytics: Tổng ${parsed.total_views ?? 0} lượt xem · ${parsed.videos?.length || 0} video.`,
      "success"
    );
    return parsed;
  } finally {
    isDispatching = false;
    broadcastStateUpdate();
  }
}

/* ============================================================================
 * LẮNG NGHE YÊU CẦU TỪ POPUP, DASHBOARD & FLOATING COMPANION
 * ========================================================================== */

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (!msg || typeof msg !== "object") return false;

  if (msg.type === "GET_RUNTIME_STATUS") {
    sendResponse({
      ok: true,
      isDispatching,
      liveStatus: liveStatusMessage
    });
    return false;
  }

  if (msg.type === "OPEN_DASHBOARD") {
    const baseDashUrl = chrome.runtime.getURL("ui/dashboard.html");
    const targetTab = msg.targetTab || "";
    const fullUrl = targetTab ? `${baseDashUrl}#${targetTab}` : baseDashUrl;
    chrome.tabs.query({ url: `${baseDashUrl}*` }).then((tabs) => {
      if (tabs.length && tabs[0].id) {
        chrome.tabs.update(tabs[0].id, { url: fullUrl, active: true });
        if (targetTab) {
          chrome.tabs.sendMessage(tabs[0].id, { type: "NAVIGATE_DASHBOARD_TAB", tabId: targetTab }).catch(() => {});
        }
      } else {
        chrome.tabs.create({ url: fullUrl, active: true });
      }
    });
    sendResponse({ ok: true });
    return false;
  }

  if (msg.type === "OPEN_TIKTOK_URL") {
    chrome.tabs.create({ url: msg.url || TIKTOK_URLS.UPLOAD, active: true });
    sendResponse({ ok: true });
    return false;
  }

  if (msg.type === "TRIGGER_DISPATCH_NOW") {
    dispatchQueue(msg.postId ?? null)
      .then((res) => sendResponse({ ok: true, ...res }))
      .catch((err) => sendResponse({ ok: false, error: err?.message || String(err) }));
    return true;
  }

  if (msg.type === "CHECK_ACCOUNT_LOGIN") {
    (async () => {
      const account = await getAccount(msg.accountId);
      const tab = await openOrNavigateTikTokTab(TIKTOK_URLS.UPLOAD);
      if (tab.url && tab.url.toLowerCase().includes("/login")) {
        const autoRes = await attemptAutoLoginIfConfigured(tab.id, account);
        if (!autoRes.ok) {
          await setAccountEnabled(msg.accountId, false);
          sendResponse({ ok: false, loggedIn: false, message: autoRes.detail });
          return;
        }
      }
      await setAccountEnabled(msg.accountId, true);
      await setLiveStatus(`✅ Kênh "${account?.name || ""}" đã sẵn sàng chạy lịch tự động!`, "success");
      dispatchQueue().catch(() => {});
      sendResponse({ ok: true, loggedIn: true, message: "Phiên TikTok đã sẵn sàng. Đang chạy lịch của kênh!" });
    })().catch((err) => sendResponse({ ok: false, error: err?.message || String(err) }));
    return true;
  }

  if (msg.type === "SCAN_ANALYTICS") {
    scanAccountAnalytics(msg.accountId)
      .then((data) => sendResponse({ ok: true, data }))
      .catch((err) => sendResponse({ ok: false, error: err?.message || String(err) }));
    return true;
  }

  if (msg.type === "COMPANION_INJECT_VIDEO") {
    (async () => {
      const post = await getPost(msg.postId);
      if (!post) throw new Error("Không tìm thấy bài đăng.");
      const videoRecord = await getVideoRecord(post.videoKey);
      if (!videoRecord?.blob) throw new Error("Không tìm thấy tệp video đã lưu.");

      const targetTabId = sender?.tab?.id
        ? sender.tab.id
        : (await openOrNavigateTikTokTab(TIKTOK_URLS.UPLOAD)).id;

      await ensureStudioScript(targetTabId);
      const res = await streamVideoAndRunOnTab(targetTabId, videoRecord, "INJECT_VIDEO_ONLY");
      sendResponse({ ok: Boolean(res?.ok), error: res?.error });
    })().catch((err) => sendResponse({ ok: false, error: err?.message || String(err) }));
    return true;
  }

  if (msg.type === "GET_QUICK_SUMMARY") {
    (async () => {
      const [accounts, posts, settings] = await Promise.all([
        listAccounts(),
        listPosts({ statusFilter: "waiting" }),
        getSettings()
      ]);
      const next = posts[0] || null;
      sendResponse({
        ok: true,
        showFloatingCompanion: Boolean(settings.showFloatingCompanion),
        accountCount: accounts.length,
        waitingCount: posts.length,
        nextPost: next
          ? {
              id: next.id,
              videoName: next.videoName,
              attachCart: next.attachCart,
              productQuery: next.productQuery,
              fullCaption: buildFullCaption(next.caption, next.hashtags),
              formattedDue: formatVietnamDateTime(next.due)
            }
          : null
      });
    })().catch((err) => sendResponse({ ok: false, error: err?.message || String(err) }));
    return true;
  }

  return false;
});
