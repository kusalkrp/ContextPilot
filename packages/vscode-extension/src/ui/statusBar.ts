import * as vscode from "vscode";
import type { BackendStatus } from "../process/backendManager.js";

const STATUS_CONFIG: Record<BackendStatus, { text: string; tooltip: string; color?: string }> = {
  stopped: {
    text: "$(circle-slash) ContextPilot",
    tooltip: "ContextPilot backend stopped. Click to restart.",
  },
  starting: {
    text: "$(loading~spin) ContextPilot",
    tooltip: "ContextPilot backend starting...",
  },
  running: {
    text: "$(check) ContextPilot",
    tooltip: "ContextPilot active — capturing context.",
  },
  error: {
    text: "$(error) ContextPilot",
    tooltip: "ContextPilot backend error. Click to view logs.",
    color: new vscode.ThemeColor("statusBarItem.errorBackground") as unknown as string,
  },
};

export class StatusBarManager {
  private item: vscode.StatusBarItem;

  constructor() {
    this.item = vscode.window.createStatusBarItem(
      vscode.StatusBarAlignment.Right,
      100
    );
    this.item.command = "contextpilot.showOutput";
    this.update("starting");
    this.item.show();
  }

  update(status: BackendStatus): void {
    const cfg = STATUS_CONFIG[status];
    this.item.text = cfg.text;
    this.item.tooltip = cfg.tooltip;
    if (cfg.color) {
      this.item.backgroundColor = new vscode.ThemeColor(
        "statusBarItem.errorBackground"
      );
    } else {
      this.item.backgroundColor = undefined;
    }
  }

  dispose(): void {
    this.item.dispose();
  }
}
