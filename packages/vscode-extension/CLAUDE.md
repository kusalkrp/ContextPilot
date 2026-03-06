# VS Code Extension — Claude Code Instructions

Layer 1 (Capture) of ContextPilot. TypeScript, strict mode.

## Hard Constraints

- **Every event handler must complete synchronous work in < 2ms**
- **Extension must idle at < 5MB RAM and < 0.5% CPU**
- **Never `await` inside a VS Code event handler** — fire-and-forget into RedisQueue only
- **Never block the UI thread** — all I/O is async and never awaited on the hot path

## Key Files

```
src/extension.ts          — activate() / deactivate() entry points
src/capture/index.ts      — all VS Code event hooks (file, terminal, git, debug)
src/scrubber/index.ts     — SecretScrubber class (synchronous regex, < 0.5ms)
src/scrubber/patterns.ts  — default redaction patterns (AWS, JWT, API keys, etc.)
src/queue/index.ts        — HttpQueue (fire-and-forget HTTP POST — no Redis needed)
src/mcp/registration.ts   — registerMcpServer() via VS Code LM API
```

## Development

```bash
npm install
npm run watch          # TypeScript watch mode
# Press F5 in VS Code to launch Extension Development Host
npm run typecheck      # tsc --noEmit
npm run lint           # eslint
```

## Adding New Event Hooks

1. Add the hook in `src/capture/index.ts` inside `registerCapture()`
2. Push disposable to `ctx.subscriptions`
3. Call `scrubber.scrub(content)` before enqueuing
4. Call `queue.enqueue({ source, event_type, content, ... })` — do not await
5. Add new `EventType` to `src/queue/index.ts` if needed

## Scrubber

- All scrubbing is synchronous regex — no network calls, no async
- To add user patterns: read `contextpilot.additionalRedactPatterns` from config
- `SecretScrubber.scrub()` resets `lastIndex` on every global regex before use

## HTTP Queue

- `HttpQueue` batches events for 500ms then POSTs to `/event/ingest` on the backend
- `enqueue()` is synchronous (< 0.1ms); the HTTP flush is async and fire-and-forget
- No Redis, no ioredis — only fetch() to localhost:7723
- Buffer capped at 500 events; oldest is dropped if cap exceeded
- `flushNow()` is called on extension deactivate to drain the buffer
