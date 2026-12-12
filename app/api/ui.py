"""Self-contained zero-CDN web UI for Semantic Caching LLM API.

Works behind strict ISPs/firewalls because it loads zero external scripts,
stylesheets, or fonts.
"""

UI_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>Semantic Caching LLM API — Interactive Console</title>
<style>
  :root {
    --bg: #0b0f19;
    --card: #121829;
    --card-2: #182036;
    --border: #24304f;
    --text: #e8eefc;
    --muted: #93a3c7;
    --accent: #6366f1;
    --accent-hover: #7c7ff8;
    --green: #10b981;
    --cyan: #06b6d4;
    --amber: #f59e0b;
    --red: #ef4444;
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    background: radial-gradient(circle at top, #17203a 0%, var(--bg) 55%);
    color: var(--text);
    min-height: 100vh;
    padding: 24px 16px 48px;
  }
  .container { max-width: 960px; margin: 0 auto; }
  header {
    display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between;
    gap: 12px; margin-bottom: 24px;
  }
  .brand h1 { font-size: 1.45rem; font-weight: 700; letter-spacing: -0.02em; }
  .brand p { font-size: 0.88rem; color: var(--muted); margin-top: 4px; }
  .pill {
    display: inline-flex; align-items: center; gap: 8px;
    padding: 6px 12px; border-radius: 999px; font-size: 0.82rem; font-weight: 600;
    background: var(--card); border: 1px solid var(--border);
  }
  .dot { width: 9px; height: 9px; border-radius: 50%; background: var(--amber); }
  .dot.ok { background: var(--green); box-shadow: 0 0 8px var(--green); }
  .dot.err { background: var(--red); box-shadow: 0 0 8px var(--red); }
  .grid { display: grid; grid-template-columns: 1fr; gap: 16px; }
  @media (min-width: 820px) { .grid-2 { grid-template-columns: 1.55fr 1fr; } }
  .card {
    background: rgba(18, 24, 41, 0.92);
    border: 1px solid var(--border);
    border-radius: 14px;
    padding: 18px;
    box-shadow: 0 10px 30px rgba(0, 0, 0, 0.25);
  }
  .card h2 { font-size: 1rem; font-weight: 600; margin-bottom: 12px; color: #dbe5ff; }
  label { display: block; font-size: 0.8rem; color: var(--muted); margin-bottom: 5px; }
  input, textarea {
    width: 100%; background: var(--card-2); color: var(--text);
    border: 1px solid var(--border); border-radius: 9px;
    padding: 10px 12px; font-size: 0.92rem; outline: none; transition: border-color .15s;
  }
  input:focus, textarea:focus { border-color: var(--accent); }
  textarea { min-height: 92px; resize: vertical; line-height: 1.45; }
  .row { display: flex; gap: 10px; align-items: center; margin-top: 10px; flex-wrap: wrap; }
  .row > .grow { flex: 1; min-width: 160px; }
  .check { display: inline-flex; align-items: center; gap: 6px; font-size: 0.84rem; color: var(--muted); cursor: pointer; }
  .check input { width: auto; }
  button {
    background: var(--accent); color: #fff; border: none; border-radius: 9px;
    padding: 10px 18px; font-size: 0.9rem; font-weight: 600; cursor: pointer;
    transition: background .15s, opacity .15s;
  }
  button:hover { background: var(--accent-hover); }
  button:disabled { opacity: 0.55; cursor: not-allowed; }
  button.secondary { background: var(--card-2); border: 1px solid var(--border); color: var(--text); }
  button.secondary:hover { background: #222c4a; }
  .result {
    margin-top: 16px; padding: 14px; border-radius: 10px;
    background: var(--card-2); border: 1px solid var(--border); display: none;
  }
  .badges { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 10px; align-items: center; }
  .badge {
    font-size: 0.76rem; font-weight: 700; padding: 4px 10px; border-radius: 999px;
    letter-spacing: 0.02em; text-transform: uppercase;
  }
  .b-exact { background: rgba(16, 185, 129, 0.16); color: #34d399; border: 1px solid rgba(16,185,129,0.4); }
  .b-semantic { background: rgba(6, 182, 212, 0.16); color: #22d3ee; border: 1px solid rgba(6,182,212,0.4); }
  .b-llm { background: rgba(99, 102, 241, 0.18); color: #a5b4fc; border: 1px solid rgba(99,102,241,0.4); }
  .b-warn { background: rgba(245, 158, 11, 0.16); color: #fbbf24; border: 1px solid rgba(245,158,11,0.4); }
  .b-err { background: rgba(239, 68, 68, 0.16); color: #f87171; border: 1px solid rgba(239,68,68,0.4); }
  .answer { white-space: pre-wrap; line-height: 1.55; font-size: 0.93rem; color: var(--text); }
  .stats-grid { display: grid; grid-template-columns: repeat(2, 1fr); gap: 10px; margin-top: 12px; }
  .stat {
    background: var(--card-2); border: 1px solid var(--border); border-radius: 10px; padding: 10px 12px;
  }
  .stat .label { font-size: 0.74rem; color: var(--muted); }
  .stat .val { font-size: 1.15rem; font-weight: 700; margin-top: 3px; }
  .hint { font-size: 0.78rem; color: var(--muted); margin-top: 8px; line-height: 1.4; }
  .mono { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 0.82rem; word-break: break-all; }
  .err-msg { color: #f87171; font-size: 0.85rem; margin-top: 8px; }
  .ok-msg { color: #34d399; font-size: 0.83rem; margin-top: 8px; }
  .links { margin-top: 22px; text-align: center; font-size: 0.82rem; color: var(--muted); }
  .links a { color: #93c5fd; text-decoration: none; margin: 0 8px; }
  .links a:hover { text-decoration: underline; }
</style>
</head>
<body>
<div class="container">
  <header>
    <div class="brand">
      <h1>Semantic Caching LLM API</h1>
      <p>FastAPI &middot; PostgreSQL + pgvector &middot; ONNX Runtime &middot; Groq Cloud LLM</p>
    </div>
    <div class="pill" id="statusPill">
      <span class="dot" id="statusDot"></span>
      <span id="statusText">Checking /ready...</span>
    </div>
  </header>

  <div class="grid grid-2">
    <section class="card">
      <h2>Ask a Query (<code>POST /query</code>)</h2>
      <label for="apiKey">User API Key (<code>X-API-Key</code>)</label>
      <input id="apiKey" type="password" placeholder="sc_..." autocomplete="off" />

      <div style="margin-top: 12px;">
        <label for="prompt">Prompt</label>
        <textarea id="prompt" placeholder="e.g. How can I be a good geologist?"></textarea>
      </div>

      <div class="row">
        <div class="grow">
          <label for="namespace">Namespace</label>
          <input id="namespace" type="text" value="default" />
        </div>
        <label class="check" style="margin-top: 18px;">
          <input id="bypassCache" type="checkbox" />
          Bypass cache
        </label>
        <button id="sendBtn" style="margin-top: 18px;" onclick="sendQuery()">Send Query</button>
      </div>

      <div id="queryErr" class="err-msg"></div>

      <div id="resultBox" class="result">
        <div class="badges" id="resultBadges"></div>
        <div class="answer" id="resultAnswer"></div>
      </div>

      <div class="hint">
        Tip: Send the same question twice to see <b>exact_cache</b>, or rephrase it (e.g. <i>"What should I do to be a great geologist?"</i>) to see <b>semantic_cache</b> powered by ONNX + pgvector.
      </div>
    </section>

    <section class="card">
      <h2>Admin Metrics &amp; Keys</h2>
      <label for="adminKey">Admin Key (<code>X-Admin-Key</code>)</label>
      <div class="row" style="margin-top: 0;">
        <input id="adminKey" class="grow" type="password" placeholder="Optional — for /admin/*" autocomplete="off" />
        <button class="secondary" onclick="loadStats()">Refresh</button>
      </div>

      <div id="adminErr" class="err-msg"></div>

      <div class="stats-grid" id="statsGrid">
        <div class="stat"><div class="label">Cache Hit Rate</div><div class="val" id="sHitRate">—</div></div>
        <div class="stat"><div class="label">Tokens Saved</div><div class="val" id="sTokens">—</div></div>
        <div class="stat"><div class="label">Avg Cache Latency</div><div class="val" id="sCacheMs">—</div></div>
        <div class="stat"><div class="label">Avg LLM Latency</div><div class="val" id="sLlmMs">—</div></div>
        <div class="stat"><div class="label">Exact / Semantic Hits</div><div class="val" id="sHits">—</div></div>
        <div class="stat"><div class="label">LLM Calls / Entries</div><div class="val" id="sLlm">—</div></div>
      </div>

      <hr style="border: none; border-top: 1px solid var(--border); margin: 16px 0;" />

      <label for="newKeyName">Create User API Key</label>
      <div class="row" style="margin-top: 0;">
        <input id="newKeyName" class="grow" type="text" placeholder="demo-user" />
        <button class="secondary" onclick="createKey()">Create</button>
      </div>
      <div id="newKeyOut" class="ok-msg mono"></div>
    </section>
  </div>

  <div class="links">
    <a href="/health">/health</a> &middot;
    <a href="/ready">/ready</a> &middot;
    <a href="/openapi.json">/openapi.json</a> &middot;
    <a href="/docs">/docs</a>
  </div>
</div>

<script>
  const apiKeyEl = document.getElementById("apiKey");
  const adminKeyEl = document.getElementById("adminKey");
  apiKeyEl.value = sessionStorage.getItem("sc_api_key") || "";
  adminKeyEl.value = sessionStorage.getItem("sc_admin_key") || "";
  apiKeyEl.addEventListener("input", () => sessionStorage.setItem("sc_api_key", apiKeyEl.value));
  adminKeyEl.addEventListener("input", () => sessionStorage.setItem("sc_admin_key", adminKeyEl.value));

  async function checkReady() {
    const dot = document.getElementById("statusDot");
    const txt = document.getElementById("statusText");
    try {
      const r = await fetch("/ready");
      const d = await r.json();
      if (r.ok) {
        dot.className = "dot ok";
        txt.textContent = "Ready · " + d.llm_provider + " (" + d.llm_model + ")";
      } else {
        dot.className = "dot err";
        txt.textContent = "Not Ready (" + r.status + ")";
      }
    } catch (e) {
      dot.className = "dot err";
      txt.textContent = "Unreachable";
    }
  }

  function makeBadge(text, cls) {
    const s = document.createElement("span");
    s.className = "badge " + cls;
    s.textContent = text;
    return s;
  }

  async function sendQuery() {
    const btn = document.getElementById("sendBtn");
    const err = document.getElementById("queryErr");
    const box = document.getElementById("resultBox");
    const badges = document.getElementById("resultBadges");
    const ans = document.getElementById("resultAnswer");
    err.textContent = "";
    const prompt = document.getElementById("prompt").value.trim();
    const key = apiKeyEl.value.trim();
    if (!key) { err.textContent = "Please enter an X-API-Key first."; return; }
    if (!prompt) { err.textContent = "Please enter a prompt."; return; }

    btn.disabled = true;
    btn.textContent = "Sending...";
    try {
      const r = await fetch("/query", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-API-Key": key },
        body: JSON.stringify({
          prompt,
          namespace: document.getElementById("namespace").value.trim() || "default",
          bypass_cache: document.getElementById("bypassCache").checked
        })
      });
      const d = await r.json();
      if (!r.ok) {
        err.textContent = "Error " + r.status + ": " + (d.detail || JSON.stringify(d));
        box.style.display = "none";
        return;
      }
      badges.innerHTML = "";
      const srcCls = d.source === "exact_cache" ? "b-exact" : (d.source === "semantic_cache" ? "b-semantic" : "b-llm");
      badges.appendChild(makeBadge(d.source.replace("_", " "), srcCls));
      badges.appendChild(makeBadge("sim " + d.similarity_score, "b-llm"));
      badges.appendChild(makeBadge(d.response_time_ms + " ms", "b-exact"));
      if (d.tokens_saved > 0) badges.appendChild(makeBadge(d.tokens_saved + " tokens saved", "b-semantic"));
      if (d.safety_bypassed) badges.appendChild(makeBadge("safety bypass: " + (d.bypass_reason || "guard"), "b-warn"));
      ans.textContent = d.answer;
      box.style.display = "block";
    } catch (e) {
      err.textContent = "Network error: " + e.message;
    } finally {
      btn.disabled = false;
      btn.textContent = "Send Query";
    }
  }

  async function loadStats() {
    const err = document.getElementById("adminErr");
    err.textContent = "";
    const key = adminKeyEl.value.trim();
    if (!key) { err.textContent = "Enter X-Admin-Key to load stats."; return; }
    try {
      const r = await fetch("/admin/stats", { headers: { "X-Admin-Key": key } });
      const d = await r.json();
      if (!r.ok) { err.textContent = "Error " + r.status + ": " + (d.detail || ""); return; }
      document.getElementById("sHitRate").textContent = d.cache_hit_rate_percent + "%";
      document.getElementById("sTokens").textContent = d.total_tokens_saved;
      document.getElementById("sCacheMs").textContent = d.avg_cache_latency_ms + " ms";
      document.getElementById("sLlmMs").textContent = d.avg_llm_latency_ms + " ms";
      document.getElementById("sHits").textContent = d.exact_cache_hits + " / " + d.semantic_cache_hits;
      document.getElementById("sLlm").textContent = d.llm_calls + " / " + d.active_cache_entries;
    } catch (e) {
      err.textContent = "Network error: " + e.message;
    }
  }

  async function createKey() {
    const err = document.getElementById("adminErr");
    const out = document.getElementById("newKeyOut");
    err.textContent = ""; out.textContent = "";
    const key = adminKeyEl.value.trim();
    const name = document.getElementById("newKeyName").value.trim() || "demo-user";
    if (!key) { err.textContent = "Enter X-Admin-Key first."; return; }
    try {
      const r = await fetch("/admin/keys", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Admin-Key": key },
        body: JSON.stringify({ name, rpm_limit: 15, daily_llm_quota: 30 })
      });
      const d = await r.json();
      if (!r.ok) { err.textContent = "Error " + r.status + ": " + (d.detail || ""); return; }
      out.textContent = "New API key (shown once): " + d.api_key;
      apiKeyEl.value = d.api_key;
      sessionStorage.setItem("sc_api_key", d.api_key);
    } catch (e) {
      err.textContent = "Network error: " + e.message;
    }
  }

  checkReady();
</script>
</body>
</html>
"""
