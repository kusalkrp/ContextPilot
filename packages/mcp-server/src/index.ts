#!/usr/bin/env node
/**
 * ContextPilot MCP Server (stdio transport)
 * Exposes developer context to Cursor, Claude Code, VS Code Copilot, Windsurf, etc.
 * Launched automatically by the VS Code extension via registerMcpServerDefinitionProvider.
 */

import { Server } from "@modelcontextprotocol/sdk/server/index.js";
import { StdioServerTransport } from "@modelcontextprotocol/sdk/server/stdio.js";
import {
  CallToolRequestSchema,
  ListToolsRequestSchema,
  Tool,
} from "@modelcontextprotocol/sdk/types.js";

const AGENT_URL = process.env.CONTEXTPILOT_API_URL ?? "http://127.0.0.1:7723";

// ── Tool Definitions ───────────────────────────────────────────────────────────

const tools: Tool[] = [
  {
    name: "get_active_project",
    description:
      "Returns the project the developer currently has open in VS Code. " +
      "Always call this first if you don't know the project_id — it lets you use the other tools without asking the user.",
    inputSchema: {
      type: "object" as const,
      properties: {},
      required: [],
    },
  },
  {
    name: "get_recent_context",
    description:
      "Returns the developer's recent work context for the current project. " +
      "Use this at the start of any new coding conversation to understand what the developer was doing.",
    inputSchema: {
      type: "object" as const,
      properties: {
        project_id: {
          type: "string",
          description: "The project identifier (derived from workspace root path hash)",
        },
        limit: {
          type: "number",
          description: "Number of recent events to return (default 10, max 50)",
          default: 10,
        },
      },
      required: ["project_id"],
    },
  },
  {
    name: "query_context",
    description:
      "Semantic search over the developer's entire work history. " +
      "Use when the developer references something they 'did before', 'read somewhere', or 'implemented last week'.",
    inputSchema: {
      type: "object" as const,
      properties: {
        query: {
          type: "string",
          description: "Natural language search query",
        },
        project_id: {
          type: "string",
          description: "Restrict search to a specific project (optional)",
        },
        filepath: {
          type: "string",
          description: "Boost results from this file path (optional)",
        },
        lookback_days: {
          type: "number",
          description: "Only search events within this many days (optional, default unlimited)",
        },
      },
      required: ["query"],
    },
  },
  {
    name: "get_session_summary",
    description:
      "Returns a narrative summary of the last work session, including key files and last task. " +
      "Use when the developer asks 'where was I?' or opens a project after more than 4 hours.",
    inputSchema: {
      type: "object" as const,
      properties: {
        project_id: {
          type: "string",
          description: "The project identifier",
        },
      },
      required: ["project_id"],
    },
  },
];

// ── Request Handlers ───────────────────────────────────────────────────────────

async function callBackend(path: string, body: unknown): Promise<unknown> {
  const res = await fetch(`${AGENT_URL}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal: AbortSignal.timeout(5_000),
  });
  if (!res.ok) {
    throw new Error(`Backend error ${res.status}: ${await res.text()}`);
  }
  return res.json();
}

async function getBackend(path: string): Promise<unknown> {
  const res = await fetch(`${AGENT_URL}${path}`, {
    signal: AbortSignal.timeout(5_000),
  });
  if (!res.ok) {
    throw new Error(`Backend error ${res.status}: ${await res.text()}`);
  }
  return res.json();
}

// ── Server Setup ───────────────────────────────────────────────────────────────

const server = new Server(
  { name: "contextpilot", version: "0.1.0" },
  { capabilities: { tools: {} } }
);

server.setRequestHandler(ListToolsRequestSchema, async () => ({ tools }));

server.setRequestHandler(CallToolRequestSchema, async (req) => {
  const { name, arguments: args } = req.params;

  try {
    let result: unknown;

    if (name === "get_active_project") {
      result = await getBackend("/active-project");
    } else if (name === "get_recent_context") {
      const { project_id, limit = 10 } = args as {
        project_id: string;
        limit?: number;
      };
      result = await getBackend(
        `/session/recent/${project_id}?limit=${Math.min(limit, 50)}`
      );
    } else if (name === "query_context") {
      const { query, project_id, filepath, lookback_days } = args as {
        query: string;
        project_id?: string;
        filepath?: string;
        lookback_days?: number;
      };
      result = await callBackend("/query/context", {
        query,
        project_id,
        filepath,
        lookback_days,
      });
    } else if (name === "get_session_summary") {
      const { project_id } = args as { project_id: string };
      result = await getBackend(`/session/reconstruct/${project_id}`);
    } else {
      return {
        content: [{ type: "text", text: `Unknown tool: ${name}` }],
        isError: true,
      };
    }

    return {
      content: [
        {
          type: "text",
          text: JSON.stringify(result, null, 2),
        },
      ],
    };
  } catch (err) {
    const message = err instanceof Error ? err.message : String(err);
    return {
      content: [
        {
          type: "text",
          text: `ContextPilot error: ${message}\n\nMake sure the backend is running: cd backend && uv run uvicorn src.main:app --port 7723`,
        },
      ],
      isError: true,
    };
  }
});

// ── Start ──────────────────────────────────────────────────────────────────────

const transport = new StdioServerTransport();
await server.connect(transport);
console.error("[ContextPilot MCP] Server running on stdio");
