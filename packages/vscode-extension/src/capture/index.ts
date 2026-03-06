import * as vscode from "vscode";
import { HttpQueue } from "../queue/index.js";
import { SecretScrubber } from "../scrubber/index.js";

/**
 * Registers all passive event capture hooks.
 * Each handler MUST complete synchronous work in < 2ms.
 * Heavy processing is deferred to the FastAPI worker via HTTP.
 */
export function registerCapture(
  ctx: vscode.ExtensionContext,
  queue: HttpQueue,
  scrubber: SecretScrubber
): void {
  // ── File open ──────────────────────────────────────────────────────────────
  ctx.subscriptions.push(
    vscode.workspace.onDidOpenTextDocument((doc) => {
      if (doc.uri.scheme !== "file") return;
      queue.enqueue({
        source: "vscode",
        event_type: "file_open",
        filepath: doc.uri.fsPath,
        content: `Opened: ${doc.uri.fsPath} [lang: ${doc.languageId}]`,
      });
    })
  );

  // ── File edit (debounced 5s) ───────────────────────────────────────────────
  const editTimers = new Map<string, ReturnType<typeof setTimeout>>();
  ctx.subscriptions.push(
    vscode.workspace.onDidChangeTextDocument((e) => {
      if (e.document.uri.scheme !== "file") return;
      if (e.contentChanges.length === 0) return;

      const key = e.document.uri.fsPath;
      const prev = editTimers.get(key);
      if (prev) clearTimeout(prev);

      editTimers.set(
        key,
        setTimeout(() => {
          editTimers.delete(key);
          const change = e.contentChanges[0];
          const startLine = Math.max(0, change.range.start.line - 2);
          const endLine = Math.min(
            e.document.lineCount - 1,
            change.range.end.line + 2
          );
          const snippet = e.document.getText(
            new vscode.Range(startLine, 0, endLine, 10_000)
          );
          queue.enqueue({
            source: "vscode",
            event_type: "file_edit",
            filepath: key,
            content: scrubber.scrub(snippet),
          });
        }, 5_000)
      );
    })
  );

  // ── Terminal command capture (debounced 3s for output) ────────────────────
  const termBuffers = new Map<vscode.Terminal, string>();
  const termOutputTimers = new Map<vscode.Terminal, ReturnType<typeof setTimeout>>();

  ctx.subscriptions.push(
    (vscode.window as unknown as {
      onDidWriteTerminalData: (
        handler: (e: { terminal: vscode.Terminal; data: string }) => void
      ) => vscode.Disposable;
    }).onDidWriteTerminalData((e) => {
      const term = e.terminal;
      const prev = termBuffers.get(term) ?? "";
      const combined = (prev + e.data).slice(-4096); // keep last 4KB
      termBuffers.set(term, combined);

      const prevTimer = termOutputTimers.get(term);
      if (prevTimer) clearTimeout(prevTimer);

      termOutputTimers.set(
        term,
        setTimeout(() => {
          termOutputTimers.delete(term);
          const lines = combined.split("\n").slice(-10).join("\n");
          queue.enqueue({
            source: "vscode",
            event_type: "terminal_output",
            content: scrubber.scrub(lines),
          });
          termBuffers.set(term, "");
        }, 3_000)
      );
    })
  );

  ctx.subscriptions.push(
    vscode.window.onDidCloseTerminal((term) => {
      termBuffers.delete(term);
      const t = termOutputTimers.get(term);
      if (t) clearTimeout(t);
      termOutputTimers.delete(term);
    })
  );

  // ── Git branch change ──────────────────────────────────────────────────────
  const gitExt = vscode.extensions.getExtension("vscode.git");
  if (gitExt?.isActive) {
    const git = gitExt.exports.getAPI(1);
    for (const repo of git.repositories) {
      ctx.subscriptions.push(
        repo.state.onDidChange(() => {
          const branch = repo.state.HEAD?.name;
          if (branch) {
            queue.enqueue({
              source: "vscode",
              event_type: "git_branch",
              git_branch: branch,
              content: `Branch: ${branch} | Commit: ${repo.state.HEAD?.commit ?? "unknown"}`,
            });
          }
        })
      );
    }
  }

  // ── Debug session start ────────────────────────────────────────────────────
  ctx.subscriptions.push(
    vscode.debug.onDidStartDebugSession((session) => {
      queue.enqueue({
        source: "vscode",
        event_type: "debug_start",
        content: `Debug started: ${session.name} [type: ${session.type}]`,
      });
    })
  );
}
