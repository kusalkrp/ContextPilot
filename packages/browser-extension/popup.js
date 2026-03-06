const dot = document.getElementById("statusDot");
const statusText = document.getElementById("statusText");
const toggleEnabled = document.getElementById("toggleEnabled");
const toggleHighlights = document.getElementById("toggleHighlights");
const projectIdInput = document.getElementById("projectId");
const saveProjectBtn = document.getElementById("saveProject");
const syncBtn = document.getElementById("syncProject");

// ── Load saved settings ────────────────────────────────────────────────────

chrome.storage.local.get(
  { enabled: true, captureHighlights: false, projectId: "", projectName: "" },
  (settings) => {
    toggleEnabled.checked = settings.enabled;
    toggleHighlights.checked = settings.captureHighlights;
    projectIdInput.value = settings.projectId ?? "";
    updateProjectLabel(settings.projectId, settings.projectName);
  }
);

// ── Agent health + auto-linked project ────────────────────────────────────

chrome.runtime.sendMessage({ type: "GET_STATUS" }, ({ healthy }) => {
  if (healthy) {
    dot.classList.add("online");
    statusText.textContent = "Agent connected · capturing context";
  } else {
    dot.classList.add("offline");
    statusText.textContent = "Agent offline · open VS Code with ContextPilot";
  }
});

chrome.runtime.sendMessage({ type: "GET_PROJECT" }, ({ projectId, projectName }) => {
  if (projectId) {
    projectIdInput.value = projectId;
    updateProjectLabel(projectId, projectName);
  }
});

// ── Toggle handlers ────────────────────────────────────────────────────────

toggleEnabled.addEventListener("change", () => {
  chrome.storage.local.set({ enabled: toggleEnabled.checked });
});

toggleHighlights.addEventListener("change", () => {
  chrome.storage.local.set({ captureHighlights: toggleHighlights.checked });
});

// ── Project ID ─────────────────────────────────────────────────────────────

saveProjectBtn.addEventListener("click", () => {
  const id = projectIdInput.value.trim();
  chrome.runtime.sendMessage({ type: "SET_PROJECT_ID", projectId: id });
  saveProjectBtn.textContent = "Saved!";
  setTimeout(() => (saveProjectBtn.textContent = "Save"), 1500);
});

syncBtn?.addEventListener("click", () => {
  syncBtn.textContent = "Syncing…";
  chrome.runtime.sendMessage({ type: "SYNC_PROJECT" }, () => {
    chrome.storage.local.get({ projectId: "", projectName: "" }, (s) => {
      projectIdInput.value = s.projectId ?? "";
      updateProjectLabel(s.projectId, s.projectName);
      syncBtn.textContent = "↺ Sync";
    });
  });
});

// ── Helpers ────────────────────────────────────────────────────────────────

function updateProjectLabel(projectId, projectName) {
  const label = document.getElementById("projectLabel");
  if (!label) return;
  if (projectName && projectName !== projectId) {
    label.textContent = `Auto-linked: ${projectName}`;
    label.style.color = "#a6e3a1";
  } else if (projectId) {
    label.textContent = `Project: ${projectId.slice(0, 12)}…`;
    label.style.color = "#89b4fa";
  } else {
    label.textContent = "No project linked";
    label.style.color = "#6c7086";
  }
}
