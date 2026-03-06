import * as vscode from "vscode";
import * as path from "path";

/**
 * Registers the ContextPilot MCP server with the VS Code Language Model API.
 * Once registered, Cursor, Claude Code, and Copilot Chat auto-discover the tools.
 */
/** Returns true if MCP was successfully registered, false if the API is unavailable. */
export function registerMcpServer(ctx: vscode.ExtensionContext): boolean {
  const mcpServerPath = ctx.asAbsolutePath(
    path.join("..", "mcp-server", "dist", "index.js")
  );

  // VS Code LM API MCP registration (available from VS Code 1.85+)
  const lm = (vscode as unknown as {
    lm?: {
      registerMcpServerDefinitionProvider: (
        id: string,
        provider: {
          provideMcpServerDefinitions: () => Array<{
            label: string;
            command: { command: string; args: string[] };
          }>;
        }
      ) => vscode.Disposable;
    };
  }).lm;

  if (!lm?.registerMcpServerDefinitionProvider) {
    console.warn("[ContextPilot] VS Code LM API not available — MCP auto-registration skipped");
    return false;
  }

  ctx.subscriptions.push(
    lm.registerMcpServerDefinitionProvider("contextpilot", {
      provideMcpServerDefinitions: () => [
        {
          label: "ContextPilot",
          command: {
            command: "node",
            args: [mcpServerPath, "--mcp"],
          },
        },
      ],
    })
  );

  console.log("[ContextPilot] MCP server registered at:", mcpServerPath);
  return true;
}
