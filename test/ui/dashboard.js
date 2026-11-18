/**
 * Toàn bộ logic điều khiển Trung tâm Quản lý Autopost TikTok Studio & Shop (GPMLogin Edition).
 * Kết hợp đầy đủ tính năng của autopost/ui/desktop.py, accounts_page.py, folder_batch.py,
 * analytics.py, srcold/3_select_video.py, 4_add_hashtag_product.py, 5_schedule_post.py, PRD.md & SPEC.md.
 */
import {
  DEFAULT_HASHTAG_PRESETS,
  PLATFORMS,
  POST_STATUSES,
  SCHEDULE_MODES,
  TIKTOK_URLS
} from "../shared/constants.js";
import {
  appendLog,
  clearFinishedPosts,
  clearLogs,
  deletePost,
  ensureDefaultAccount,
  getAccountAnalytics,
  getPost,
  getSettings,
  listAccounts,
  listLogs,
  listPosts,
  saveAccount,
  saveBatchPosts,
  savePost,
  saveSettings,
  saveVideoBlob,
  setAccountArchived,
  setAccountEnabled,
  transitionPost
} from "../shared/db.js";
import {
  buildFullCaption,
  formatBytes,
  formatVietnamDateTime,
  generateScheduleSlots,
  isValidVideoFile,
  naturalCompare,
  normalizeTikTokNativeTime,
  parseVietnamDateTime,
  roundUpToMinuteStep
} from "../shared/scheduler.js";
import { parseMetadataFile } from "../shared/spreadsheet.js";
import { formatCompact, formatInt } from "../shared/analytics_parser.js";

/* ============================================================================
 * TRẠNG THÁI GIAO DIỆN TOÀN CỤC
 * ========================================================================== */
const state = {
  activeTab: "tab-accounts",
  activePlatform: "tiktok",
  accounts: [],
  selectedAccountId: null,
  tableSelectedAccountId: null,
  selectedQueuePostId: null,
  singleSelectedFile: null,
  editingExistingVideoMeta: null,
  // Dữ liệu nguồn và bảng xem trước của Lô 50 Video / Thư mục
  batchRawVideos: [], // [{ file, spNumber, sourceLabel, parentDirHandle, entryName }]
  batchImportedMeta: [], // [{ index, product, caption, hashtags }]
  batchPreviewItems: []
};

const TAB_TITLES = {
  "tab-accounts": "Quản lý Kênh & Tổng quan Vận hành",
  "tab-batch": "Lên Lịch Hàng Loạt 50 Video (Chỉ đăng Video hoặc Kèm Sản phẩm)",
  "tab-create": "Đăng / Hẹn Giờ 1 Video Lẻ",
  "tab-queue": "Hàng Đợi Thực Thi & Nhật Ký Trực Tiếp",
  "tab-companion": "Trợ Lý Thao Tác Nhanh 1-Click (Assisted Companion)",
  "tab-analytics": "Thống Kê Lượt Xem Kênh (TikTok Analytics)",
  "tab-settings": "Cài Đặt Hệ Thống & Hướng Dẫn GPMLogin"
};

/* ============================================================================
 * ĐIỀU HƯỚNG TAB & NỀN TẢNG
 * ========================================================================== */

function switchTab(tabId) {
  state.activeTab = tabId;
  document.querySelectorAll(".sidebar .nav-btn[data-tab]").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.tab === tabId);
  });
  document.querySelectorAll(".tab-panel").forEach((panel) => {
    panel.classList.toggle("hidden", panel.id !== tabId);
  });
  document.getElementById("pageHeaderTitle").textContent =
    TAB_TITLES[tabId] || "Autopost TikTok Studio & Shop";
}

function switchPlatform(platformId) {
  state.activePlatform = platformId;
  document.querySelectorAll(".platform-btn").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.platform === platformId);
  });

  if (platformId === "tiktok") {
    switchTab(state.activeTab === "tab-other-platform" ? "tab-accounts" : state.activeTab);
  } else {
    const pf = PLATFORMS.find((p) => p.id === platformId);
    document.querySelectorAll(".tab-panel").forEach((panel) => {
      panel.classList.toggle("hidden", panel.id !== "tab-other-platform");
    });
    document.getElementById("otherPlatformTitle").textContent = `Không gian làm việc ${pf?.name || platformId}`;
    document.getElementById("btnOpenOtherPlatformStudio").onclick = () => {
      chrome.runtime.sendMessage({ type: "OPEN_TIKTOK_URL", url: pf?.studioUrl });
    };
  }
}

/* ============================================================================
 * TÀI KHOẢN / HỒ SƠ KÊNH & THANH HEADER
 * ========================================================================== */

function getCurrentAccount() {
  return state.accounts.find((a) => a.id === state.selectedAccountId && !a.archived) || null;
}

async function loadAccountsAndHeader() {
  const showArchived = document.getElementById("chkShowArchived").checked;
  const allVisible = await listAccounts({ includeArchived: showArchived });
  const activeOnly = allVisible.filter((a) => !a.archived);
  state.accounts = allVisible;

  if (!state.selectedAccountId || !activeOnly.some((a) => a.id === state.selectedAccountId)) {
    state.selectedAccountId = activeOnly[0]?.id || null;
  }
  if (!state.tableSelectedAccountId || !allVisible.some((a) => a.id === state.tableSelectedAccountId)) {
    state.tableSelectedAccountId = state.selectedAccountId || allVisible[0]?.id || null;
  }

  // Render dropdown chọn kênh trên thanh topbar
  const selectEl = document.getElementById("activeAccountSelect");
  selectEl.innerHTML = "";
  for (const acc of activeOnly) {
    const opt = document.createElement("option");
    opt.value = String(acc.id);
    opt.textContent = `${acc.name} (${acc.waitingCount} chờ)`;
    if (acc.id === state.selectedAccountId) opt.selected = true;
    selectEl.appendChild(opt);
  }

  const currentAcc = getCurrentAccount();
  const statePill = document.getElementById("headerAccountState");
  if (currentAcc) {
    statePill.textContent = currentAcc.enabled ? "Đang bật chạy lịch" : "Đang tạm dừng";
    statePill.classList.toggle("paused", !currentAcc.enabled);
  } else {
    statePill.textContent = "Chưa có kênh";
    statePill.classList.add("paused");
  }

  // KPI tổng quan
  const totalWaiting = activeOnly.reduce((s, a) => s + a.waitingCount, 0);
  const totalCompleted = activeOnly.reduce((s, a) => s + a.scheduledNativeCount + a.postedCount, 0);
  document.getElementById("dashKpiChannels").textContent = String(activeOnly.length);
  document.getElementById("dashKpiWaiting").textContent = String(totalWaiting);
  document.getElementById("dashKpiCompleted").textContent = String(totalCompleted);
  document.getElementById("navWaitingBadge").textContent = String(totalWaiting);

  // Bảng danh sách kênh
  const tbody = document.getElementById("accountsTableBody");
  tbody.innerHTML = "";
  for (const acc of allVisible) {
    const tr = document.createElement("tr");
    if (acc.id === state.tableSelectedAccountId) tr.classList.add("selected-row");
    const statusBadge = acc.archived
      ? `<span class="badge badge-muted">Đã ẩn</span>`
      : acc.enabled
      ? `<span class="badge badge-success">Đang chạy</span>`
      : `<span class="badge badge-warning">Đã dừng</span>`;

    tr.innerHTML = `
      <td><strong>${escapeHtml(acc.name)}</strong></td>
      <td>${escapeHtml(acc.groupName || "Mặc định")}</td>
      <td>${statusBadge}</td>
      <td><strong>${acc.waitingCount}</strong></td>
      <td>${acc.scheduledNativeCount + acc.postedCount}</td>
      <td>${acc.nextDue ? formatVietnamDateTime(acc.nextDue) : "—"}</td>
      <td>${acc.username ? `<span class="badge badge-waiting">Đã lưu (${escapeHtml(acc.username)})</span>` : `<span class="hint">Cookie GPMLogin</span>`}</td>
    `;
    tr.addEventListener("click", () => {
      state.tableSelectedAccountId = acc.id;
      if (!acc.archived) {
        state.selectedAccountId = acc.id;
      }
      refreshAll();
    });
    tbody.appendChild(tr);
  }

  const tableAcc = allVisible.find((a) => a.id === state.tableSelectedAccountId);
  const archiveBtn = document.getElementById("btnAccArchive");
  if (tableAcc?.archived) {
    archiveBtn.textContent = "♻️ Khôi phục kênh";
    archiveBtn.classList.remove("btn-danger");
  } else {
    archiveBtn.textContent = "🗑 Xóa / Ẩn kênh";
    archiveBtn.classList.add("btn-danger");
  }
}

/* ============================================================================
 * TAB 2: TẠO BÀI LẺ (CÓ HOẶC KHÔNG GẮN GIỎ HÀNG TIKTOK)
 * ========================================================================== */

function initCreatePostControls() {
  // Gợi ý mốc hẹn mặc định +35 phút tròn 5 phút
  const defaultWhen = roundUpToMinuteStep(Date.now() + 35 * 60 * 1000, 5);
  document.getElementById("singleScheduledWhen").value = formatVietnamDateTime(defaultWhen);
  document.getElementById("batchStartTime").value = formatVietnamDateTime(defaultWhen);

  // Thanh nút chèn nhanh mẫu Hashtag
  const presetBar = document.getElementById("hashtagPresetBar");
  for (const preset of DEFAULT_HASHTAG_PRESETS) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "btn-sm";
    btn.textContent = `+ ${preset.name}`;
    btn.addEventListener("click", () => {
      document.getElementById("singleHashtags").value = preset.tags;
    });
    presetBar.appendChild(btn);
  }

  // Kéo-thả & chọn file video lẻ
  const dropzone = document.getElementById("singleVideoDropzone");
  const fileInput = document.getElementById("singleVideoInput");

  dropzone.addEventListener("click", () => fileInput.click());
  dropzone.addEventListener("dragover", (e) => {
    e.preventDefault();
    dropzone.classList.add("dragover");
  });
  dropzone.addEventListener("dragleave", () => dropzone.classList.remove("dragover"));
  dropzone.addEventListener("drop", (e) => {
    e.preventDefault();
    dropzone.classList.remove("dragover");
    const file = e.dataTransfer?.files?.[0];
    if (file) handleSingleVideoSelected(file);
  });
  fileInput.addEventListener("change", () => {
    const file = fileInput.files?.[0];
    if (file) handleSingleVideoSelected(file);
  });

  // Nút xóa nhanh mô tả & hashtag ở tab Tạo bài lẻ
  document.getElementById("btnClearSingleText").addEventListener("click", () => {
    document.getElementById("singleCaption").value = "";
    document.getElementById("singleHashtags").value = "";
  });

  // 2 thẻ lựa chọn: Chỉ đăng mỗi Video (mặc định) vs Đăng kèm Sản phẩm
  const singleRadioVideo = document.getElementById("singleModeVideoOnly");
  const singleRadioProduct = document.getElementById("singleModeWithProduct");
  const cartCheckbox = document.getElementById("singleAttachCart");

  singleRadioVideo.addEventListener("change", () => {
    if (singleRadioVideo.checked) {
      cartCheckbox.checked = false;
      updateSingleCartUi();
    }
  });
  singleRadioProduct.addEventListener("change", () => {
    if (singleRadioProduct.checked) {
      cartCheckbox.checked = true;
      updateSingleCartUi();
    }
  });
  cartCheckbox.addEventListener("change", updateSingleCartUi);
  updateSingleCartUi();

  // Chế độ hẹn giờ
  const modeSelect = document.getElementById("singleScheduleMode");
  modeSelect.addEventListener("change", updateSingleScheduleModeUi);
  updateSingleScheduleModeUi();

  // Nút chọn nhanh mốc giờ
  document.querySelectorAll(".quick-time-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const mins = Number(btn.dataset.mins || 30);
      const ts = roundUpToMinuteStep(Date.now() + mins * 60 * 1000, 5);
      document.getElementById("singleScheduledWhen").value = formatVietnamDateTime(ts);
    });
  });

  document.getElementById("btnQuickTomorrowMorning").addEventListener("click", () => {
    const tomorrow = Date.now() + 24 * 60 * 60 * 1000;
    const str = formatVietnamDateTime(tomorrow).split(" ")[0] + " 07:00";
    document.getElementById("singleScheduledWhen").value = str;
  });

  document.getElementById("btnResetCreateForm").addEventListener("click", resetSinglePostForm);

  document.getElementById("singlePostForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    await submitSinglePost({ runImmediately: false });
  });

  document.getElementById("btnSaveAndRunImmediately").addEventListener("click", async () => {
    await submitSinglePost({ runImmediately: true });
  });
}

function handleSingleVideoSelected(file) {
  const feedback = document.getElementById("singleFormFeedback");
  if (!isValidVideoFile(file)) {
    feedback.textContent = "Tệp không hợp lệ. Hãy chọn video định dạng .mp4, .mov, .avi, .mkv hoặc .webm có dung lượng > 0.";
    return;
  }
  state.singleSelectedFile = file;
  feedback.textContent = "";
  document.getElementById("singleVideoLabel").textContent = `🎬 Đã chọn: ${file.name} (${formatBytes(file.size)})`;
  document.getElementById("singleVideoSub").textContent = "Nhấp để đổi sang tệp video khác nếu cần.";
}

function updateSingleCartUi() {
  const checked = document.getElementById("singleAttachCart").checked;
  document.getElementById("singleModeVideoOnly").checked = !checked;
  document.getElementById("singleModeWithProduct").checked = checked;

  document.getElementById("singleCardVideoOnly").classList.toggle("selected-video", !checked);
  document.getElementById("singleCardWithProduct").classList.toggle("selected-shop", checked);

  const panel = document.getElementById("singleCartPanel");
  const fields = document.getElementById("singleCartFields");
  const badge = document.getElementById("singleCartStateBadge");

  panel.classList.toggle("hidden", !checked);
  fields.classList.toggle("hidden", !checked);
  badge.textContent = checked ? "🛒 Đang BẬT (CÓ gắn sản phẩm)" : "Chỉ đăng Video";
}

function updateSingleScheduleModeUi() {
  const mode = document.getElementById("singleScheduleMode").value;
  const info = SCHEDULE_MODES[mode];
  document.getElementById("singleScheduleModeHint").textContent = info?.description || "";
  document.getElementById("singleDateTimeGroup").classList.toggle("hidden", mode === "post_now");
}

function resetSinglePostForm() {
  state.singleSelectedFile = null;
  state.editingExistingVideoMeta = null;
  document.getElementById("editPostId").value = "";
  document.getElementById("createFormHeading").textContent =
    "Đăng hoặc Hẹn giờ 1 Video lẻ";
  document.getElementById("btnResetCreateForm").classList.add("hidden");
  document.getElementById("singleVideoInput").value = "";
  document.getElementById("singleVideoLabel").textContent =
    "📂 Nhấp để chọn video hoặc kéo-thả tệp video vào đây";
  document.getElementById("singleVideoSub").textContent =
    "Video sẽ được lưu đệm an toàn vào kho cục bộ của Extension cho tới khi đăng xong.";
  document.getElementById("singleCaption").value = "";
  document.getElementById("singleHashtags").value = "";
  document.getElementById("singleAttachCart").checked = false;
  document.getElementById("singleProductQuery").value = "";
  document.getElementById("singleProductAlias").value = "";
  document.getElementById("singleProductIndex").value = "1";
  document.getElementById("singleOnCartMissing").value = "fail";
  document.getElementById("singleScheduleMode").value = "tiktok_native";
  const nextSlot = roundUpToMinuteStep(Date.now() + 35 * 60 * 1000, 5);
  document.getElementById("singleScheduledWhen").value = formatVietnamDateTime(nextSlot);
  document.getElementById("singleFormFeedback").textContent = "";
  updateSingleCartUi();
  updateSingleScheduleModeUi();
}

async function submitSinglePost({ runImmediately = false }) {
  const feedback = document.getElementById("singleFormFeedback");
  feedback.textContent = "";

  const acc = getCurrentAccount();
  if (!acc) {
    feedback.textContent = "Vui lòng chọn hoặc tạo một hồ sơ kênh TikTok trước.";
    return;
  }

  const editId = document.getElementById("editPostId").value
    ? Number(document.getElementById("editPostId").value)
    : null;

  if (!state.singleSelectedFile && !state.editingExistingVideoMeta) {
    feedback.textContent = "Vui lòng chọn tệp video cần đăng.";
    return;
  }

  const attachCart = document.getElementById("singleAttachCart").checked;
  const productQuery = document.getElementById("singleProductQuery").value.trim();
  if (attachCart && !productQuery) {
    feedback.textContent = "Bạn đã BẬT gắn giỏ hàng TikTok — vui lòng nhập Tên hoặc Mã ID sản phẩm cần tìm (hoặc tắt gắn giỏ hàng).";
    return;
  }

  const scheduleMode = document.getElementById("singleScheduleMode").value;
  const now = Date.now();
  let due = now;

  try {
    if (scheduleMode !== "post_now") {
      due = parseVietnamDateTime(document.getElementById("singleScheduledWhen").value, now, {
        mustBeFuture: true
      });
      if (scheduleMode === "tiktok_native") {
        const settings = await getSettings();
        due = normalizeTikTokNativeTime(due, now, settings.minNativeLeadMinutes || 22);
      }
    }
  } catch (err) {
    feedback.textContent = err.message || String(err);
    return;
  }

  try {
    let videoMeta = state.editingExistingVideoMeta;
    if (state.singleSelectedFile) {
      feedback.style.color = "var(--accent)";
      feedback.textContent = "Đang lưu tệp video vào kho hàng đợi cục bộ…";
      videoMeta = await saveVideoBlob(state.singleSelectedFile);
    }

    const postId = await savePost({
      id: editId,
      accountId: acc.id,
      ...videoMeta,
      caption: document.getElementById("singleCaption").value.trim(),
      hashtags: document.getElementById("singleHashtags").value.trim(),
      attachCart,
      productQuery: attachCart ? productQuery : "",
      productAlias: attachCart ? document.getElementById("singleProductAlias").value.trim() : "",
      productIndex: attachCart
        ? Math.max(0, Number(document.getElementById("singleProductIndex").value || 1) - 1)
        : 0,
      onCartMissing: document.getElementById("singleOnCartMissing").value,
      scheduleMode,
      due,
      executeAt: scheduleMode === "extension_queue" ? due : now
    });

    await appendLog(
      `Đã lưu bài #${postId} "${videoMeta.videoName}" (${attachCart ? `🛒 Có giỏ hàng: ${productQuery}` : "Không giỏ hàng"}) · ${SCHEDULE_MODES[scheduleMode]?.shortLabel}`,
      "info",
      postId
    );

    resetSinglePostForm();
    await refreshAll();
    switchTab("tab-queue");

    if (runImmediately) {
      await setAccountEnabled(acc.id, true);
      chrome.runtime.sendMessage({ type: "TRIGGER_DISPATCH_NOW", postId });
    } else if (scheduleMode !== "extension_queue" && acc.enabled) {
      chrome.runtime.sendMessage({ type: "TRIGGER_DISPATCH_NOW" });
    }
  } catch (err) {
    feedback.style.color = "var(--error)";
    feedback.textContent = err.message || String(err);
  }
}

async function openPostForEdit(postId) {
  const post = await getPost(postId);
  if (!post) return;

  state.singleSelectedFile = null;
  state.editingExistingVideoMeta = {
    videoKey: post.videoKey,
    videoName: post.videoName,
    videoType: post.videoType,
    videoSize: post.videoSize
  };

  document.getElementById("editPostId").value = String(post.id);
  document.getElementById("createFormHeading").textContent = `Chỉnh sửa / Thử lại Bài đăng #${post.id}`;
  document.getElementById("btnResetCreateForm").classList.remove("hidden");
  document.getElementById("singleVideoLabel").textContent =
    `🎬 Đang giữ video đã lưu: ${post.videoName} (${formatBytes(post.videoSize)})`;
  document.getElementById("singleVideoSub").textContent =
    "Nhấp vào đây nếu bạn muốn thay bằng tệp video khác.";
  document.getElementById("singleCaption").value = post.caption || "";
  document.getElementById("singleHashtags").value = post.hashtags || "";
  document.getElementById("singleAttachCart").checked = Boolean(post.attachCart);
  document.getElementById("singleProductQuery").value = post.productQuery || "";
  document.getElementById("singleProductAlias").value = post.productAlias || "";
  document.getElementById("singleProductIndex").value = String((post.productIndex || 0) + 1);
  document.getElementById("singleOnCartMissing").value = post.onCartMissing || "fail";
  document.getElementById("singleScheduleMode").value = post.scheduleMode || "tiktok_native";
  document.getElementById("singleScheduledWhen").value = formatVietnamDateTime(
    Math.max(post.due || Date.now(), Date.now() + 25 * 60 * 1000)
  );
  updateSingleCartUi();
  updateSingleScheduleModeUi();
  switchTab("tab-create");
}

/* ============================================================================
 * TAB 3: LÊN LỊCH LÔ 50 VIDEO / THƯ MỤC (HỖ TRỢ SP1..SP50 + SP.XLSX / SP.CSV)
 * ========================================================================== */

function updateBatchModeUi() {
  const isWithProduct = document.getElementById("batchModeWithProduct").checked;
  document.getElementById("batchAttachCartDefault").checked = isWithProduct;

  document.getElementById("batchCardVideoOnly").classList.toggle("selected-video", !isWithProduct);
  document.getElementById("batchCardWithProduct").classList.toggle("selected-shop", isWithProduct);

  document.getElementById("batchProductSection").classList.toggle("hidden", !isWithProduct);
  document.getElementById("batchPreviewCartToolbar").classList.toggle("hidden", !isWithProduct);
  document.getElementById("batchCommitModeText").textContent = isWithProduct
    ? "Kèm gắn sản phẩm"
    : "Chỉ đăng Video - Không sản phẩm";
  document.getElementById("batchPreviewModeBadge").textContent = isWithProduct
    ? "🛒 Chế độ: Đăng kèm Sản phẩm"
    : "🎬 Chế độ: Chỉ đăng mỗi Video (Không gắn sản phẩm)";
}

function initBatchControls() {
  // 0. Lựa chọn 2 chế độ: Chỉ đăng mỗi Video (mặc định) vs Đăng kèm Sản phẩm
  const radioVideoOnly = document.getElementById("batchModeVideoOnly");
  const radioWithProduct = document.getElementById("batchModeWithProduct");
  radioVideoOnly.addEventListener("change", () => {
    updateBatchModeUi();
    rebuildBatchPreview();
  });
  radioWithProduct.addEventListener("change", () => {
    updateBatchModeUi();
    rebuildBatchPreview();
  });
  updateBatchModeUi();

  // 1. Quét thư mục bằng File System Access API (hỗ trợ cả thư mục thường lẫn SP1..SP50!)
  document.getElementById("btnPickBatchDirectory").addEventListener("click", async () => {
    if (!window.showDirectoryPicker) {
      document.getElementById("batchFilesInput").click();
      return;
    }
    try {
      const wantDelete = document.getElementById("batchDeleteOriginalFiles").checked;
      const dirHandle = await window.showDirectoryPicker({
        mode: wantDelete ? "readwrite" : "read"
      });
      await scanDirectoryHandle(dirHandle);
    } catch (err) {
      if (err?.name !== "AbortError") {
        document.getElementById("batchFeedbackText").textContent = `Lỗi đọc thư mục: ${err.message}`;
      }
    }
  });

  // 2. Chọn nhiều tệp video trực tiếp
  const batchFilesInput = document.getElementById("batchFilesInput");
  document.getElementById("btnPickBatchFiles").addEventListener("click", () => batchFilesInput.click());
  batchFilesInput.addEventListener("change", () => {
    const files = Array.from(batchFilesInput.files || []).filter(isValidVideoFile);
    files.sort((a, b) => naturalCompare(a.name, b.name));
    state.batchRawVideos = files.map((file, idx) => ({
      file,
      spNumber: idx + 1,
      sourceLabel: file.name,
      parentDirHandle: null,
      entryName: file.name
    }));
    document.getElementById("batchSourceSummary").textContent =
      `Đã chọn ${state.batchRawVideos.length} tệp video hợp lệ.`;
    rebuildBatchPreview();
  });

  // 3. Nạp file Excel SP.xlsx / SP.csv (khi bật chế độ kèm sản phẩm)
  const sheetInput = document.getElementById("batchSpreadsheetInput");
  document.getElementById("btnImportSpreadsheet").addEventListener("click", () => sheetInput.click());
  sheetInput.addEventListener("change", async () => {
    const file = sheetInput.files?.[0];
    if (!file) return;
    try {
      const rows = await parseMetadataFile(file);
      state.batchImportedMeta = rows;
      document.getElementById("batchProductLines").value = rows.map((r) => r.product).join("\n");
      if (rows.some((r) => r.product)) {
        document.getElementById("batchModeWithProduct").checked = true;
        updateBatchModeUi();
      }
      document.getElementById("batchMetaSummary").textContent =
        `✅ Đã nạp ${rows.length} dòng sản phẩm/mô tả từ tệp "${file.name}".`;
      rebuildBatchPreview();
    } catch (err) {
      document.getElementById("batchMetaSummary").textContent =
        `❌ Không đọc được tệp ${file.name}: ${err.message}`;
    }
  });

  // Nút tiện ích mô tả nhanh
  document.getElementById("btnBatchClearCaption").addEventListener("click", () => {
    document.getElementById("batchDefaultCaption").value = "";
    document.getElementById("batchUseFilenameAsCaption").checked = false;
    rebuildBatchPreview();
  });

  document.getElementById("btnBatchAddDefaultTags").addEventListener("click", () => {
    const cur = document.getElementById("batchDefaultCaption").value.trim();
    const tags = "#viral #trending #fyp";
    document.getElementById("batchDefaultCaption").value = cur ? `${cur} ${tags}` : tags;
    rebuildBatchPreview();
  });

  document.getElementById("batchUseFilenameAsCaption").addEventListener("change", rebuildBatchPreview);
  document.getElementById("batchMaxVideos").addEventListener("input", rebuildBatchPreview);
  document.getElementById("batchAttachCartDefault").addEventListener("change", rebuildBatchPreview);
  document.getElementById("batchProductLines").addEventListener("input", rebuildBatchPreview);
  document.getElementById("batchDefaultCaption").addEventListener("input", rebuildBatchPreview);
  document.getElementById("btnGenerateBatchPreview").addEventListener("click", rebuildBatchPreview);

  document.getElementById("btnBatchCheckAllCart").addEventListener("click", () => {
    state.batchPreviewItems.forEach((item) => {
      item.attachCart = true;
    });
    renderBatchPreviewTable();
  });

  document.getElementById("btnBatchUncheckAllCart").addEventListener("click", () => {
    state.batchPreviewItems.forEach((item) => {
      item.attachCart = false;
    });
    renderBatchPreviewTable();
  });

  document.getElementById("btnCommitBatch").addEventListener("click", commitBatchToQueue);
}

async function scanDirectoryHandle(rootHandle) {
  const spFolders = [];
  const flatVideoEntries = [];

  for await (const [name, entry] of rootHandle.entries()) {
    if (entry.kind === "directory") {
      const spMatch = name.match(/^sp\s*(\d+)$/i);
      if (spMatch) {
        spFolders.push({ spNumber: Number(spMatch[1]), name, handle: entry });
      }
    } else if (entry.kind === "file") {
      const file = await entry.getFile();
      if (isValidVideoFile(file)) {
        flatVideoEntries.push({ name, file });
      }
    }
  }

  const collected = [];

  if (spFolders.length > 0) {
    // Chế độ SP1 -> SP50 (kế thừa từ srcold/3_select_video.py)
    spFolders.sort((a, b) => a.spNumber - b.spNumber);
    for (const sp of spFolders) {
      const subVideos = [];
      for await (const [subName, subEntry] of sp.handle.entries()) {
        if (subEntry.kind === "file") {
          const f = await subEntry.getFile();
          if (isValidVideoFile(f)) subVideos.push({ subName, file: f });
        }
      }
      subVideos.sort((a, b) => naturalCompare(a.subName, b.subName));
      if (subVideos.length > 0) {
        collected.push({
          file: subVideos[0].file,
          spNumber: sp.spNumber,
          sourceLabel: `${sp.name}/${subVideos[0].subName}`,
          parentDirHandle: sp.handle,
          entryName: subVideos[0].subName
        });
      }
    }
    document.getElementById("batchSourceSummary").textContent =
      `📁 Đã quét thư mục cấu trúc SP ("${rootHandle.name}"): Tìm thấy ${collected.length} thư mục SP có video!`;
  } else {
    // Chế độ thư mục phẳng (kế thừa từ autopost/scheduling/folder_batch.py)
    flatVideoEntries.sort((a, b) => naturalCompare(a.name, b.name));
    flatVideoEntries.forEach((item, idx) => {
      collected.push({
        file: item.file,
        spNumber: idx + 1,
        sourceLabel: item.name,
        parentDirHandle: rootHandle,
        entryName: item.name
      });
    });
    document.getElementById("batchSourceSummary").textContent =
      `📁 Đã quét thư mục "${rootHandle.name}": Tìm thấy ${collected.length} tệp video (đã xếp theo thứ tự tên tự nhiên).`;
  }

  state.batchRawVideos = collected;
  rebuildBatchPreview();
}

function rebuildBatchPreview() {
  const feedback = document.getElementById("batchFeedbackText");
  feedback.textContent = "";

  const maxLimit = Math.max(1, Math.min(200, Number(document.getElementById("batchMaxVideos").value || 50)));
  const activeVideos = state.batchRawVideos.slice(0, maxLimit);

  if (!activeVideos.length) {
    state.batchPreviewItems = [];
    document.getElementById("batchPreviewSection").classList.add("hidden");
    document.getElementById("btnCommitBatch").disabled = true;
    document.getElementById("batchCommitCount").textContent = "0";
    return;
  }

  let startTs;
  try {
    startTs = parseVietnamDateTime(document.getElementById("batchStartTime").value, Date.now(), {
      mustBeFuture: false
    });
  } catch (err) {
    feedback.textContent = err.message;
    return;
  }

  const scheduleMode = document.getElementById("batchScheduleMode").value;
  const intervalMin = Math.max(1, Number(document.getElementById("batchIntervalMin").value || 20));
  const intervalMax = Math.max(intervalMin, Number(document.getElementById("batchIntervalMax").value || 27));
  const unit = document.getElementById("batchIntervalUnit").value;

  const slots = generateScheduleSlots({
    startTimestampMs: startTs,
    count: activeVideos.length,
    intervalMin,
    intervalMax,
    unit,
    minuteStep: scheduleMode === "tiktok_native" ? 5 : 1,
    minLeadMinutes: scheduleMode === "tiktok_native" ? 25 : 2
  });

  const isWithProductMode = document.getElementById("batchModeWithProduct").checked;
  const useFilename = document.getElementById("batchUseFilenameAsCaption").checked;

  const productLines = document
    .getElementById("batchProductLines")
    .value.split(/\r?\n/)
    .map((s) => s.trim());

  const defaultCaptionRaw = document.getElementById("batchDefaultCaption").value.trim();

  state.batchPreviewItems = activeVideos.map((vid, idx) => {
    const lookupIndex = vid.spNumber ? vid.spNumber - 1 : idx;
    const metaRow = isWithProductMode ? state.batchImportedMeta[lookupIndex] || null : null;
    const productFromLine =
      productLines[lookupIndex] !== undefined
        ? productLines[lookupIndex]
        : productLines[idx] || "";
    const productQuery = isWithProductMode ? (productFromLine || metaRow?.product || "") : "";

    const baseFileTitle = vid.file.name.replace(/\.[^.]+$/, "");
    let combinedCaption = "";
    if (metaRow?.caption || metaRow?.hashtags) {
      combinedCaption = buildFullCaption(metaRow.caption, metaRow.hashtags || defaultCaptionRaw);
    } else if (useFilename) {
      combinedCaption = buildFullCaption(baseFileTitle, defaultCaptionRaw);
    } else {
      combinedCaption = defaultCaptionRaw;
    }

    return {
      rawVideo: vid,
      dueText: formatVietnamDateTime(slots[idx]),
      attachCart: isWithProductMode && Boolean(productQuery),
      productQuery,
      captionText: combinedCaption
    };
  });

  document.getElementById("batchPreviewSection").classList.remove("hidden");
  document.getElementById("btnCommitBatch").disabled = false;
  document.getElementById("batchCommitCount").textContent = String(state.batchPreviewItems.length);
  renderBatchPreviewTable();
}

function renderBatchPreviewTable() {
  const isWithProductMode = document.getElementById("batchModeWithProduct").checked;
  const thead = document.getElementById("batchPreviewTableHead");
  const tbody = document.getElementById("batchPreviewTableBody");

  if (isWithProductMode) {
    thead.innerHTML = `
      <tr>
        <th>#</th>
        <th>Tệp Video</th>
        <th>Giờ hẹn đăng (VN)</th>
        <th>Gắn giỏ hàng?</th>
        <th>Tên / ID sản phẩm tìm trong giỏ</th>
        <th>Mô tả & Hashtag (Tùy chọn)</th>
      </tr>
    `;
  } else {
    thead.innerHTML = `
      <tr>
        <th>#</th>
        <th>Tệp Video</th>
        <th>Giờ hẹn đăng (VN)</th>
        <th>Loại bài</th>
        <th>Mô tả & Hashtag (Tùy chọn — có thể để trống)</th>
      </tr>
    `;
  }

  tbody.innerHTML = "";

  state.batchPreviewItems.forEach((item, idx) => {
    const tr = document.createElement("tr");
    if (isWithProductMode) {
      tr.innerHTML = `
        <td><strong>#${idx + 1}</strong></td>
        <td>
          <div style="font-weight:600;word-break:break-all;">${escapeHtml(item.rawVideo.sourceLabel)}</div>
          <div class="hint">${formatBytes(item.rawVideo.file.size)}</div>
        </td>
        <td><input type="text" class="pv-due" value="${escapeAttr(item.dueText)}" style="width:145px;" /></td>
        <td style="text-align:center;">
          <input type="checkbox" class="pv-cart" ${item.attachCart ? "checked" : ""} style="width:18px;height:18px;accent-color:var(--shop);" />
        </td>
        <td>
          <input
            type="text"
            class="pv-prod"
            value="${escapeAttr(item.productQuery)}"
            placeholder="${item.attachCart ? "Nhập tên/ID SP bắt buộc..." : "(Không gắn giỏ hàng)"}"
            style="width:100%;min-width:210px;"
          />
        </td>
        <td>
          <input type="text" class="pv-cap" value="${escapeAttr(item.captionText)}" placeholder="(Để trống nếu chỉ đăng video)" style="width:100%;min-width:190px;" />
        </td>
      `;

      const cartChk = tr.querySelector(".pv-cart");
      const prodInp = tr.querySelector(".pv-prod");
      cartChk.addEventListener("change", () => {
        item.attachCart = cartChk.checked;
        prodInp.placeholder = item.attachCart ? "Nhập tên/ID SP bắt buộc..." : "(Không gắn giỏ hàng)";
      });
      prodInp.addEventListener("input", () => {
        item.productQuery = prodInp.value.trim();
      });
    } else {
      item.attachCart = false;
      tr.innerHTML = `
        <td><strong>#${idx + 1}</strong></td>
        <td>
          <div style="font-weight:600;word-break:break-all;">${escapeHtml(item.rawVideo.sourceLabel)}</div>
          <div class="hint">${formatBytes(item.rawVideo.file.size)}</div>
        </td>
        <td><input type="text" class="pv-due" value="${escapeAttr(item.dueText)}" style="width:150px;" /></td>
        <td><span class="badge badge-running">🎬 Chỉ đăng Video</span></td>
        <td>
          <input type="text" class="pv-cap" value="${escapeAttr(item.captionText)}" placeholder="(Để trống nếu chỉ đăng mỗi video)" style="width:100%;min-width:240px;" />
        </td>
      `;
    }

    tr.querySelector(".pv-due").addEventListener("input", (e) => {
      item.dueText = e.target.value;
    });
    tr.querySelector(".pv-cap").addEventListener("input", (e) => {
      item.captionText = e.target.value;
    });

    tbody.appendChild(tr);
  });
}

async function commitBatchToQueue() {
  const feedback = document.getElementById("batchFeedbackText");
  const acc = getCurrentAccount();
  if (!acc || !state.batchPreviewItems.length) return;

  const scheduleMode = document.getElementById("batchScheduleMode").value;
  const onCartMissing = document.getElementById("batchOnCartMissing").value;
  const deleteOriginals = document.getElementById("batchDeleteOriginalFiles").checked;
  const now = Date.now();

  // Kiểm tra dữ liệu hợp lệ trước khi lưu
  const validated = [];
  for (let i = 0; i < state.batchPreviewItems.length; i++) {
    const row = state.batchPreviewItems[i];
    if (row.attachCart && !row.productQuery.trim()) {
      feedback.style.color = "var(--error)";
      feedback.textContent = `Dòng #${i + 1} (${row.rawVideo.sourceLabel}) đang bật gắn giỏ hàng nhưng chưa có Tên/ID sản phẩm!`;
      return;
    }
    try {
      const due = parseVietnamDateTime(row.dueText, now, { mustBeFuture: true });
      validated.push({ ...row, due });
    } catch (err) {
      feedback.style.color = "var(--error)";
      feedback.textContent = `Lỗi giờ hẹn ở dòng #${i + 1}: ${err.message}`;
      return;
    }
  }

  const commitBtn = document.getElementById("btnCommitBatch");
  commitBtn.disabled = true;

  try {
    const itemsToSave = [];
    let deletedFilesCount = 0;

    for (let i = 0; i < validated.length; i++) {
      const v = validated[i];
      feedback.style.color = "var(--accent)";
      feedback.textContent = `Đang sao lưu video ${i + 1}/${validated.length} vào kho hàng đợi…`;

      const videoMeta = await saveVideoBlob(v.rawVideo.file);
      itemsToSave.push({
        ...videoMeta,
        caption: v.captionText,
        hashtags: "",
        attachCart: Boolean(v.attachCart),
        productQuery: v.attachCart ? v.productQuery.trim() : "",
        productAlias: "",
        productIndex: 0,
        onCartMissing,
        scheduleMode,
        due: v.due,
        executeAt: scheduleMode === "extension_queue" ? v.due : now
      });

      if (deleteOriginals && v.rawVideo.parentDirHandle && v.rawVideo.entryName) {
        try {
          const perm = await v.rawVideo.parentDirHandle.requestPermission({ mode: "readwrite" });
          if (perm === "granted") {
            await v.rawVideo.parentDirHandle.removeEntry(v.rawVideo.entryName);
            deletedFilesCount++;
          }
        } catch (_) {}
      }
    }

    await saveBatchPosts({
      accountId: acc.id,
      batchName: `Lô ${itemsToSave.length} video (${formatVietnamDateTime(now)})`,
      items: itemsToSave
    });

    const cartCount = itemsToSave.filter((x) => x.attachCart).length;
    const summaryMsg = `✅ Đã lên lịch ${itemsToSave.length} bài (${cartCount} bài gắn giỏ hàng, ${itemsToSave.length - cartCount} bài không giỏ hàng)${deletedFilesCount ? ` · Đã xóa ${deletedFilesCount} tệp gốc` : ""}.`;
    await appendLog(summaryMsg, "success");

    state.batchRawVideos = [];
    state.batchPreviewItems = [];
    rebuildBatchPreview();
    await refreshAll();
    switchTab("tab-queue");

    if (acc.enabled) {
      chrome.runtime.sendMessage({ type: "TRIGGER_DISPATCH_NOW" });
    }
  } catch (err) {
    feedback.style.color = "var(--error)";
    feedback.textContent = `Lỗi khi lưu lô video: ${err.message || err}`;
    commitBtn.disabled = false;
  }
}

/* ============================================================================
 * TAB 4: HÀNG ĐỢI & LIVE CONSOLE
 * ========================================================================== */

async function loadQueueAndLogs() {
  const acc = getCurrentAccount();
  const filter = document.getElementById("queueStatusFilter").value;
  const posts = acc ? await listPosts({ accountId: acc.id, statusFilter: filter }) : [];

  const tbody = document.getElementById("queueTableBody");
  tbody.innerHTML = "";

  if (!posts.some((p) => p.id === state.selectedQueuePostId)) {
    state.selectedQueuePostId = posts[0]?.id || null;
  }

  for (const p of posts) {
    const tr = document.createElement("tr");
    if (p.id === state.selectedQueuePostId) tr.classList.add("selected-row");
    const st = POST_STATUSES[p.status] || { label: p.status, badge: "badge-muted" };
    const modeInfo = SCHEDULE_MODES[p.scheduleMode] || { shortLabel: p.scheduleMode };
    const cartCell = p.attachCart
      ? `<span class="badge badge-cart" title="${escapeAttr(p.productQuery)}">🛒 ${escapeHtml(truncate(p.productQuery, 26))}</span>`
      : `<span class="hint">Không gắn</span>`;

    tr.innerHTML = `
      <td>#${p.id}</td>
      <td><strong>${escapeHtml(p.videoName)}</strong></td>
      <td>${cartCell}</td>
      <td>${escapeHtml(modeInfo.shortLabel)}</td>
      <td>${formatVietnamDateTime(p.due)}</td>
      <td><span class="badge ${st.badge}">${st.label}</span></td>
    `;
    tr.addEventListener("click", () => {
      state.selectedQueuePostId = p.id;
      loadQueueAndLogs();
    });
    tr.addEventListener("dblclick", () => {
      if (["waiting", "failed", "unknown"].includes(p.status)) {
        openPostForEdit(p.id);
      }
    });
    tbody.appendChild(tr);
  }

  const selected = posts.find((p) => p.id === state.selectedQueuePostId) || null;
  const canEdit = selected && ["waiting", "failed", "unknown", "cancelled"].includes(selected.status);
  const canForceRun = selected && ["waiting", "failed", "unknown"].includes(selected.status);
  const canCancel = selected && selected.status === "waiting";

  document.getElementById("btnQueueForceRunSelected").disabled = !canForceRun;
  document.getElementById("btnQueueEditSelected").disabled = !canEdit;
  document.getElementById("btnQueueCancelSelected").disabled = !canCancel;
  document.getElementById("btnQueueDeleteSelected").disabled = !selected || selected.status === "running";

  const detailEl = document.getElementById("queueSelectedDetail");
  if (selected) {
    detailEl.textContent =
      selected.detail ||
      `Bài #${selected.id}: ${selected.videoName} · ${selected.attachCart ? `🛒 Giỏ hàng: "${selected.productQuery}"` : "Không gắn giỏ hàng"} · Mô tả: ${truncate(buildFullCaption(selected.caption, selected.hashtags), 90) || "(trống)"}`;
  } else {
    detailEl.textContent = posts.length
      ? "Chọn một bài để xem chi tiết."
      : "Hàng đợi trống. Hãy sang mục 'Tạo bài & Giỏ hàng' hoặc 'Lên lịch Lô / Thư mục' để thêm bài.";
  }

  // Live logs
  const logs = await listLogs(100);
  const consoleEl = document.getElementById("liveLogConsole");
  consoleEl.innerHTML = logs.length
    ? logs
        .map(
          (l) =>
            `<div class="log-line ${escapeAttr(l.level)}">[${formatVietnamDateTime(l.timestamp)}] ${escapeHtml(l.message)}</div>`
        )
        .join("")
    : `<div class="log-line">Chưa có nhật ký hoạt động.</div>`;
}

/* ============================================================================
 * TAB 5: TRỢ LÝ STUDIO 1-CLICK (ASSISTED COMPANION MODE)
 * ========================================================================== */

async function loadCompanionPanel() {
  const acc = getCurrentAccount();
  const waiting = acc ? await listPosts({ accountId: acc.id, statusFilter: "waiting" }) : [];
  const emptyEl = document.getElementById("companionEmptyState");
  const activeEl = document.getElementById("companionActivePanel");

  if (!waiting.length) {
    emptyEl.classList.remove("hidden");
    activeEl.classList.add("hidden");
    return;
  }

  emptyEl.classList.add("hidden");
  activeEl.classList.remove("hidden");

  const current = waiting[0];
  document.getElementById("compStepIndicator").textContent = `Bài chờ tiếp theo (Còn ${waiting.length} bài)`;
  document.getElementById("compVideoTitle").textContent = `#${current.id} — ${current.videoName}`;
  document.getElementById("compScheduledTime").textContent = `🕒 Giờ hẹn: ${formatVietnamDateTime(current.due)}`;
  document.getElementById("compCaptionPreview").textContent =
    buildFullCaption(current.caption, current.hashtags) || "(Không có mô tả)";
  document.getElementById("compProductPreview").textContent = current.attachCart
    ? `🛒 CÓ gắn giỏ hàng: ${current.productQuery}`
    : "Không gắn giỏ hàng";

  const fb = document.getElementById("compActionFeedback");

  document.getElementById("btnCompInjectVideo").onclick = async () => {
    fb.textContent = "⏳ Đang mở/tìm tab TikTok Studio và nạp tệp video…";
    const res = await chrome.runtime.sendMessage({
      type: "COMPANION_INJECT_VIDEO",
      postId: current.id
    });
    fb.textContent = res?.ok
      ? `✅ Đã nạp video "${current.videoName}" thẳng vào ô Upload TikTok Studio!`
      : `❌ Lỗi nạp video: ${res?.error || "Không xác định"}`;
  };

  document.getElementById("btnCompCopyCaption").onclick = async () => {
    await navigator.clipboard.writeText(buildFullCaption(current.caption, current.hashtags));
    fb.textContent = "📋 Đã copy Mô tả + Hashtag vào Clipboard!";
  };

  document.getElementById("btnCompCopyProduct").onclick = async () => {
    await navigator.clipboard.writeText(current.productQuery || "");
    fb.textContent = current.productQuery
      ? `📋 Đã copy tên sản phẩm: "${current.productQuery}"`
      : "Bài này không cấu hình tên sản phẩm.";
  };

  document.getElementById("btnCompMarkDoneNext").onclick = async () => {
    await transitionPost(
      current.id,
      "waiting",
      "scheduled_native",
      "Người vận hành đã xác nhận hoàn tất trong Trợ lý 1-Click."
    );
    fb.textContent = `✅ Đã đánh dấu hoàn tất bài #${current.id} và chuyển sang bài tiếp theo!`;
    await refreshAll();
  };
}

/* ============================================================================
 * TAB 6: THỐNG KÊ LƯỢT XEM (TIKTOK ANALYTICS) & XUẤT CSV
 * ========================================================================== */

async function loadAnalyticsPanel() {
  const acc = getCurrentAccount();
  if (!acc) return;

  const { snapshots, daily, videos } = await getAccountAnalytics(acc.id);
  const latest = snapshots[0] || null;
  const previous = snapshots[1] || null;

  if (latest && latest.totalViews != null) {
    const compact = formatCompact(latest.totalViews);
    document.getElementById("anaTotalViews").textContent = compact;
    document.getElementById("dashKpiViews").textContent = compact;
    document.getElementById("anaPeriodHint").textContent = latest.period || "Số liệu từ TikTok Studio";
    document.getElementById("dashKpiViewsHint").textContent =
      `Cập nhật: ${formatVietnamDateTime(latest.capturedAt)}`;
    document.getElementById("anaNoteText").textContent = latest.note || "Đã đồng bộ từ TikTok Studio.";

    if (previous && previous.totalViews != null) {
      const delta = latest.totalViews - previous.totalViews;
      document.getElementById("anaDeltaViews").textContent =
        delta >= 0 ? `+${formatInt(delta)}` : formatInt(delta);
    } else {
      document.getElementById("anaDeltaViews").textContent = "—";
    }
  } else {
    document.getElementById("anaTotalViews").textContent = "—";
    document.getElementById("anaDeltaViews").textContent = "—";
    document.getElementById("dashKpiViews").textContent = "—";
  }

  document.getElementById("anaVideoCount").textContent = String(videos.length);

  const dailyBody = document.getElementById("anaDailyBody");
  dailyBody.innerHTML = daily.length
    ? daily
        .map((d) => `<tr><td>${escapeHtml(d.day)}</td><td><strong>${formatInt(d.views)}</strong></td></tr>`)
        .join("")
    : `<tr><td colspan="2" class="hint">Chưa có dữ liệu theo ngày.</td></tr>`;

  const videoBody = document.getElementById("anaVideosBody");
  videoBody.innerHTML = videos.length
    ? videos
        .map(
          (v) =>
            `<tr><td>${escapeHtml(truncate(v.title, 56))}</td><td><strong>${formatInt(v.views)}</strong></td><td>${escapeHtml(v.published || "—")}</td></tr>`
        )
        .join("")
    : `<tr><td colspan="3" class="hint">Chưa có dữ liệu từng video.</td></tr>`;
}

async function exportAnalyticsCsv() {
  const acc = getCurrentAccount();
  if (!acc) return;
  const { snapshots, daily, videos } = await getAccountAnalytics(acc.id);

  const csvRows = [["Loại", "Ngày / Video", "Lượt xem", "Ghi chú"]];
  for (const d of daily) {
    csvRows.push(["Theo ngày", d.day, String(d.views), ""]);
  }
  for (const v of videos) {
    csvRows.push(["Theo video", v.title, String(v.views), v.published || ""]);
  }
  for (const s of snapshots) {
    csvRows.push([
      "Lần quét",
      formatVietnamDateTime(s.capturedAt),
      String(s.totalViews ?? ""),
      s.period || s.note || ""
    ]);
  }

  const csvContent =
    "\uFEFF" +
    csvRows
      .map((row) =>
        row.map((cell) => `"${String(cell ?? "").replace(/"/g, '""')}"`).join(",")
      )
      .join("\r\n");

  const blob = new Blob([csvContent], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `autopost-luot-xem-${acc.id}.csv`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

/* ============================================================================
 * TAB 7: CÀI ĐẶT HỆ THỐNG
 * ========================================================================== */

async function loadSettingsForm() {
  const s = await getSettings();
  document.getElementById("setCooldownSeconds").value = String(s.cooldownSeconds ?? 20);
  document.getElementById("setMinLeadMinutes").value = String(s.minNativeLeadMinutes ?? 22);
  document.getElementById("setShowFloatingCompanion").checked = Boolean(s.showFloatingCompanion);
  document.getElementById("setAutoRetryLogin").checked = Boolean(s.autoRetryLogin);
  document.getElementById("setCloseTabWhenIdle").checked = Boolean(s.closeUploadTabWhenIdle);
}

/* ============================================================================
 * GẮN SỰ KIỆN NÚT BẤM CHUNG & KHỞI TẠO
 * ========================================================================== */

function bindGlobalEvents() {
  // Sidebar tabs
  document.querySelectorAll(".sidebar .nav-btn[data-tab]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.activePlatform = "tiktok";
      document.querySelectorAll(".platform-btn").forEach((b) => {
        b.classList.toggle("active", b.dataset.platform === "tiktok");
      });
      switchTab(btn.dataset.tab);
    });
  });

  // Platform switcher
  document.querySelectorAll(".platform-btn").forEach((btn) => {
    btn.addEventListener("click", () => switchPlatform(btn.dataset.platform));
  });

  // Đổi kênh trên Header
  document.getElementById("activeAccountSelect").addEventListener("change", (e) => {
    state.selectedAccountId = Number(e.target.value);
    state.tableSelectedAccountId = state.selectedAccountId;
    refreshAll();
  });

  document.getElementById("btnHeaderRunNow").addEventListener("click", async () => {
    const acc = getCurrentAccount();
    if (acc) await setAccountEnabled(acc.id, true);
    chrome.runtime.sendMessage({ type: "TRIGGER_DISPATCH_NOW" });
    await refreshAll();
  });

  document.getElementById("btnHeaderOpenStudio").addEventListener("click", () => {
    chrome.runtime.sendMessage({ type: "OPEN_TIKTOK_URL", url: TIKTOK_URLS.CONTENT });
  });

  // Nút chuyển nhanh từ trang Kênh sang Lên lịch hàng loạt 50 Video / Tạo bài lẻ / Hàng đợi
  document.getElementById("btnQuickGoBatch50").addEventListener("click", () => switchTab("tab-batch"));
  document.getElementById("btnQuickGoSingle").addEventListener("click", () => switchTab("tab-create"));
  document.getElementById("btnQuickGoQueue").addEventListener("click", () => switchTab("tab-queue"));

  // Tab Tài khoản
  document.getElementById("chkShowArchived").addEventListener("change", refreshAll);

  document.getElementById("btnShowAddAccount").addEventListener("click", () => {
    document.getElementById("accountModalTitle").textContent = "Thêm hồ sơ kênh TikTok mới";
    document.getElementById("accFormId").value = "";
    document.getElementById("accFormName").value = "";
    document.getElementById("accFormGroup").value = "Mặc định";
    document.getElementById("accFormHashtags").value = "#viral #trending #fyp";
    document.getElementById("accFormUser").value = "";
    document.getElementById("accFormPass").value = "";
    document.getElementById("accFormNotes").value = "";
    document.getElementById("accountModalCard").classList.remove("hidden");
  });

  document.getElementById("btnAccEdit").addEventListener("click", () => {
    const acc = state.accounts.find((a) => a.id === state.tableSelectedAccountId);
    if (!acc) return;
    document.getElementById("accountModalTitle").textContent = `Chỉnh sửa kênh: ${acc.name}`;
    document.getElementById("accFormId").value = String(acc.id);
    document.getElementById("accFormName").value = acc.name || "";
    document.getElementById("accFormGroup").value = acc.groupName || "Mặc định";
    document.getElementById("accFormHashtags").value = acc.defaultHashtags || "";
    document.getElementById("accFormUser").value = acc.username || "";
    document.getElementById("accFormPass").value = acc.password || "";
    document.getElementById("accFormNotes").value = acc.notes || "";
    document.getElementById("accountModalCard").classList.remove("hidden");
  });

  document.getElementById("btnCancelAccountForm").addEventListener("click", () => {
    document.getElementById("accountModalCard").classList.add("hidden");
  });

  document.getElementById("accountForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const savedId = await saveAccount({
        id: document.getElementById("accFormId").value || undefined,
        name: document.getElementById("accFormName").value,
        groupName: document.getElementById("accFormGroup").value,
        defaultHashtags: document.getElementById("accFormHashtags").value,
        username: document.getElementById("accFormUser").value,
        password: document.getElementById("accFormPass").value,
        notes: document.getElementById("accFormNotes").value
      });
      state.selectedAccountId = savedId;
      state.tableSelectedAccountId = savedId;
      document.getElementById("accountModalCard").classList.add("hidden");
      await refreshAll();
    } catch (err) {
      alert(err.message || String(err));
    }
  });

  document.getElementById("btnAccStart").addEventListener("click", async () => {
    const acc = getCurrentAccount();
    if (!acc) return;
    document.getElementById("globalLiveStatus").textContent =
      "Đang mở TikTok Studio kiểm tra phiên đăng nhập và kích hoạt lịch…";
    const res = await chrome.runtime.sendMessage({
      type: "CHECK_ACCOUNT_LOGIN",
      accountId: acc.id
    });
    if (res?.message) {
      document.getElementById("globalLiveStatus").textContent = res.message;
    }
    await refreshAll();
  });

  document.getElementById("btnAccStop").addEventListener("click", async () => {
    const acc = getCurrentAccount();
    if (!acc) return;
    await setAccountEnabled(acc.id, false);
    document.getElementById("globalLiveStatus").textContent = `Đã tạm dừng chạy lịch cho kênh "${acc.name}".`;
    await refreshAll();
  });

  document.getElementById("btnAccLogin").addEventListener("click", () => {
    chrome.runtime.sendMessage({ type: "OPEN_TIKTOK_URL", url: TIKTOK_URLS.LOGIN });
  });

  document.getElementById("btnAccArchive").addEventListener("click", async () => {
    const acc = state.accounts.find((a) => a.id === state.tableSelectedAccountId);
    if (!acc) return;
    if (acc.archived) {
      await setAccountArchived(acc.id, false);
    } else if (confirm(`Ẩn kênh "${acc.name}" và tạm dừng lịch của kênh này? Bạn có thể khôi phục lại bất cứ lúc nào.`)) {
      await setAccountArchived(acc.id, true);
    }
    await refreshAll();
  });

  // Tab Hàng đợi
  document.getElementById("queueStatusFilter").addEventListener("change", loadQueueAndLogs);

  document.getElementById("btnQueueForceRunSelected").addEventListener("click", () => {
    if (!state.selectedQueuePostId) return;
    chrome.runtime.sendMessage({
      type: "TRIGGER_DISPATCH_NOW",
      postId: state.selectedQueuePostId
    });
  });

  document.getElementById("btnQueueEditSelected").addEventListener("click", () => {
    if (state.selectedQueuePostId) openPostForEdit(state.selectedQueuePostId);
  });

  document.getElementById("btnQueueCancelSelected").addEventListener("click", async () => {
    if (!state.selectedQueuePostId) return;
    await transitionPost(state.selectedQueuePostId, "waiting", "cancelled", "Người dùng đã hủy lịch.");
    await refreshAll();
  });

  document.getElementById("btnQueueDeleteSelected").addEventListener("click", async () => {
    if (!state.selectedQueuePostId) return;
    if (confirm(`Xóa vĩnh viễn bài #${state.selectedQueuePostId} khỏi danh sách?`)) {
      await deletePost(state.selectedQueuePostId);
      await refreshAll();
    }
  });

  document.getElementById("btnQueueClearFinished").addEventListener("click", async () => {
    const acc = getCurrentAccount();
    await clearFinishedPosts(acc?.id ?? null);
    await refreshAll();
  });

  document.getElementById("btnClearLogs").addEventListener("click", async () => {
    await clearLogs();
    await loadQueueAndLogs();
  });

  // Tab Companion
  document.getElementById("btnCompanionOpenUpload").addEventListener("click", () => {
    chrome.runtime.sendMessage({ type: "OPEN_TIKTOK_URL", url: TIKTOK_URLS.UPLOAD });
  });

  // Tab Analytics
  document.getElementById("btnOpenAnalyticsPage").addEventListener("click", () => {
    chrome.runtime.sendMessage({ type: "OPEN_TIKTOK_URL", url: TIKTOK_URLS.ANALYTICS_OVERVIEW });
  });

  document.getElementById("btnScanAnalytics").addEventListener("click", async () => {
    const acc = getCurrentAccount();
    if (!acc) return;
    const btn = document.getElementById("btnScanAnalytics");
    btn.disabled = true;
    document.getElementById("anaNoteText").textContent =
      "⏳ Đang mở trang TikTok Analytics trong GPMLogin và tự động thu thập số liệu…";
    const res = await chrome.runtime.sendMessage({
      type: "SCAN_ANALYTICS",
      accountId: acc.id
    });
    btn.disabled = false;
    if (!res?.ok) {
      document.getElementById("anaNoteText").textContent = `❌ ${res?.error || "Không quét được số liệu."}`;
    }
    await refreshAll();
  });

  document.getElementById("btnExportAnalyticsCsv").addEventListener("click", exportAnalyticsCsv);

  // Tab Cài đặt
  document.getElementById("settingsForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    await saveSettings({
      cooldownSeconds: Math.max(5, Number(document.getElementById("setCooldownSeconds").value || 20)),
      minNativeLeadMinutes: Math.max(16, Number(document.getElementById("setMinLeadMinutes").value || 22)),
      showFloatingCompanion: document.getElementById("setShowFloatingCompanion").checked,
      autoRetryLogin: document.getElementById("setAutoRetryLogin").checked,
      closeUploadTabWhenIdle: document.getElementById("setCloseTabWhenIdle").checked
    });
    const notice = document.getElementById("settingsSavedNotice");
    notice.textContent = "✅ Đã lưu cài đặt thành công!";
    setTimeout(() => {
      notice.textContent = "";
    }, 3000);
  });

  // Nhận sự kiện cập nhật trực tiếp hoặc chuyển Tab từ Popup / Background Service Worker
  chrome.runtime.onMessage.addListener((msg) => {
    if (msg?.type === "NAVIGATE_DASHBOARD_TAB" && msg.tabId && TAB_TITLES[msg.tabId]) {
      switchTab(msg.tabId);
      return;
    }
    if (msg?.type === "STATE_UPDATED") {
      if (msg.liveStatus) {
        document.getElementById("globalLiveStatus").textContent = msg.liveStatus;
      }
      refreshAll();
    }
  });

  window.addEventListener("hashchange", () => {
    const hashTab = location.hash.replace(/^#/, "");
    if (hashTab && TAB_TITLES[hashTab]) {
      switchTab(hashTab);
    }
  });
}

/* ============================================================================
 * TIỆN ÍCH CHUỖI & REFRESH TỔNG HỢP
 * ========================================================================== */

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function escapeAttr(str) {
  return escapeHtml(str).replace(/'/g, "&#39;");
}

function truncate(str, maxLen = 40) {
  const s = String(str || "");
  return s.length > maxLen ? `${s.slice(0, maxLen - 1)}…` : s;
}

async function refreshAll() {
  await loadAccountsAndHeader();
  await Promise.all([
    loadQueueAndLogs(),
    loadCompanionPanel(),
    loadAnalyticsPanel()
  ]);
}

async function bootstrap() {
  await ensureDefaultAccount();
  bindGlobalEvents();
  initCreatePostControls();
  initBatchControls();
  await loadSettingsForm();
  await refreshAll();

  const initialHashTab = location.hash.replace(/^#/, "");
  if (initialHashTab && TAB_TITLES[initialHashTab]) {
    switchTab(initialHashTab);
  }

  const runtime = await chrome.runtime.sendMessage({ type: "GET_RUNTIME_STATUS" }).catch(() => null);
  if (runtime?.liveStatus) {
    document.getElementById("globalLiveStatus").textContent = runtime.liveStatus;
  }
}

bootstrap();
