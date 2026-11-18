/**
 * Tầng lưu trữ bền vững bằng IndexedDB dùng chung giữa Background Service Worker, Popup và Dashboard.
 * Kế thừa toàn bộ mô hình dữ liệu của autopost/scheduling/queue.py và SPEC.md (SQLite Schema).
 */
import { DEFAULT_SETTINGS } from "./constants.js";

const DB_NAME = "autopost_gpmlogin_db";
const DB_VERSION = 1;

let dbPromise = null;

function openDb() {
  if (dbPromise) return dbPromise;
  dbPromise = new Promise((resolve, reject) => {
    const req = indexedDB.open(DB_NAME, DB_VERSION);
    req.onupgradeneeded = () => {
      const db = req.result;

      if (!db.objectStoreNames.contains("accounts")) {
        const store = db.createObjectStore("accounts", { keyPath: "id", autoIncrement: true });
        store.createIndex("platform", "platform", { unique: false });
      }

      if (!db.objectStoreNames.contains("batches")) {
        const store = db.createObjectStore("batches", { keyPath: "id", autoIncrement: true });
        store.createIndex("accountId", "accountId", { unique: false });
      }

      if (!db.objectStoreNames.contains("posts")) {
        const store = db.createObjectStore("posts", { keyPath: "id", autoIncrement: true });
        store.createIndex("accountId", "accountId", { unique: false });
        store.createIndex("status", "status", { unique: false });
        store.createIndex("due", "due", { unique: false });
      }

      if (!db.objectStoreNames.contains("videos")) {
        db.createObjectStore("videos", { keyPath: "key" });
      }

      if (!db.objectStoreNames.contains("analytics_snapshots")) {
        const store = db.createObjectStore("analytics_snapshots", { keyPath: "id", autoIncrement: true });
        store.createIndex("accountId", "accountId", { unique: false });
      }

      if (!db.objectStoreNames.contains("analytics_daily")) {
        const store = db.createObjectStore("analytics_daily", { keyPath: "key" });
        store.createIndex("accountId", "accountId", { unique: false });
      }

      if (!db.objectStoreNames.contains("analytics_videos")) {
        const store = db.createObjectStore("analytics_videos", { keyPath: "key" });
        store.createIndex("accountId", "accountId", { unique: false });
      }

      if (!db.objectStoreNames.contains("logs")) {
        const store = db.createObjectStore("logs", { keyPath: "id", autoIncrement: true });
        store.createIndex("timestamp", "timestamp", { unique: false });
      }

      if (!db.objectStoreNames.contains("settings")) {
        db.createObjectStore("settings", { keyPath: "key" });
      }
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
  return dbPromise;
}

function txDone(tx) {
  return new Promise((resolve, reject) => {
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
    tx.onabort = () => reject(tx.error || new Error("IndexedDB transaction aborted"));
  });
}

function reqPromise(req) {
  return new Promise((resolve, reject) => {
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

/**
 * Đảm bảo có ít nhất 1 tài khoản mặc định cho profile GPMLogin hiện tại (giống PostQueue.__init__).
 */
export async function ensureDefaultAccount() {
  const db = await openDb();
  const tx = db.transaction("accounts", "readwrite");
  const store = tx.objectStore("accounts");
  const all = await reqPromise(store.getAll());
  if (!all.length) {
    const now = Date.now();
    store.add({
      platform: "tiktok",
      name: "TikTok Profile GPMLogin #1",
      groupName: "Mặc định",
      enabled: true,
      archived: false,
      username: "",
      password: "",
      defaultHashtags: "#viral #trending #fyp",
      notes: "Kênh mặc định gắn với profile GPMLogin hiện tại",
      createdAt: now,
      updatedAt: now
    });
  }
  await txDone(tx);
}

/**
 * Crash Recovery (từ autopost/scheduling/queue.py):
 * Nếu trình duyệt tắt đột ngột khi bài đang 'running', chuyển sang 'unknown' để tránh đăng trùng.
 */
export async function recoverInterruptedPosts() {
  await ensureDefaultAccount();
  const db = await openDb();
  const tx = db.transaction("posts", "readwrite");
  const store = tx.objectStore("posts");
  const all = await reqPromise(store.getAll());
  let recovered = 0;
  for (const post of all) {
    if (post.status === "running") {
      post.status = "unknown";
      post.detail = "Trình duyệt dừng khi đang xử lý. Hãy kiểm tra TikTok Studio trước khi thử lại để tránh trùng bài.";
      post.updatedAt = Date.now();
      store.put(post);
      recovered++;
    }
  }
  await txDone(tx);
  return recovered;
}

/* ========================= SETTINGS & LOGS ========================= */

export async function getSettings() {
  const db = await openDb();
  const tx = db.transaction("settings", "readonly");
  const row = await reqPromise(tx.objectStore("settings").get("global"));
  return { ...DEFAULT_SETTINGS, ...(row?.value || {}) };
}

export async function saveSettings(partial) {
  const current = await getSettings();
  const merged = { ...current, ...partial };
  const db = await openDb();
  const tx = db.transaction("settings", "readwrite");
  tx.objectStore("settings").put({ key: "global", value: merged });
  await txDone(tx);
  return merged;
}

export async function appendLog(message, level = "info", postId = null) {
  const db = await openDb();
  const tx = db.transaction("logs", "readwrite");
  const store = tx.objectStore("logs");
  store.add({
    timestamp: Date.now(),
    level,
    postId,
    message: String(message || "")
  });
  // Giới hạn tối đa ~400 dòng nhật ký gần nhất
  const allKeys = await reqPromise(store.getAllKeys());
  if (allKeys.length > 420) {
    const toDelete = allKeys.slice(0, allKeys.length - 400);
    for (const key of toDelete) store.delete(key);
  }
  await txDone(tx);
}

export async function listLogs(limit = 120) {
  const db = await openDb();
  const tx = db.transaction("logs", "readonly");
  const all = await reqPromise(tx.objectStore("logs").getAll());
  return all.sort((a, b) => b.id - a.id).slice(0, limit);
}

export async function clearLogs() {
  const db = await openDb();
  const tx = db.transaction("logs", "readwrite");
  tx.objectStore("logs").clear();
  await txDone(tx);
}

/* ========================= ACCOUNTS / CHANNELS ========================= */

export async function listAccounts({ includeArchived = false } = {}) {
  await ensureDefaultAccount();
  const db = await openDb();
  const tx = db.transaction(["accounts", "posts"], "readonly");
  const accounts = await reqPromise(tx.objectStore("accounts").getAll());
  const posts = await reqPromise(tx.objectStore("posts").getAll());

  return accounts
    .filter((a) => includeArchived || !a.archived)
    .map((acc) => {
      const accPosts = posts.filter((p) => p.accountId === acc.id);
      const waiting = accPosts.filter((p) => p.status === "waiting");
      const scheduledNative = accPosts.filter((p) => p.status === "scheduled_native");
      const posted = accPosts.filter((p) => p.status === "posted");
      const failed = accPosts.filter((p) => p.status === "failed" || p.status === "unknown");
      const nextDue = waiting.length
        ? Math.min(...waiting.map((w) => w.due))
        : null;
      return {
        ...acc,
        waitingCount: waiting.length,
        scheduledNativeCount: scheduledNative.length,
        postedCount: posted.length,
        failedCount: failed.length,
        totalCount: accPosts.length,
        nextDue
      };
    })
    .sort((a, b) => a.id - b.id);
}

export async function getAccount(accountId) {
  const db = await openDb();
  const tx = db.transaction("accounts", "readonly");
  return reqPromise(tx.objectStore("accounts").get(Number(accountId)));
}

export async function saveAccount(accountData) {
  const db = await openDb();
  const tx = db.transaction("accounts", "readwrite");
  const store = tx.objectStore("accounts");
  const now = Date.now();

  if (accountData.id) {
    const existing = await reqPromise(store.get(Number(accountData.id)));
    if (!existing) throw new Error("Không tìm thấy tài khoản.");
    const updated = {
      ...existing,
      ...accountData,
      id: existing.id,
      updatedAt: now
    };
    store.put(updated);
    await txDone(tx);
    return updated.id;
  }

  const all = await reqPromise(store.getAll());
  const dup = all.find(
    (a) =>
      a.platform === (accountData.platform || "tiktok") &&
      a.name.trim().toLowerCase() === String(accountData.name || "").trim().toLowerCase()
  );
  if (dup) {
    throw new Error("Tên kênh này đã tồn tại. Nếu kênh đã ẩn, hãy bật 'Hiện kênh đã xóa' để khôi phục.");
  }

  const id = await reqPromise(
    store.add({
      platform: accountData.platform || "tiktok",
      name: String(accountData.name || "").trim(),
      groupName: String(accountData.groupName || "Mặc định").trim(),
      enabled: accountData.enabled !== undefined ? Boolean(accountData.enabled) : true,
      archived: false,
      username: String(accountData.username || "").trim(),
      password: String(accountData.password || ""),
      defaultHashtags: String(accountData.defaultHashtags || "#viral #trending #fyp").trim(),
      notes: String(accountData.notes || "").trim(),
      createdAt: now,
      updatedAt: now
    })
  );
  await txDone(tx);
  return id;
}

export async function setAccountEnabled(accountId, enabled) {
  const db = await openDb();
  const tx = db.transaction("accounts", "readwrite");
  const store = tx.objectStore("accounts");
  const acc = await reqPromise(store.get(Number(accountId)));
  if (acc && !acc.archived) {
    acc.enabled = Boolean(enabled);
    acc.updatedAt = Date.now();
    store.put(acc);
  }
  await txDone(tx);
}

export async function setAccountArchived(accountId, archived) {
  const db = await openDb();
  const tx = db.transaction("accounts", "readwrite");
  const store = tx.objectStore("accounts");
  const acc = await reqPromise(store.get(Number(accountId)));
  if (acc) {
    acc.archived = Boolean(archived);
    if (archived) acc.enabled = false;
    acc.updatedAt = Date.now();
    store.put(acc);
  }
  await txDone(tx);
}

/* ========================= VIDEO BLOB STORAGE ========================= */

export async function saveVideoBlob(file) {
  const key = `vid_${Date.now()}_${Math.random().toString(36).slice(2, 10)}`;
  const db = await openDb();
  const tx = db.transaction("videos", "readwrite");
  tx.objectStore("videos").put({
    key,
    name: file.name,
    type: file.type || "video/mp4",
    size: file.size,
    createdAt: Date.now(),
    blob: file
  });
  await txDone(tx);
  return {
    videoKey: key,
    videoName: file.name,
    videoType: file.type || "video/mp4",
    videoSize: file.size
  };
}

export async function getVideoRecord(videoKey) {
  if (!videoKey) return null;
  const db = await openDb();
  const tx = db.transaction("videos", "readonly");
  return reqPromise(tx.objectStore("videos").get(videoKey));
}

/**
 * Dọn bản lưu video trong IndexedDB sau khi bài đã đăng hoặc hẹn giờ thành công trên TikTok Studio
 * (giống remove_posted_copy trong autopost/ui/desktop.py).
 */
export async function cleanupUnusedVideoBlob(videoKey, excludingPostId = null) {
  if (!videoKey) return;
  const db = await openDb();
  const tx = db.transaction(["posts", "videos"], "readwrite");
  const allPosts = await reqPromise(tx.objectStore("posts").getAll());
  const stillNeeded = allPosts.some(
    (p) =>
      p.videoKey === videoKey &&
      p.id !== excludingPostId &&
      ["waiting", "running", "failed", "unknown", "draft"].includes(p.status)
  );
  if (!stillNeeded) {
    tx.objectStore("videos").delete(videoKey);
  }
  await txDone(tx);
}

/* ========================= POSTS & QUEUE ========================= */

export async function listPosts({ accountId = null, statusFilter = "all" } = {}) {
  const db = await openDb();
  const tx = db.transaction("posts", "readonly");
  let all = await reqPromise(tx.objectStore("posts").getAll());
  if (accountId != null) {
    all = all.filter((p) => p.accountId === Number(accountId));
  }
  if (statusFilter && statusFilter !== "all") {
    all = all.filter((p) => p.status === statusFilter);
  }

  const orderRank = {
    running: 0,
    waiting: 1,
    failed: 2,
    unknown: 3,
    scheduled_native: 4,
    posted: 5,
    cancelled: 6
  };

  return all.sort((a, b) => {
    const ra = orderRank[a.status] ?? 9;
    const rb = orderRank[b.status] ?? 9;
    if (ra !== rb) return ra - rb;
    if (a.status === "waiting") return a.due - b.due || a.id - b.id;
    return b.id - a.id;
  });
}

export async function getPost(postId) {
  const db = await openDb();
  const tx = db.transaction("posts", "readonly");
  return reqPromise(tx.objectStore("posts").get(Number(postId)));
}

/**
 * Lưu bài đăng mới hoặc cập nhật bài đang chờ / lỗi.
 * Bao gồm đầy đủ thông tin Gắn giỏ hàng TikTok (attachCart, productQuery, productAlias, productIndex, onCartMissing).
 */
export async function savePost(postInput) {
  const db = await openDb();
  const tx = db.transaction("posts", "readwrite");
  const store = tx.objectStore("posts");
  const now = Date.now();

  if (postInput.id) {
    const existing = await reqPromise(store.get(Number(postInput.id)));
    if (!existing) throw new Error("Không tìm thấy bài đăng cần sửa.");
    if (!["waiting", "failed", "unknown", "cancelled"].includes(existing.status)) {
      throw new Error("Bài đăng đang xử lý hoặc đã hoàn tất, không thể sửa.");
    }
    const updated = {
      ...existing,
      ...postInput,
      id: existing.id,
      status: "waiting",
      detail: "",
      updatedAt: now
    };
    store.put(updated);
    await txDone(tx);
    return updated.id;
  }

  const record = {
    accountId: Number(postInput.accountId || 1),
    batchId: postInput.batchId || null,
    sequenceNo: Number(postInput.sequenceNo || 1),
    videoKey: postInput.videoKey || "",
    videoName: postInput.videoName || "video.mp4",
    videoType: postInput.videoType || "video/mp4",
    videoSize: Number(postInput.videoSize || 0),
    caption: String(postInput.caption || "").trim(),
    hashtags: String(postInput.hashtags || "").trim(),
    // Cấu hình Giỏ hàng TikTok Shop (Có hoặc Không)
    attachCart: Boolean(postInput.attachCart),
    productQuery: String(postInput.productQuery || "").trim(),
    productAlias: String(postInput.productAlias || "").trim(),
    productIndex: Number(postInput.productIndex || 0),
    onCartMissing: postInput.onCartMissing || "fail", // 'fail' | 'skip_cart'
    // Cấu hình Chế độ hẹn giờ
    scheduleMode: postInput.scheduleMode || "tiktok_native", // 'post_now' | 'tiktok_native' | 'extension_queue'
    due: Number(postInput.due || now),
    executeAt: Number(postInput.executeAt || now), // Thời điểm Worker bắt đầu đẩy lên TikTok
    status: "waiting",
    detail: "",
    createdAt: now,
    updatedAt: now
  };

  const id = await reqPromise(store.add(record));
  await txDone(tx);
  return id;
}

/**
 * Lưu một lô nhiều bài đăng cùng lúc (Batch Import 50 videos).
 */
export async function saveBatchPosts({ accountId, batchName, items }) {
  const db = await openDb();
  const tx = db.transaction(["batches", "posts"], "readwrite");
  const now = Date.now();

  const batchId = await reqPromise(
    tx.objectStore("batches").add({
      accountId: Number(accountId),
      name: batchName || `Lô ${items.length} video`,
      totalVideos: items.length,
      createdAt: now
    })
  );

  const postStore = tx.objectStore("posts");
  const ids = [];
  for (let i = 0; i < items.length; i++) {
    const item = items[i];
    const id = await reqPromise(
      postStore.add({
        accountId: Number(accountId),
        batchId,
        sequenceNo: i + 1,
        videoKey: item.videoKey,
        videoName: item.videoName,
        videoType: item.videoType || "video/mp4",
        videoSize: Number(item.videoSize || 0),
        caption: String(item.caption || "").trim(),
        hashtags: String(item.hashtags || "").trim(),
        attachCart: Boolean(item.attachCart),
        productQuery: String(item.productQuery || "").trim(),
        productAlias: String(item.productAlias || "").trim(),
        productIndex: Number(item.productIndex || 0),
        onCartMissing: item.onCartMissing || "fail",
        scheduleMode: item.scheduleMode || "tiktok_native",
        due: Number(item.due),
        executeAt: Number(item.executeAt || now),
        status: "waiting",
        detail: "",
        createdAt: now,
        updatedAt: now
      })
    );
    ids.push(id);
  }
  await txDone(tx);
  return { batchId, postIds: ids };
}

export async function transitionPost(postId, expectedPrevious, nextStatus, detail = "") {
  const db = await openDb();
  const tx = db.transaction("posts", "readwrite");
  const store = tx.objectStore("posts");
  const post = await reqPromise(store.get(Number(postId)));
  if (!post) return false;
  if (expectedPrevious && post.status !== expectedPrevious) return false;
  post.status = nextStatus;
  post.detail = String(detail || "");
  post.updatedAt = Date.now();
  store.put(post);
  await txDone(tx);
  return true;
}

export async function deletePost(postId) {
  const post = await getPost(postId);
  if (!post) return;
  const db = await openDb();
  const tx = db.transaction("posts", "readwrite");
  tx.objectStore("posts").delete(Number(postId));
  await txDone(tx);
  if (post.videoKey) {
    await cleanupUnusedVideoBlob(post.videoKey, Number(postId));
  }
}

export async function clearFinishedPosts(accountId = null) {
  const db = await openDb();
  const tx = db.transaction("posts", "readwrite");
  const store = tx.objectStore("posts");
  const all = await reqPromise(store.getAll());
  const videoKeys = [];
  for (const p of all) {
    if (accountId != null && p.accountId !== Number(accountId)) continue;
    if (["posted", "scheduled_native", "cancelled"].includes(p.status)) {
      store.delete(p.id);
      if (p.videoKey) videoKeys.push(p.videoKey);
    }
  }
  await txDone(tx);
  for (const vk of videoKeys) {
    await cleanupUnusedVideoBlob(vk);
  }
}

/**
 * Claim bài đến hạn thực thi tiếp theo (tương tự PostQueue.claim trong autopost/scheduling/queue.py).
 * Lưu ý sự khác biệt thông minh giữa 2 chế độ hẹn giờ:
 * - 'post_now' & 'tiktok_native': executeAt <= now (đẩy lên TikTok Studio ngay để gắn lịch gốc!)
 * - 'extension_queue': due <= now (đợi đến đúng giờ hẹn mới mở tab đăng ngay!)
 */
export async function claimNextDuePost(nowMs = Date.now(), forcedPostId = null) {
  const db = await openDb();
  const tx = db.transaction(["accounts", "posts"], "readwrite");
  const accounts = await reqPromise(tx.objectStore("accounts").getAll());
  const enabledMap = new Map(
    accounts.filter((a) => a.enabled && !a.archived).map((a) => [a.id, a])
  );

  const postStore = tx.objectStore("posts");
  const allPosts = await reqPromise(postStore.getAll());

  // Không nhận bài mới nếu đang có bài khác chạy dở
  if (allPosts.some((p) => p.status === "running")) {
    await txDone(tx);
    return null;
  }

  let candidate = null;
  if (forcedPostId != null) {
    const target = allPosts.find((p) => p.id === Number(forcedPostId));
    if (target && ["waiting", "failed", "unknown"].includes(target.status)) {
      candidate = target;
    }
  } else {
    const eligible = allPosts
      .filter((p) => {
        if (p.status !== "waiting") return false;
        if (!enabledMap.has(p.accountId)) return false;
        const triggerTime = p.scheduleMode === "extension_queue" ? p.due : (p.executeAt || 0);
        return triggerTime <= nowMs;
      })
      .sort((a, b) => a.due - b.due || a.id - b.id);
    candidate = eligible[0] || null;
  }

  if (!candidate) {
    await txDone(tx);
    return null;
  }

  candidate.status = "running";
  candidate.detail = "Đang khởi tạo phiên tải video lên TikTok Studio…";
  candidate.updatedAt = nowMs;
  postStore.put(candidate);
  await txDone(tx);
  return candidate;
}

/* ========================= ANALYTICS STORAGE ========================= */

export async function saveAnalyticsResult(accountId, result) {
  const accId = Number(accountId);
  const now = Date.now();
  const db = await openDb();
  const tx = db.transaction(
    ["analytics_snapshots", "analytics_daily", "analytics_videos"],
    "readwrite"
  );

  tx.objectStore("analytics_snapshots").add({
    accountId: accId,
    capturedAt: now,
    totalViews: result.total_views ?? null,
    period: result.period || "",
    note: result.note || ""
  });

  const dailyStore = tx.objectStore("analytics_daily");
  for (const item of result.daily || []) {
    if (!item.day) continue;
    dailyStore.put({
      key: `${accId}|${item.day}`,
      accountId: accId,
      day: item.day,
      views: Number(item.views || 0),
      capturedAt: now
    });
  }

  const videoStore = tx.objectStore("analytics_videos");
  for (const item of result.videos || []) {
    const title = String(item.title || "").trim();
    if (!title) continue;
    const key = `${accId}|${title.toLowerCase()}|${item.published || ""}`;
    videoStore.put({
      key,
      accountId: accId,
      title,
      views: Number(item.views || 0),
      published: item.published || "",
      capturedAt: now
    });
  }

  await txDone(tx);
  return now;
}

export async function getAccountAnalytics(accountId) {
  const accId = Number(accountId);
  const db = await openDb();
  const tx = db.transaction(
    ["analytics_snapshots", "analytics_daily", "analytics_videos"],
    "readonly"
  );

  const snapshots = (await reqPromise(tx.objectStore("analytics_snapshots").getAll()))
    .filter((s) => s.accountId === accId)
    .sort((a, b) => b.capturedAt - a.capturedAt)
    .slice(0, 60);

  const daily = (await reqPromise(tx.objectStore("analytics_daily").getAll()))
    .filter((d) => d.accountId === accId)
    .sort((a, b) => (a.day < b.day ? 1 : a.day > b.day ? -1 : 0))
    .slice(0, 90);

  const videos = (await reqPromise(tx.objectStore("analytics_videos").getAll()))
    .filter((v) => v.accountId === accId)
    .sort((a, b) => b.views - a.views)
    .slice(0, 300);

  return { snapshots, daily, videos };
}
