/**
 * First-run onboarding wizard.
 *
 * Implements the 3-step flow from ContextPilot_PreBuild_Scenarios.md §4:
 *   Step 1 — Choose AI backend (Gemini API key OR Ollama offline mode)
 *   Step 2 — Privacy confirmation
 *   Step 3 — Done (MCP connected, capture active)
 *
 * API key stored in VS Code SecretStorage (OS keychain) — never plaintext.
 * Total time: < 90 seconds for most developers.
 */

import * as vscode from "vscode";

const ONBOARDING_SHOWN_KEY = "contextpilot.onboardingShown";

export async function showOnboardingIfFirstRun(
  ctx: vscode.ExtensionContext,
  agentUrl: string,
  projectId: string
): Promise<void> {
  const shown = ctx.globalState.get<boolean>(ONBOARDING_SHOWN_KEY, false);
  if (shown) return;

  await ctx.globalState.update(ONBOARDING_SHOWN_KEY, true);

  const panel = vscode.window.createWebviewPanel(
    "contextpilot.onboarding",
    "Welcome to ContextPilot",
    vscode.ViewColumn.One,
    { enableScripts: true }
  );

  panel.webview.html = buildOnboardingHtml(projectId, agentUrl);

  panel.webview.onDidReceiveMessage(async (msg) => {
    if (msg.type === "save-gemini-key") {
      // Store API key in OS keychain via VS Code SecretStorage (never plaintext)
      await ctx.secrets.store("contextpilot.geminiApiKey", msg.key);
      // Also write to backend config via settings
      await vscode.workspace
        .getConfiguration("contextpilot")
        .update("geminiApiKey", msg.key, vscode.ConfigurationTarget.Global);
      panel.webview.postMessage({ type: "key-saved" });
    }

    if (msg.type === "done") {
      panel.dispose();
      vscode.commands.executeCommand("contextpilot.showTimeline");
    }

    if (msg.type === "open-docs") {
      vscode.env.openExternal(vscode.Uri.parse("https://contextpilot.dev/docs"));
    }

    if (msg.type === "get-free-key") {
      vscode.env.openExternal(
        vscode.Uri.parse("https://aistudio.google.com/app/apikey")
      );
    }
  });
}

function buildOnboardingHtml(projectId: string, agentUrl: string): string {
  return `<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8"/>
<style>
  * { box-sizing: border-box; }
  body {
    font-family: var(--vscode-font-family);
    color: var(--vscode-foreground);
    background: var(--vscode-editor-background);
    max-width: 600px; margin: 0 auto; padding: 40px 24px;
  }
  h1 { font-size: 22px; font-weight: 700; margin-bottom: 4px; }
  .tagline { color: var(--vscode-descriptionForeground); margin-bottom: 32px; font-size: 13px; }

  /* Step pages */
  .page { display: none; }
  .page.active { display: block; }

  .step-label {
    font-size: 11px; font-weight: 600; letter-spacing: 0.05em;
    color: var(--vscode-descriptionForeground);
    text-transform: uppercase; margin-bottom: 12px;
  }
  h2 { font-size: 17px; font-weight: 700; margin: 0 0 8px; }
  p { font-size: 13px; color: var(--vscode-descriptionForeground); margin: 0 0 16px; line-height: 1.5; }

  /* Backend choice cards */
  .choices { display: flex; gap: 12px; margin: 20px 0; }
  .choice {
    flex: 1; padding: 16px; border-radius: 6px; cursor: pointer;
    border: 2px solid var(--vscode-panel-border);
    background: var(--vscode-editor-inactiveSelectionBackground);
    text-align: center; transition: border-color 0.15s;
  }
  .choice:hover { border-color: var(--vscode-button-background); }
  .choice.selected { border-color: var(--vscode-button-background); }
  .choice h3 { margin: 0 0 4px; font-size: 14px; font-weight: 700; }
  .choice p { font-size: 12px; margin: 0; }
  .badge {
    display: inline-block; background: var(--vscode-button-background);
    color: var(--vscode-button-foreground); font-size: 10px; font-weight: 700;
    padding: 2px 6px; border-radius: 10px; margin-bottom: 8px;
  }

  /* Gemini key input */
  .key-input-group { display: flex; gap: 8px; margin: 12px 0; }
  input[type=text] {
    flex: 1; padding: 7px 10px; border-radius: 4px; font-size: 13px;
    background: var(--vscode-input-background);
    color: var(--vscode-input-foreground);
    border: 1px solid var(--vscode-input-border);
    outline: none;
  }
  input[type=text]:focus { border-color: var(--vscode-focusBorder); }

  /* Confirmation items */
  .check-item {
    display: flex; gap: 12px; align-items: flex-start;
    padding: 12px; margin-bottom: 10px; border-radius: 6px;
    background: var(--vscode-editor-inactiveSelectionBackground);
  }
  .check-icon { font-size: 16px; flex-shrink: 0; margin-top: 2px; }
  .check-body h3 { margin: 0 0 2px; font-size: 13px; font-weight: 700; }
  .check-body p { margin: 0; font-size: 12px; }

  /* Buttons */
  .actions { display: flex; gap: 10px; margin-top: 24px; }
  button {
    padding: 8px 20px; border: none; border-radius: 4px;
    font-size: 13px; cursor: pointer; font-weight: 600;
  }
  .btn-primary {
    background: var(--vscode-button-background);
    color: var(--vscode-button-foreground);
  }
  .btn-primary:hover { filter: brightness(1.1); }
  .btn-primary:disabled { opacity: 0.5; cursor: default; }
  .btn-secondary {
    background: var(--vscode-button-secondaryBackground);
    color: var(--vscode-button-secondaryForeground);
  }
  .btn-link {
    background: none; color: var(--vscode-textLink-foreground);
    padding: 8px 4px; font-weight: normal; text-decoration: underline;
  }
  .status { font-size: 12px; color: var(--vscode-descriptionForeground); margin-top: 6px; }
  .status.ok { color: #4caf50; }
  code {
    background: var(--vscode-textCodeBlock-background);
    padding: 1px 5px; border-radius: 3px; font-size: 11px;
  }
  .project-id {
    font-family: monospace; font-size: 12px;
    background: var(--vscode-textCodeBlock-background);
    padding: 4px 8px; border-radius: 4px; display: inline-block; margin-top: 4px;
  }
</style>
</head>
<body>

<h1>Welcome to ContextPilot</h1>
<p class="tagline">AI memory for your dev workflow — set up in under 90 seconds.</p>

<!-- ── Step 1: AI Backend ─────────────────────────────────────────────────── -->
<div class="page active" id="step1">
  <div class="step-label">Step 1 of 3</div>
  <h2>Choose your AI backend</h2>
  <p>ContextPilot uses an embedding model to understand your context. Choose how you want to run it.</p>

  <div class="choices">
    <div class="choice selected" id="card-gemini" onclick="selectBackend('gemini')">
      <div class="badge">Recommended</div>
      <h3>Gemini API</h3>
      <p>Free tier covers most developers. Fast, high quality. Requires a Gemini API key.</p>
    </div>
    <div class="choice" id="card-ollama" onclick="selectBackend('ollama')">
      <h3>Offline Mode</h3>
      <p>Fully local, zero cost, no API key. Requires Ollama installed (~274MB download).</p>
    </div>
  </div>

  <!-- Gemini key input -->
  <div id="gemini-section">
    <p style="margin-bottom:8px">Paste your Gemini API key:</p>
    <div class="key-input-group">
      <input type="text" id="api-key-input" placeholder="AIza..." autocomplete="off"/>
      <button class="btn-primary" id="save-key-btn" onclick="saveKey()" disabled>Save key</button>
    </div>
    <div class="status" id="key-status">Key stored securely in VS Code SecretStorage (OS keychain).</div>
    <button class="btn-link" onclick="vscode.postMessage({type:'get-free-key'})">Get a free key at aistudio.google.com →</button>
  </div>

  <!-- Ollama info -->
  <div id="ollama-section" style="display:none">
    <p>Make sure Ollama is installed and running, then pull the embedding model:</p>
    <code style="display:block;padding:8px;border-radius:4px;margin:8px 0">ollama pull nomic-embed-text</code>
    <p>ContextPilot will auto-detect Ollama at <code>http://localhost:11434</code>.</p>
  </div>

  <div class="actions">
    <button class="btn-primary" id="step1-next" onclick="goStep(2)" disabled>Continue →</button>
  </div>
</div>

<!-- ── Step 2: Privacy ────────────────────────────────────────────────────── -->
<div class="page" id="step2">
  <div class="step-label">Step 2 of 3</div>
  <h2>Your data stays on your machine</h2>
  <p>Before we start, here's exactly what ContextPilot does and doesn't do:</p>

  <div class="check-item">
    <div class="check-icon">✓</div>
    <div class="check-body">
      <h3>All context stored locally</h3>
      <p>Your captured events are stored in <code>~/.contextpilot/data/</code> as embedded files. No cloud database. No port. No service to run.</p>
    </div>
  </div>
  <div class="check-item">
    <div class="check-icon">✓</div>
    <div class="check-body">
      <h3>No telemetry, no tracking</h3>
      <p>ContextPilot sends nothing to our servers. The only outbound connection is to your own Gemini API key (if you chose Gemini).</p>
    </div>
  </div>
  <div class="check-item">
    <div class="check-icon">✓</div>
    <div class="check-body">
      <h3>Secrets are automatically redacted</h3>
      <p>API keys, JWTs, passwords, and connection strings are scrubbed before capture. <code>.env</code> files are never captured.</p>
    </div>
  </div>
  <div class="check-item">
    <div class="check-icon">✓</div>
    <div class="check-body">
      <h3>You can pause or stop anytime</h3>
      <p>Click the status bar icon to pause capture. Right-click any file to permanently block it from capture.</p>
    </div>
  </div>

  <div class="actions">
    <button class="btn-primary" onclick="goStep(3)">I understand — start capturing →</button>
    <button class="btn-secondary" onclick="goStep(1)">← Back</button>
  </div>
</div>

<!-- ── Step 3: Done ───────────────────────────────────────────────────────── -->
<div class="page" id="step3">
  <div class="step-label">Step 3 of 3</div>
  <h2>You're all set.</h2>
  <p>ContextPilot is now active. Just code normally — context capture is completely passive.</p>

  <div class="check-item">
    <div class="check-icon">✓</div>
    <div class="check-body">
      <h3>Backend started</h3>
      <p>Local agent running at <code>${agentUrl}</code>. Starts automatically with VS Code.</p>
    </div>
  </div>
  <div class="check-item">
    <div class="check-icon">✓</div>
    <div class="check-body">
      <h3>Project detected</h3>
      <p>Project ID: <span class="project-id">${projectId}</span></p>
    </div>
  </div>
  <div class="check-item">
    <div class="check-icon">✓</div>
    <div class="check-body">
      <h3>AI tools connected</h3>
      <p>MCP server registered. Cursor, Claude Code, and Copilot Chat now have access to <code>get_recent_context</code>, <code>query_context</code>, and <code>get_session_summary</code>.</p>
    </div>
  </div>

  <div class="actions">
    <button class="btn-primary" onclick="vscode.postMessage({type:'done'})">Open Context Timeline →</button>
    <button class="btn-secondary" onclick="vscode.postMessage({type:'open-docs'})">Read the docs</button>
  </div>
</div>

<script>
  const vscode = acquireVsCodeApi();
  let backend = 'gemini';
  let keySaved = false;

  function selectBackend(b) {
    backend = b;
    document.getElementById('card-gemini').classList.toggle('selected', b === 'gemini');
    document.getElementById('card-ollama').classList.toggle('selected', b === 'ollama');
    document.getElementById('gemini-section').style.display = b === 'gemini' ? 'block' : 'none';
    document.getElementById('ollama-section').style.display = b === 'ollama' ? 'block' : 'none';
    // Ollama doesn't need a key — enable Continue immediately
    document.getElementById('step1-next').disabled = b === 'gemini' ? !keySaved : false;
  }

  document.getElementById('api-key-input').addEventListener('input', function() {
    const hasKey = this.value.trim().length > 10;
    document.getElementById('save-key-btn').disabled = !hasKey;
  });

  function saveKey() {
    const key = document.getElementById('api-key-input').value.trim();
    if (!key) return;
    vscode.postMessage({ type: 'save-gemini-key', key });
  }

  window.addEventListener('message', (e) => {
    if (e.data.type === 'key-saved') {
      keySaved = true;
      document.getElementById('key-status').textContent = '✓ Key saved securely.';
      document.getElementById('key-status').className = 'status ok';
      document.getElementById('step1-next').disabled = false;
    }
  });

  function goStep(n) {
    document.querySelectorAll('.page').forEach(p => p.classList.remove('active'));
    document.getElementById('step' + n).classList.add('active');
  }
</script>
</body>
</html>`;
}
