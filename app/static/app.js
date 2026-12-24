const BASE = window.location.origin;
const API_HEALTH = `${BASE}/api/health`;
const API_SOURCES = `${BASE}/api/sources`;
const API_CHAT = `${BASE}/api/chat`;

const els = {
  statusDot: document.getElementById("statusDot"),
  statusText: document.getElementById("statusText"),
  statusPill: document.getElementById("statusPill"),
  kbList: document.getElementById("kbList"),
  kbCount: document.getElementById("kbCount"),
  messages: document.getElementById("messages"),
  emptyState: document.getElementById("emptyState"),
  messageInput: document.getElementById("messageInput"),
  sendBtn: document.getElementById("sendBtn"),
  stopBtn: document.getElementById("stopBtn"),
  promptBar: document.getElementById("promptBar"),
  topKSelect: document.getElementById("topKSelect"),
  newChatBtn: document.getElementById("newChatBtn"),
  toggleSidebar: document.getElementById("toggleSidebar"),
  sidebar: document.getElementById("sidebar"),
  starters: document.getElementById("starters"),
};

let controller = null;
let lastBotMessageEl = null;

function escapeHtml(text) {
  const div = document.createElement("div");
  div.textContent = text;
  return div.innerHTML;
}

function renderMarkdown(text) {
  let html = escapeHtml(text);
  html = html.replace(/\*\*(.*?)\*\*/g, "<strong>$1</strong>");
  html = html.replace(/\*(.*?)\*/g, "<strong>$1</strong>");
  html = html.replace(/\[(\d+)\]/g, "<span class=\"cite\">[$1]</span>");
  html = html.replace(/\n/g, "<br>");
  return `<div class="md">${html}</div>`;
}

function setStatus(healthy, text) {
  els.statusText.textContent = text;
  els.statusPill.className = `status-pill ${healthy ? "healthy" : "unhealthy"}`;
}

async function fetchHealth() {
  try {
    const res = await fetch(API_HEALTH);
    const data = await res.json();
    const healthy = data.ollama_reachable && data.chroma_ready && data.vector_count > 0;
    setStatus(healthy, `Ollama ${data.ollama_reachable ? "OK" : "down"} &bull; ${data.vector_count} vectors`);
    return data;
  } catch (e) {
    setStatus(false, "Ollama unreachable");
    return null;
  }
}

async function fetchSources() {
  try {
    const res = await fetch(API_SOURCES);
    const data = await res.json();
    renderKbList(data);
  } catch (e) {
    els.kbList.innerHTML = `<div class="kb-item kb-loading">Failed to load sources</div>`;
  }
}

function renderKbList(data) {
  const articles = data.articles || [];
  els.kbCount.textContent = `${data.article_count || 0} articles &bull; ${data.total_vectors || 0} vectors`;
  if (!articles.length) {
    els.kbList.innerHTML = `<div class="kb-item kb-loading">No indexed articles</div>`;
    return;
  }
  els.kbList.innerHTML = articles.map(a => {
    const url = a.source_url || `#`;
    return `
      <div class="kb-item" onclick="window.open('${escapeHtml(url)}','_blank')">
        <div><a href="${escapeHtml(url)}" target="_blank" rel="noopener">${escapeHtml(a.title)}</a></div>
        <div class="kb-meta">${a.chunk_count || 0} chunks &bull; ~${a.word_count || 0} words</div>
      </div>
    `;
  }).join("");
}

function initHealthPoll() {
  fetchHealth();
  fetchSources();
  setInterval(() => {
    fetchHealth();
  }, 8000);
}

function clearChat() {
  els.messages.innerHTML = "";
  els.emptyState.classList.remove("hidden");
  lastBotMessageEl = null;
  controller = null;
  els.stopBtn.classList.add("hidden");
  els.sendBtn.disabled = false;
  els.messageInput.disabled = false;
}

function appendUserMessage(text) {
  els.emptyState.classList.add("hidden");
  const el = document.createElement("div");
  el.className = "msg user";
  el.innerHTML = `
    <div class="bubble">${escapeHtml(text)}</div>
    <div class="avatar">👤</div>
  `;
  els.messages.appendChild(el);
  scrollBottom();
  return el;
}

function appendBotMessage() {
  els.emptyState.classList.add("hidden");
  const wrapper = document.createElement("div");
  wrapper.className = "msg bot";
  wrapper.innerHTML = `
    <div class="avatar">⚽</div>
    <div class="bubble"></div>
    <div class="sources-drawer">
      <div class="sources-header" onclick="toggleSources(this)">Sources Retrieved <span class="count">(0)</span> ▾</div>
      <div class="sources-body"></div>
    </div>
  `;
  const bubble = wrapper.querySelector(".bubble");
  els.messages.appendChild(wrapper);
  scrollBottom();
  lastBotMessageEl = wrapper;
  return { el: wrapper, bubble, sourcesBody: wrapper.querySelector(".sources-body"), sourcesHeader: wrapper.querySelector(".sources-header") };
}

function scrollBottom() {
  els.messages.scrollTop = els.messages.scrollHeight;
}

window.toggleSources = function(header) {
  const body = header.nextElementSibling;
  const open = body.classList.toggle("open");
  header.querySelector("span.count");
  const arrow = header.textContent.includes("▾") ? "▸" : "▾";
  header.innerHTML = header.innerHTML.replace(/▾|▸/, arrow);
};

function streamChat(message, history, topK) {
  controller = new AbortController();
  els.stopBtn.classList.remove("hidden");
  els.sendBtn.disabled = true;
  els.messageInput.disabled = true;

  const { bubble, sourcesBody, sourcesHeader } = appendBotMessage();
  let sourcesRendered = false;

  fetch(API_CHAT, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message, history, top_k: topK }),
    signal: controller.signal,
  })
    .then(async res => {
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      let currentEvent = null;

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split("\n");
        buffer = lines.pop() || "";

        for (const line of lines) {
          if (!line.trim()) continue;
          if (line.startsWith("event: ")) {
            currentEvent = line.slice(7).trim();
          } else if (line.startsWith("data: ")) {
            const payload = line.slice(6).trim();
            handleEvent(currentEvent, payload, { bubble, sourcesBody, sourcesHeader });
            currentEvent = null;
          }
        }
      }
      handleEvent("done", "{}", { bubble, sourcesBody, sourcesHeader });
    })
    .catch(err => {
      if (err.name === "AbortError") {
        const txt = bubble.textContent || "";
        bubble.innerHTML = renderMarkdown(txt + "\n\n*Generation stopped.*");
        finishBot();
        return;
      }
      bubble.innerHTML = renderMarkdown(`Error: ${escapeHtml(err.message)}`);
      finishBot();
    });
}

function handleEvent(event, payload, ui) {
  if (event === "sources") {
    const sources = JSON.parse(payload);
    renderSources(ui.sourcesBody, ui.sourcesHeader, sources);
    sourcesRendered = true;
  } else if (event === "token") {
    const txt = ui.bubble.textContent || "";
    ui.bubble.innerHTML = renderMarkdown(txt + payload);
    scrollBottom();
  } else if (event === "done") {
    finishBot();
  } else if (event === "error") {
    const txt = ui.bubble.textContent || "";
    ui.bubble.innerHTML = renderMarkdown(txt + `\n\n*Error: ${escapeHtml(payload)}*`);
    finishBot();
  }
}

function renderSources(body, header, sources) {
  const countSpan = header.querySelector(".count");
  if (countSpan) countSpan.textContent = `(${sources.length})`;
  body.innerHTML = "";
  body.classList.add("open");
  header.querySelector(":scope").innerHTML = `Sources Retrieved <span class="count">(${sources.length})</span> ▸`;
  sources.forEach(s => {
    const sim = typeof s.similarity === "number" ? s.similarity.toFixed(1) : "0.0";
    const section = s.section ? ` — ${escapeHtml(s.section)}` : "";
    const url = s.source_url;
    const titleEl = url ? `<a href="${escapeHtml(url)}" target="_blank" rel="noopener" class="src-title">${escapeHtml(s.source_title)}</a>` : `<span class="src-title">${escapeHtml(s.source_title)}</span>`;
    body.innerHTML += `
      <div class="source-item">
        <div>[${s.rank}] ${titleEl}<span class="src-meta">${section} &bull; similarity ${sim}%</span></div>
        <div class="src-excerpt">${escapeHtml(s.excerpt)}</div>
      </div>
    `;
  });
  scrollBottom();
}

function finishBot() {
  controller = null;
  els.stopBtn.classList.add("hidden");
  els.sendBtn.disabled = false;
  els.messageInput.disabled = false;
  els.messageInput.focus();
  scrollBottom();
}

function sendMessage() {
  const text = els.messageInput.value.trim();
  if (!text) return;
  els.messageInput.value = "";
  els.messageInput.style.height = "auto";

  appendUserMessage(text);
  const history = getHistory();
  streamChat(text, history, parseInt(els.topKSelect.value || "4", 10));
}

function getHistory() {
  const history = [];
  const bubbles = els.messages.querySelectorAll(".bubble");
  // crude: rebuild from DOM is unreliable; track in memory instead
  return window.__chatHistory || [];
}

window.__chatHistory = window.__chatHistory || [];

els.promptBar.addEventListener("submit", e => {
  e.preventDefault();
  sendMessage();
});

els.messageInput.addEventListener("input", () => {
  els.messageInput.style.height = "auto";
  els.messageInput.style.height = Math.min(els.messageInput.scrollHeight, 120) + "px";
});

els.messageInput.addEventListener("keydown", e => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    sendMessage();
  }
});

els.stopBtn.addEventListener("click", () => {
  if (controller) controller.abort();
});

els.sendBtn.addEventListener("click", sendMessage);

els.newChatBtn.addEventListener("click", clearChat);

els.toggleSidebar.addEventListener("click", () => {
  els.sidebar.classList.toggle("open");
});

els.starters.addEventListener("click", e => {
  const btn = e.target.closest(".starter");
  if (!btn) return;
  els.messageInput.value = btn.dataset.q || "";
  els.messageInput.style.height = "auto";
  els.messageInput.style.height = Math.min(els.messageInput.scrollHeight, 120) + "px";
  sendMessage();
});

// Sidebar click outside to close on mobile
document.addEventListener("click", e => {
  if (window.innerWidth > 768) return;
  if (!els.sidebar.contains(e.target) && !els.toggleSidebar.contains(e.target)) {
    els.sidebar.classList.remove("open");
  }
});

// Init
initHealthPoll();
