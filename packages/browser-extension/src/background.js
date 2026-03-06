/**
 * ContextPilot Browser Extension — Background Service Worker
 * Manifest V3. Captures tab focus events and routes them to the local agent.
 *
 * Data captured (defaults):
 *   - Active tab URL + title (on tab focus, if tab is active > 30s)
 *   - User-highlighted text via context menu (OFF by default, user must enable)
 *
 * Data NEVER captured:
 *   - Full page content
 *   - Form inputs, passwords, or any typed text
 *   - Tabs on chrome:// or extension:// pages
 */

const AGENT_URL = "http://127.0.0.1:7723";
const MIN_FOCUS_MS = 30_000;
const ACTIVE_PROJECT_POLL_MS = 30_000; // poll VS Code for active project every 30s

// ── State ─────────────────────────────────────────────────────────────────────

const tabFocusTimes = new Map();

// ── Settings ──────────────────────────────────────────────────────────────────

async function getSettings() {
  return chrome.storage.local.get({
    enabled: true,
    captureHighlights: false,
    projectId: null,
    projectName: null,
    sessionId: crypto.randomUUID(),
  });
}

// ── Active project auto-linking ───────────────────────────────────────────────

async function syncActiveProject() {
  try {
    const res = await fetch(`${AGENT_URL}/active-project`, {
      signal: AbortSignal.timeout(2_000),
    });
    if (!res.ok) return;
    const data = await res.json();
    if (data.project_id) {
      await chrome.storage.local.set({
        projectId: data.project_id,
        projectName: data.project_name ?? data.project_id,
      });
    }
  } catch {
    // VS Code not running — keep last known project_id
  }
}

// Poll on startup and every 30s
syncActiveProject();
setInterval(syncActiveProject, ACTIVE_PROJECT_POLL_MS);

// ── Tab capture ───────────────────────────────────────────────────────────────

chrome.tabs.onActivated.addListener(async ({ tabId }) => {
  tabFocusTimes.set(tabId, Date.now());
});

chrome.tabs.onUpdated.addListener(async (tabId, changeInfo, tab) => {
  if (changeInfo.status !== "complete") return;
  if (!tab.active) return;
  tabFocusTimes.set(tabId, Date.now());
});

chrome.tabs.onRemoved.addListener((tabId) => {
  tabFocusTimes.delete(tabId);
});

chrome.tabs.onActivated.addListener(async ({ tabId: newTabId }) => {
  const settings = await getSettings();
  if (!settings.enabled) return;

  const prevEntry = [...tabFocusTimes.entries()].find(([id]) => id !== newTabId);
  if (!prevEntry) return;

  const [prevTabId, focusTime] = prevEntry;
  const dwellMs = Date.now() - focusTime;
  if (dwellMs < MIN_FOCUS_MS) return;

  try {
    const tab = await chrome.tabs.get(prevTabId);
    if (!tab.url || !tab.title) return;
    if (isInternalUrl(tab.url)) return;

    await sendEvent(settings, {
      source: "browser",
      event_type: "browser_tab",
      content: `Tab: ${tab.title} | URL: ${tab.url} | Dwell: ${Math.round(dwellMs / 1000)}s`,
    });
  } catch {
    // Tab closed before we could read it
  }
});

// ── Context menu ──────────────────────────────────────────────────────────────

chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.create({
    id: "contextpilot-save",
    title: "Save to ContextPilot",
    contexts: ["selection"],
  });
});

chrome.contextMenus.onClicked.addListener(async (info, tab) => {
  if (info.menuItemId !== "contextpilot-save") return;
  const settings = await getSettings();
  if (!settings.enabled) return;

  const text = info.selectionText?.trim();
  if (!text || text.length < 10) return;

  await sendEvent(settings, {
    source: "browser",
    event_type: "browser_tab",
    content: `Highlighted: "${text}" | From: ${tab?.title ?? "unknown"} | URL: ${info.pageUrl}`,
  });

  chrome.action.setBadgeText({ text: "✓" });
  setTimeout(() => chrome.action.setBadgeText({ text: "" }), 1500);
});

// ── Message handler ───────────────────────────────────────────────────────────

chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  if (msg.type === "GET_STATUS") {
    checkAgentHealth().then((healthy) => sendResponse({ healthy }));
    return true;
  }
  if (msg.type === "GET_PROJECT") {
    getSettings().then((s) => sendResponse({ projectId: s.projectId, projectName: s.projectName }));
    return true;
  }
  if (msg.type === "SET_PROJECT_ID") {
    chrome.storage.local.set({ projectId: msg.projectId, projectName: msg.projectId });
    sendResponse({ ok: true });
  }
  if (msg.type === "SYNC_PROJECT") {
    syncActiveProject().then(() => sendResponse({ ok: true }));
    return true;
  }
});

// ── Helpers ───────────────────────────────────────────────────────────────────

async function sendEvent(settings, partial) {
  const projectId = settings.projectId ?? "browser-global";
  try {
    await fetch(`${AGENT_URL}/event/ingest`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        events: [{
          ...partial,
          id: crypto.randomUUID(),
          timestamp: Date.now(),
          session_id: settings.sessionId,
          project_id: projectId,
        }],
      }),
    });
  } catch {
    // Agent down — drop silently
  }
}

async function checkAgentHealth() {
  try {
    const res = await fetch(`${AGENT_URL}/health`, { signal: AbortSignal.timeout(2000) });
    return res.ok;
  } catch {
    return false;
  }
}

function isInternalUrl(url) {
  return (
    url.startsWith("chrome://") ||
    url.startsWith("chrome-extension://") ||
    url.startsWith("moz-extension://") ||
    url.startsWith("about:") ||
    url.startsWith("edge://")
  );
}
