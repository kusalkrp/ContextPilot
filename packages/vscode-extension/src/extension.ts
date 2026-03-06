import * as vscode from "vscode";
import * as crypto from "crypto";
import { HttpQueue } from "./queue/index.js";
import { SecretScrubber } from "./scrubber/index.js";
import { registerCapture } from "./capture/index.js";
import { registerMcpServer } from "./mcp/registration.js";
import { BackendManager } from "./process/backendManager.js";
import { StatusBarManager } from "./ui/statusBar.js";
import { TimelinePanel } from "./ui/timelinePanel.js";
import { showOnboardingIfFirstRun } from "./ui/onboarding.js";
import { CursorRulesFallback } from "./mcp/cursorRulesFallback.js";

let queue: HttpQueue | null = null;
let scrubber: SecretScrubber | null = null;
let backendManager: BackendManager | null = null;
let statusBar: StatusBarManager | null = null;
let cursorFallback: CursorRulesFallback | null = null;

export async function activate(ctx: vscode.ExtensionContext): Promise<void> {
  console.log("[ContextPilot] Activating...");

  // ── Output channel ────────────────────────────────────────────────────────
  const outputChannel = vscode.window.createOutputChannel("ContextPilot");
  ctx.subscriptions.push(outputChannel);

  // ── Status bar ────────────────────────────────────────────────────────────
  statusBar = new StatusBarManager();
  ctx.subscriptions.push({ dispose: () => statusBar?.dispose() });

  // ── Config & identity (needed early, before backend starts) ───────────────
  const config = vscode.workspace.getConfiguration("contextpilot");
  const agentUrl = config.get<string>("agentUrl", "http://127.0.0.1:7723");
  const workspaceRoot = vscode.workspace.workspaceFolders?.[0]?.uri.fsPath ?? "unknown";
  const workspaceName =
    vscode.workspace.workspaceFolders?.[0]?.name ??
    workspaceRoot.split(/[\\/]/).pop() ??
    "unknown";
  const projectId = crypto
    .createHash("sha256")
    .update(workspaceRoot)
    .digest("hex")
    .slice(0, 16);
  const sessionId = crypto.randomUUID();

  // ── Commands ──────────────────────────────────────────────────────────────
  ctx.subscriptions.push(
    vscode.commands.registerCommand("contextpilot.showOutput", () => outputChannel.show())
  );

  ctx.subscriptions.push(
    vscode.commands.registerCommand("contextpilot.restartBackend", async () => {
      if (!backendManager) return;
      statusBar?.update("starting");
      try {
        await backendManager.restart(ctx.extensionPath);
        statusBar?.update("running");
      } catch {
        statusBar?.update("error");
        outputChannel.show();
      }
    })
  );

  ctx.subscriptions.push(
    vscode.commands.registerCommand("contextpilot.showTimeline", () => {
      TimelinePanel.show(ctx, agentUrl, projectId);
    })
  );

  ctx.subscriptions.push(
    vscode.commands.registerCommand("contextpilot.whereWasI", async () => {
      const panel = vscode.window.createWebviewPanel(
        "contextpilotSummary",
        "ContextPilot — Where Was I?",
        vscode.ViewColumn.Beside,
        { enableScripts: false }
      );
      try {
        const res = await fetch(`${agentUrl}/session/reconstruct/${projectId}`);
        const data = (await res.json()) as {
          summary: string;
          key_files: string[];
          last_task: string;
        };
        panel.webview.html = buildSummaryHtml(data);
      } catch {
        panel.webview.html = buildErrorHtml();
      }
    })
  );

  ctx.subscriptions.push(
    vscode.commands.registerCommand("contextpilot.saveSnapshot", async () => {
      const name = await vscode.window.showInputBox({
        prompt: "Name this memory snapshot",
        placeHolder: 'e.g. "finished auth module", "before refactor"',
        validateInput: (v) => (v.trim().length < 2 ? "Name must be at least 2 characters" : null),
      });
      if (!name) return;
      try {
        const res = await fetch(`${agentUrl}/snapshot/create`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ project_id: projectId, name: name.trim() }),
          signal: AbortSignal.timeout(15_000),
        });
        if (!res.ok) throw new Error(await res.text());
        const snap = (await res.json()) as { name: string };
        vscode.window
          .showInformationMessage(`Snapshot saved: "${snap.name}"`, "View Timeline")
          .then((c) => { if (c === "View Timeline") vscode.commands.executeCommand("contextpilot.showTimeline"); });
      } catch (err) {
        vscode.window.showErrorMessage(
          `Failed to save snapshot: ${err instanceof Error ? err.message : String(err)}`
        );
      }
    })
  );

  // ── Backend process ───────────────────────────────────────────────────────
  backendManager = new BackendManager(outputChannel);
  backendManager.onStatusChange((s) => statusBar?.update(s));

  try {
    await backendManager.start(ctx.extensionPath);
  } catch (err) {
    const msg = err instanceof Error ? err.message : String(err);
    outputChannel.appendLine(`[ContextPilot] Failed to start backend: ${msg}`);
    vscode.window
      .showErrorMessage(`ContextPilot backend failed to start. ${msg}`, "Show Logs", "Retry")
      .then((choice) => {
        if (choice === "Show Logs") outputChannel.show();
        if (choice === "Retry") vscode.commands.executeCommand("contextpilot.restartBackend");
      });
  }

  // ── Report active project (for browser extension auto-linking) ────────────
  fetch(`${agentUrl}/active-project`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ project_id: projectId, project_name: workspaceName }),
  }).catch(() => {});

  // ── Scrubber ──────────────────────────────────────────────────────────────
  const extraPatterns = config.get<string[]>("additionalRedactPatterns", []);
  scrubber = new SecretScrubber(extraPatterns);

  // ── HTTP queue (no Redis required) ───────────────────────────────────────
  queue = new HttpQueue(agentUrl, sessionId, projectId);
  ctx.subscriptions.push({ dispose: () => queue?.flushNow() });

  // ── Capture hooks ─────────────────────────────────────────────────────────
  registerCapture(ctx, queue, scrubber);

  // ── MCP server + .cursor/rules fallback ──────────────────────────────────
  const mcpRegistered = registerMcpServer(ctx);
  cursorFallback = new CursorRulesFallback(agentUrl, projectId, outputChannel);
  ctx.subscriptions.push({ dispose: () => cursorFallback?.stop() });

  if (mcpRegistered) {
    setTimeout(() => cursorFallback?.disable(), 10_000);
  } else {
    outputChannel.appendLine("[ContextPilot] MCP unavailable — starting .cursor/rules fallback");
    cursorFallback.start();
  }

  // ── Config change listener ────────────────────────────────────────────────
  ctx.subscriptions.push(
    vscode.workspace.onDidChangeConfiguration((e) => {
      if (e.affectsConfiguration("contextpilot.additionalRedactPatterns")) {
        const updated = vscode.workspace
          .getConfiguration("contextpilot")
          .get<string[]>("additionalRedactPatterns", []);
        scrubber?.updateExtraPatterns(updated);
      }
    })
  );

  // ── First-run onboarding ──────────────────────────────────────────────────
  await showOnboardingIfFirstRun(ctx, agentUrl, projectId);

  outputChannel.appendLine(`[ContextPilot] Active. project=${projectId} session=${sessionId}`);
}

export async function deactivate(): Promise<void> {
  await queue?.disconnect();
  // Clear active project so browser extension knows VS Code is closed
  const agentUrl =
    vscode.workspace.getConfiguration("contextpilot").get<string>("agentUrl", "http://127.0.0.1:7723");
  fetch(`${agentUrl}/active-project`, { method: "DELETE" }).catch(() => {});
  await backendManager?.stop();
}

// ── HTML helpers ─────────────────────────────────────────────────────────────

function buildSummaryHtml(data: { summary: string; key_files: string[]; last_task: string }): string {
  const files = data.key_files.map((f) => `<li>${escHtml(f)}</li>`).join("");
  return `<!DOCTYPE html>
<html>
<head><style>
  body { font-family: var(--vscode-font-family); padding: 1rem; color: var(--vscode-foreground); }
  h2 { color: var(--vscode-textLink-foreground); }
  ul { padding-left: 1.5rem; }
  .task { background: var(--vscode-editor-infoBackground); padding: .5rem 1rem; border-radius: 4px; }
</style></head>
<body>
  <h2>Where Were You?</h2>
  <div class="task"><strong>Last task:</strong> ${escHtml(data.last_task)}</div>
  <h3>Summary</h3><p>${escHtml(data.summary)}</p>
  <h3>Key Files</h3><ul>${files}</ul>
</body></html>`;
}

function buildErrorHtml(): string {
  return `<!DOCTYPE html><html>
<body style="font-family:monospace;padding:1rem;color:var(--vscode-foreground)">
  <p>ContextPilot backend is not responding.</p>
  <p>Click <strong>⊘ ContextPilot</strong> in the status bar to view logs.</p>
</body></html>`;
}

function escHtml(s: string): string {
  return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}
