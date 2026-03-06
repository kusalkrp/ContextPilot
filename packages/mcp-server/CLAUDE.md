# MCP Server — Claude Code Instructions

Layer 5 (Injection) of ContextPilot. Node.js ESM, stdio transport.
Auto-launched by the VS Code extension via `registerMcpServerDefinitionProvider`.

## Key Files

```
src/index.ts   — Server entry point, tool definitions, request handlers
```

## Tools Exposed

| Tool | Purpose | Calls Backend |
|------|---------|---------------|
| `get_active_project` | Discover current project_id (call this first) | GET /active-project |
| `get_recent_context` | Last N events for a project | GET /session/recent/{project_id} |
| `query_context` | Semantic search over history | POST /query/context |
| `get_session_summary` | "Where was I?" narrative | GET /session/reconstruct/{project_id} |

## Development

```bash
npm install
npm run build       # tsc
npm run watch       # tsc watch
node dist/index.js  # test manually (MCP runs via stdio)
```

## Adding New Tools

1. Add definition to the `tools` array (follow existing shape)
2. Add handler in the `CallToolRequestSchema` handler switch
3. Backend endpoint must exist first

## Error Handling

- All tool handlers catch errors and return `{ isError: true }` — never throw
- Always include a human-readable message pointing to the backend startup command
- 5-second fetch timeout on all backend calls (`AbortSignal.timeout(5_000)`)

## Environment

```
CONTEXTPILOT_API_URL=http://127.0.0.1:7723  (default)
```
