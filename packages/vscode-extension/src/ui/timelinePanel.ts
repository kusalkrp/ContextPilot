import * as vscode from "vscode";

interface ContextEvent {
  id: string;
  event_type: string;
  source: string;
  filepath?: string;
  content: string;
  created_at: string;
}

interface Snapshot {
  id: string;
  name: string;
  description?: string;
  summary: string;
  event_count: number;
  key_files: string[];
  git_branch?: string;
  created_at: string;
}

export class TimelinePanel {
  private static current: TimelinePanel | undefined;
  private readonly panel: vscode.WebviewPanel;
  private readonly agentUrl: string;
  private readonly projectId: string;
  private refreshInterval: ReturnType<typeof setInterval> | null = null;

  static show(
    ctx: vscode.ExtensionContext,
    agentUrl: string,
    projectId: string
  ): void {
    if (TimelinePanel.current) {
      TimelinePanel.current.panel.reveal(vscode.ViewColumn.Beside);
      return;
    }
    const panel = vscode.window.createWebviewPanel(
      "contextpilot.timeline",
      "ContextPilot",
      vscode.ViewColumn.Beside,
      { enableScripts: true, retainContextWhenHidden: true }
    );
    TimelinePanel.current = new TimelinePanel(panel, agentUrl, projectId);
  }

  private constructor(panel: vscode.WebviewPanel, agentUrl: string, projectId: string) {
    this.panel = panel;
    this.agentUrl = agentUrl;
    this.projectId = projectId;

    this.panel.onDidDispose(() => {
      if (this.refreshInterval) clearInterval(this.refreshInterval);
      TimelinePanel.current = undefined;
    });

    this.panel.webview.onDidReceiveMessage(async (msg) => {
      if (msg.type === "refresh") await this.refresh();
      if (msg.type === "delete-snapshot") await this.deleteSnapshot(msg.id);
      if (msg.type === "create-snapshot") await this.createSnapshot();
    });

    this.refresh();
    this.refreshInterval = setInterval(() => {
      if (this.panel.visible) this.refresh();
    }, 30_000);
  }

  private async refresh(): Promise<void> {
    try {
      const [eventsRes, snapshotsRes] = await Promise.all([
        fetch(`${this.agentUrl}/session/recent/${this.projectId}?limit=30`, {
          signal: AbortSignal.timeout(5_000),
        }),
        fetch(`${this.agentUrl}/snapshot/list/${this.projectId}`, {
          signal: AbortSignal.timeout(5_000),
        }),
      ]);

      const eventsData = eventsRes.ok
        ? ((await eventsRes.json()) as { events: ContextEvent[] })
        : { events: [] };

      const snapshots = snapshotsRes.ok
        ? ((await snapshotsRes.json()) as Snapshot[])
        : [];

      this.panel.webview.html = buildHtml(eventsData.events, snapshots, this.projectId);
    } catch {
      this.panel.webview.html = buildOfflineHtml();
    }
  }

  private async deleteSnapshot(id: string): Promise<void> {
    try {
      await fetch(`${this.agentUrl}/snapshot/${id}`, {
        method: "DELETE",
        signal: AbortSignal.timeout(5_000),
      });
      await this.refresh();
    } catch {
      // ignore
    }
  }

  private async createSnapshot(): Promise<void> {
    // Delegate to VS Code command so we get the input box UX
    await vscode.commands.executeCommand("contextpilot.saveSnapshot");
    await this.refresh();
  }
}

// ── HTML ──────────────────────────────────────────────────────────────────────

function buildHtml(events: ContextEvent[], snapshots: Snapshot[], projectId: string): string {
  const lastUpdated = new Date().toLocaleTimeString();
  return `<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8"/>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    font-family: var(--vscode-font-family);
    font-size: var(--vscode-font-size);
    color: var(--vscode-foreground);
    background: var(--vscode-editor-background);
  }
  header {
    position: sticky; top: 0; z-index: 10;
    background: var(--vscode-editor-background);
    border-bottom: 1px solid var(--vscode-panel-border);
    padding: 8px 14px;
    display: flex; align-items: center; justify-content: space-between;
  }
  .tabs { display: flex; gap: 0; }
  .tab {
    padding: 6px 16px; font-size: 12px; cursor: pointer;
    border: 1px solid var(--vscode-panel-border);
    background: var(--vscode-editor-background);
    color: var(--vscode-descriptionForeground);
    margin-right: -1px;
  }
  .tab.active {
    color: var(--vscode-foreground);
    background: var(--vscode-editor-selectionBackground);
    border-bottom-color: var(--vscode-editor-selectionBackground);
  }
  .tab:first-child { border-radius: 4px 0 0 4px; }
  .tab:last-child  { border-radius: 0 4px 4px 0; }
  .actions { display: flex; gap: 6px; align-items: center; }
  button.icon-btn {
    background: var(--vscode-button-secondaryBackground);
    color: var(--vscode-button-secondaryForeground);
    border: none; border-radius: 3px;
    padding: 3px 10px; font-size: 11px; cursor: pointer;
  }
  button.icon-btn:hover { filter: brightness(1.1); }
  button.primary-btn {
    background: var(--vscode-button-background);
    color: var(--vscode-button-foreground);
    border: none; border-radius: 3px;
    padding: 3px 10px; font-size: 11px; cursor: pointer; font-weight: 600;
  }
  .meta { font-size: 10px; color: var(--vscode-descriptionForeground); }

  /* ── Timeline tab ── */
  .page { display: none; }
  .page.visible { display: block; }
  .event {
    display: flex; gap: 10px; padding: 6px 14px;
    border-bottom: 1px solid var(--vscode-panel-border);
  }
  .event:hover { background: var(--vscode-list-hoverBackground); }
  .icon { flex-shrink: 0; width: 20px; text-align: center; padding-top: 1px; }
  .body { flex: 1; min-width: 0; }
  .etype { font-size: 10px; font-weight: 600; letter-spacing: 0.05em;
    text-transform: uppercase; color: var(--vscode-descriptionForeground); }
  .econtent { font-size: 12px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; margin-top: 1px; }
  .epath { font-size: 10px; color: var(--vscode-textLink-foreground);
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .time { flex-shrink: 0; font-size: 10px; color: var(--vscode-descriptionForeground); padding-top: 2px; }

  /* ── Snapshots tab ── */
  .snapshot-list { padding: 8px 0; }
  .snapshot {
    padding: 12px 14px;
    border-bottom: 1px solid var(--vscode-panel-border);
  }
  .snapshot:hover { background: var(--vscode-list-hoverBackground); }
  .snap-header { display: flex; justify-content: space-between; align-items: flex-start; }
  .snap-name { font-weight: 600; font-size: 13px; }
  .snap-meta { font-size: 10px; color: var(--vscode-descriptionForeground); margin-top: 2px; }
  .snap-summary { font-size: 12px; color: var(--vscode-descriptionForeground);
    margin-top: 6px; line-height: 1.5; }
  .snap-files { margin-top: 6px; font-size: 11px; color: var(--vscode-textLink-foreground); }
  .delete-btn {
    background: none; border: none; cursor: pointer; font-size: 14px;
    color: var(--vscode-descriptionForeground); opacity: 0.5; padding: 0 4px;
  }
  .delete-btn:hover { opacity: 1; color: var(--vscode-errorForeground); }
  .empty { padding: 40px 14px; text-align: center;
    color: var(--vscode-descriptionForeground); font-size: 12px; }
</style>
</head>
<body>
<header>
  <div class="tabs">
    <div class="tab active" id="tab-timeline" onclick="showTab('timeline')">
      Timeline <span class="meta">(${events.length})</span>
    </div>
    <div class="tab" id="tab-snapshots" onclick="showTab('snapshots')">
      Snapshots <span class="meta">(${snapshots.length})</span>
    </div>
  </div>
  <div class="actions">
    <span class="meta" id="updated-at">${lastUpdated}</span>
    <button class="icon-btn" onclick="vscode.postMessage({type:'refresh'})">↻</button>
  </div>
</header>

<!-- Timeline tab -->
<div class="page visible" id="page-timeline">
  ${events.length === 0
    ? `<div class="empty">No events yet. Start coding and context will appear here.</div>`
    : events.map(buildEventRow).join("")}
</div>

<!-- Snapshots tab -->
<div class="page" id="page-snapshots">
  <div style="padding:10px 14px;border-bottom:1px solid var(--vscode-panel-border);display:flex;justify-content:flex-end">
    <button class="primary-btn" onclick="vscode.postMessage({type:'create-snapshot'})">+ Save Snapshot</button>
  </div>
  <div class="snapshot-list">
    ${snapshots.length === 0
      ? `<div class="empty">No snapshots yet.<br>Click "Save Snapshot" to capture the current state.</div>`
      : snapshots.map(buildSnapshotRow).join("")}
  </div>
</div>

<script>
  const vscode = acquireVsCodeApi();
  function showTab(name) {
    document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
    document.querySelectorAll('.page').forEach(p => p.classList.remove('visible'));
    document.getElementById('tab-' + name).classList.add('active');
    document.getElementById('page-' + name).classList.add('visible');
  }
  function deleteSnapshot(id) {
    if (confirm('Delete this snapshot?')) vscode.postMessage({ type: 'delete-snapshot', id });
  }
</script>
</body>
</html>`;
}

const EVENT_ICONS: Record<string, string> = {
  file_open: "📄", file_edit: "✏️", terminal_command: "⬛",
  terminal_output: "📟", git_branch: "🌿", debug_start: "🐛",
  ai_chat_open: "🤖", browser_tab: "🌐",
};

function buildEventRow(e: ContextEvent): string {
  const icon = EVENT_ICONS[e.event_type] ?? "•";
  const time = new Date(e.created_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  const filepath = e.filepath ? `<div class="epath">${escHtml(e.filepath)}</div>` : "";
  return `<div class="event">
    <div class="icon">${icon}</div>
    <div class="body">
      <div class="etype">${e.event_type.replace(/_/g, " ")}</div>
      <div class="econtent">${escHtml(e.content.slice(0, 120))}</div>
      ${filepath}
    </div>
    <div class="time">${time}</div>
  </div>`;
}

function buildSnapshotRow(s: Snapshot): string {
  const date = new Date(s.created_at).toLocaleString([], {
    month: "short", day: "numeric", hour: "2-digit", minute: "2-digit",
  });
  const branch = s.git_branch ? ` · ${escHtml(s.git_branch)}` : "";
  const files = s.key_files.slice(0, 3)
    .map((f) => f.split(/[\\/]/).pop() ?? f)
    .join(", ");
  return `<div class="snapshot">
    <div class="snap-header">
      <div>
        <div class="snap-name">${escHtml(s.name)}</div>
        <div class="snap-meta">${date}${branch} · ${s.event_count} events</div>
      </div>
      <button class="delete-btn" onclick="deleteSnapshot('${s.id}')" title="Delete snapshot">✕</button>
    </div>
    ${s.summary ? `<div class="snap-summary">${escHtml(s.summary.slice(0, 200))}</div>` : ""}
    ${files ? `<div class="snap-files">📁 ${escHtml(files)}</div>` : ""}
  </div>`;
}

function buildOfflineHtml(): string {
  return `<!DOCTYPE html><html>
<body style="font-family:var(--vscode-font-family);padding:20px;color:var(--vscode-foreground)">
  <p>ContextPilot backend is not responding.</p>
</body></html>`;
}

function escHtml(s: string): string {
  return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}
