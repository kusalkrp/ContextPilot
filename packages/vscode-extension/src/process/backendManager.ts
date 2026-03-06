import * as vscode from "vscode";
import * as cp from "child_process";
import * as path from "path";
import * as fs from "fs";

const PORT = 7723;
const HEALTH_URL = `http://127.0.0.1:${PORT}/health`;
const HEALTH_POLL_INTERVAL_MS = 500;
const STARTUP_TIMEOUT_MS = 30_000;

export type BackendStatus = "stopped" | "starting" | "running" | "error";

export class BackendManager {
  private proc: cp.ChildProcess | null = null;
  private outputChannel: vscode.OutputChannel;
  private _status: BackendStatus = "stopped";
  private statusListeners: Array<(s: BackendStatus) => void> = [];

  constructor(outputChannel: vscode.OutputChannel) {
    this.outputChannel = outputChannel;
  }

  get status(): BackendStatus {
    return this._status;
  }

  onStatusChange(listener: (s: BackendStatus) => void): void {
    this.statusListeners.push(listener);
  }

  private setStatus(s: BackendStatus): void {
    this._status = s;
    for (const l of this.statusListeners) l(s);
  }

  /**
   * Start the backend. If it's already listening on port 7723, skip spawning.
   * Returns once the /health endpoint responds (or throws on timeout).
   */
  async start(extensionPath: string): Promise<void> {
    // Check if something is already listening (user started it manually)
    if (await this.isHealthy()) {
      this.outputChannel.appendLine("[ContextPilot] Backend already running — skipping launch.");
      this.setStatus("running");
      return;
    }

    const backendDir = this.resolveBackendDir(extensionPath);
    if (!backendDir) {
      this.setStatus("error");
      throw new Error(
        "ContextPilot backend directory not found. " +
        "Expected at: " + path.join(extensionPath, "..", "..", "backend")
      );
    }

    const uvPath = await this.findUv();
    if (!uvPath) {
      this.setStatus("error");
      const msg =
        "ContextPilot requires 'uv' to run its backend.\n" +
        "Install it with: curl -LsSf https://astral.sh/uv/install.sh | sh\n" +
        "Then reload VS Code.";
      vscode.window.showErrorMessage(msg, "Install uv").then((choice) => {
        if (choice === "Install uv") {
          vscode.env.openExternal(vscode.Uri.parse("https://docs.astral.sh/uv/getting-started/installation/"));
        }
      });
      throw new Error(msg);
    }

    this.setStatus("starting");
    this.outputChannel.appendLine(`[ContextPilot] Starting backend from: ${backendDir}`);
    this.outputChannel.appendLine(`[ContextPilot] Using uv: ${uvPath}`);

    this.proc = cp.spawn(
      uvPath,
      ["run", "uvicorn", "src.main:app", "--host", "127.0.0.1", "--port", String(PORT), "--log-level", "warning"],
      {
        cwd: backendDir,
        env: { ...process.env },
        // Detach false — we own this process and kill it on deactivate
        stdio: ["ignore", "pipe", "pipe"],
      }
    );

    this.proc.stdout?.on("data", (d: Buffer) => {
      this.outputChannel.append(d.toString());
    });
    this.proc.stderr?.on("data", (d: Buffer) => {
      this.outputChannel.append(d.toString());
    });

    this.proc.on("exit", (code, signal) => {
      if (this._status !== "stopped") {
        this.outputChannel.appendLine(
          `[ContextPilot] Backend exited (code=${code}, signal=${signal})`
        );
        this.setStatus("error");
      }
    });

    this.proc.on("error", (err) => {
      this.outputChannel.appendLine(`[ContextPilot] Backend process error: ${err.message}`);
      this.setStatus("error");
    });

    // Poll /health until the server is up or we time out
    await this.waitForHealth();
    this.setStatus("running");
    this.outputChannel.appendLine(`[ContextPilot] Backend ready at http://127.0.0.1:${PORT}`);
  }

  async stop(): Promise<void> {
    if (!this.proc) return;
    this.setStatus("stopped");
    this.outputChannel.appendLine("[ContextPilot] Stopping backend...");

    await new Promise<void>((resolve) => {
      if (!this.proc) { resolve(); return; }
      this.proc.once("exit", () => resolve());
      this.proc.kill("SIGTERM");
      // Force-kill after 3s if it hasn't exited
      setTimeout(() => { this.proc?.kill("SIGKILL"); resolve(); }, 3_000);
    });

    this.proc = null;
  }

  async restart(extensionPath: string): Promise<void> {
    await this.stop();
    await this.start(extensionPath);
  }

  private async waitForHealth(): Promise<void> {
    const deadline = Date.now() + STARTUP_TIMEOUT_MS;
    while (Date.now() < deadline) {
      if (await this.isHealthy()) return;
      await sleep(HEALTH_POLL_INTERVAL_MS);
    }
    throw new Error(
      `ContextPilot backend did not start within ${STARTUP_TIMEOUT_MS / 1000}s. ` +
      "Check the ContextPilot output channel for errors."
    );
  }

  private async isHealthy(): Promise<boolean> {
    try {
      const res = await fetch(HEALTH_URL, { signal: AbortSignal.timeout(1_000) });
      return res.ok;
    } catch {
      return false;
    }
  }

  private resolveBackendDir(extensionPath: string): string | null {
    // In dev: packages/vscode-extension → ../../backend
    const candidates = [
      path.join(extensionPath, "..", "..", "backend"),       // monorepo dev layout
      path.join(extensionPath, "backend"),                   // bundled VSIX layout
    ];
    for (const p of candidates) {
      if (fs.existsSync(path.join(p, "pyproject.toml"))) return p;
    }
    return null;
  }

  private async findUv(): Promise<string | null> {
    // Common install locations for uv
    const candidates = [
      "uv",                                          // on PATH
      path.join(process.env.HOME ?? "~", ".cargo", "bin", "uv"),
      path.join(process.env.USERPROFILE ?? "", ".cargo", "bin", "uv.exe"),
      path.join(process.env.HOME ?? "~", ".local", "bin", "uv"),
    ];

    for (const candidate of candidates) {
      try {
        const result = cp.spawnSync(candidate, ["--version"], { timeout: 2_000 });
        if (result.status === 0) return candidate;
      } catch {
        // not found at this location, try next
      }
    }
    return null;
  }
}

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}
