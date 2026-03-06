# Browser Extension — Claude Code Instructions

Layer 1 (Capture) of ContextPilot for the browser. Manifest V3, Chrome + Firefox compatible.

## Key Files

```
manifest.json        — Extension manifest (MV3)
src/background.js    — Service worker: tab focus capture, context menu handler
src/content.js       — Content script (minimal, no DOM reading)
popup.html           — Extension popup UI
popup.js             — Popup logic (settings, status check)
```

## Privacy Rules (Non-Negotiable)

- NEVER read page content, DOM, or form inputs from content.js
- NEVER capture tabs on chrome://, moz-extension://, about:, edge:// URLs
- Only capture URL + title + dwell time (not page text)
- Highlighted text is captured ONLY via explicit user action (right-click context menu)
- All data goes to http://127.0.0.1:7723 only — no external network requests

## Data Captured

| Data | Trigger | Default |
|------|---------|---------|
| Tab URL + title + dwell time | Tab focus change (after 30s dwell) | ON |
| Highlighted text | Right-click → "Save to ContextPilot" | OFF (user must enable) |
| Page content | Never | NEVER |

## Development (Chrome)

1. Open `chrome://extensions`
2. Enable "Developer mode"
3. Click "Load unpacked" → select this directory (`packages/browser-extension/`)
4. Make sure the ContextPilot backend is running (VS Code extension handles this)

## Development (Firefox)

1. Open `about:debugging#/runtime/this-firefox`
2. Click "Load Temporary Add-on" → select `manifest.json`

## Adding New Capture Events

1. Add handler in `src/background.js`
2. Call `sendEvent({ source: "browser", event_type: "browser_tab", content, session_id, project_id })`
3. `sendEvent` is fire-and-forget — never throws, silently drops if agent is down
4. Keep event handlers fast — service workers have strict CPU budgets

## Project ID Linking

The browser extension needs to send events to the correct project. Options:
1. User pastes their project_id into the popup (from VS Code extension output)
2. Auto-detection: VS Code extension writes project_id to `~/.contextpilot/active_project`
   and browser extension reads it via a local HTTP endpoint (Week 5 improvement)
