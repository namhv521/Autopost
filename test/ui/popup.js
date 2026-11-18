import { TIKTOK_URLS } from "../shared/constants.js";
import { listAccounts, listPosts, setAccountEnabled } from "../shared/db.js";

const elAccountName = document.getElementById("activeAccountName");
const elPill = document.getElementById("accountStatePill");
const elWaiting = document.getElementById("kpiWaiting");
const elDone = document.getElementById("kpiDone");
const elIssues = document.getElementById("kpiIssues");
const elStatus = document.getElementById("liveStatusText");

let currentAccount = null;

async function refreshPopup() {
  const accounts = await listAccounts();
  currentAccount = accounts[0] || null;
  const posts = await listPosts(
    currentAccount ? { accountId: currentAccount.id } : {}
  );

  if (currentAccount) {
    elAccountName.textContent = `Kênh: ${currentAccount.name}`;
    if (currentAccount.enabled) {
      elPill.textContent = "Đang bật";
      elPill.classList.remove("paused");
    } else {
      elPill.textContent = "Đã dừng";
      elPill.classList.add("paused");
    }
  }

  elWaiting.textContent = String(posts.filter((p) => p.status === "waiting" || p.status === "running").length);
  elDone.textContent = String(posts.filter((p) => p.status === "scheduled_native" || p.status === "posted").length);
  elIssues.textContent = String(posts.filter((p) => p.status === "failed" || p.status === "unknown").length);

  const runtime = await chrome.runtime.sendMessage({ type: "GET_RUNTIME_STATUS" }).catch(() => null);
  if (runtime?.liveStatus) {
    elStatus.textContent = runtime.liveStatus;
  }
}

document.getElementById("btnStartQueue").addEventListener("click", async () => {
  if (!currentAccount) return;
  elStatus.textContent = "Đang kiểm tra phiên TikTok và khởi chạy hàng đợi…";
  await setAccountEnabled(currentAccount.id, true);
  await chrome.runtime.sendMessage({ type: "TRIGGER_DISPATCH_NOW" });
  await refreshPopup();
});

document.getElementById("btnStopQueue").addEventListener("click", async () => {
  if (!currentAccount) return;
  await setAccountEnabled(currentAccount.id, false);
  elStatus.textContent = "Đã tạm dừng lịch tự động của kênh.";
  await refreshPopup();
});

document.getElementById("btnOpenBatch50").addEventListener("click", () => {
  chrome.runtime.sendMessage({ type: "OPEN_DASHBOARD", targetTab: "tab-batch" });
  window.close();
});

document.getElementById("btnOpenSingleCreate").addEventListener("click", () => {
  chrome.runtime.sendMessage({ type: "OPEN_DASHBOARD", targetTab: "tab-create" });
  window.close();
});

document.getElementById("btnOpenDashboard").addEventListener("click", () => {
  chrome.runtime.sendMessage({ type: "OPEN_DASHBOARD", targetTab: "tab-accounts" });
  window.close();
});

document.getElementById("btnOpenUpload").addEventListener("click", () => {
  chrome.runtime.sendMessage({ type: "OPEN_TIKTOK_URL", url: TIKTOK_URLS.UPLOAD });
  window.close();
});

document.getElementById("btnOpenAnalytics").addEventListener("click", () => {
  chrome.runtime.sendMessage({ type: "OPEN_TIKTOK_URL", url: TIKTOK_URLS.ANALYTICS_OVERVIEW });
  window.close();
});

chrome.runtime.onMessage.addListener((msg) => {
  if (msg?.type === "STATE_UPDATED") {
    refreshPopup();
  }
});

refreshPopup();
