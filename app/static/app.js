'use strict';

const BASE = window.location.origin;
const API_HEALTH = `${BASE}/api/health`;
const API_SOURCES = `${BASE}/api/sources`;
const API_CHAT = `${BASE}/api/chat`;

const STORAGE_KEY = "football_assistant_chats";
const MAX_CHATS = 50;

const els = {
  navToggle: document.getElementById("navToggle"),
  closeSidebar: document.getElementById("closeSidebar"),
  sidebar: document.getElementById("sidebar"),
  backdrop: document.getElementById("backdrop"),
  headerToggle: document.getElementById("headerToggle"),
  newChatBtn: document.getElementById("newChatBtn"),
  searchChats: document.getElementById("searchChats"),
  chatList: document.getElementById("chatList"),
  prevChatList: document.getElementById("prevChatList"),
  emptyChats: document.querySelector(".empty-chats"),
  emptyPrev: document.querySelector("#prevChatList .empty-chats"),
  topicsBtn: document.getElementById("topicsBtn"),
  topicsPanel: document.getElementById("topicsPanel"),
  topicsList: document.getElementById("topicsList"),
  chatTitle: document.getElementById("chatTitle"),
  messages: document.getElementById("messages"),
  emptyState: document.getElementById("emptyState"),
  chatContainer: document.getElementById("chatContainer"),
  welcomeInput: document.getElementById("welcomeInput"),
  welcomeSend: document.getElementById("welcomeSend"),
  chips: document.getElementById("chips"),
  promptForm: document.getElementById("promptForm"),
  messageInput: document.getElementById("messageInput"),
  stopBtn: document.getElementById("stopBtn"),
  sendBtn: document.getElementById("sendBtn"),
};

let controller = null;
let currentChatId = null;
let chats = loadChats();
let isStreaming = false;
let typingEl = null;

/* ---------- Storage helpers ---------- */
function loadChats() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    return raw ? JSON.parse(raw) : [];
  } catch (e) {
    return [];
  }
}

function saveChats() {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(chats.slice(0, MAX_CHATS)));
  } catch (e) {
    // storage quota; ignore
  }
}

function shortTitle(text) {
  const t = text.trim().slice(0, 60);
  return t.length > 60 ? t.slice(0, 57) + "..." : t;
}

function findChat(id) {
  return chats.find((c) => c.id === id);
}

/* ---------- Escape / markdown ---------- */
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

/* ---------- Sidebar / nav ---------- */
function toggleSidebar() {
  const open = els.sidebar.classList.toggle("open");
  els.backdrop.style.display = open ? "block" : "none";
  document.body.style.overflow = open ? "hidden" : "";
}

function closeSidebar() {
  els.sidebar.classList.remove("open");
  els.backdrop.style.display = "none";
  document.body.style.overflow = "";
}

els.navToggle.addEventListener("click", toggleSidebar);
els.headerToggle.addEventListener("click", toggleSidebar);
els.closeSidebar.addEventListener("click", closeSidebar);
els.backdrop.addEventListener("click", closeSidebar);

/* ---------- Topics modal ---------- */
let topicsOpen = false;
els.topicsBtn.addEventListener("click", () => {
  topicsOpen = !topicsOpen;
  els.topicsBtn.setAttribute("aria-expanded", String(topicsOpen));
  els.topicsPanel.hidden = !topicsOpen;
  if (topicsOpen) renderTopics();
});

function renderTopics() {
  fetch(API_SOURCES)
    .then((r) => r.json())
    .then((data) => {
      const articles = (data.articles || []).slice();
      els.topicsList.innerHTML = articles
        .map(
          (a) => `
        <div class="topic-item">
          <a href="${escapeHtml(a.source_url || "#")}" target="_blank" rel="noopener">
            ${escapeHtml(a.title || "Untitled")}
          </a>
        </div>
      `
        )
        .join("");
    })
    .catch(() => {
      els.topicsList.innerHTML = "";
    });
}

/* ---------- Chat list rendering ---------- */
function renderChatLists() {
  const now = new Date();
  const todayStr = now.toDateString();

  const todayChats = chats.filter((c) => c.date === todayStr);
  const prevChats = chats.filter((c) => c.date !== todayStr);

  function render(listEl, list) {
    if (!list.length) {
      listEl.innerHTML = `<div class="empty-chats">${list === todayChats ? "No conversations yet" : "No past conversations"}</div>`;
      return;
    }
    listEl.innerHTML = list
      .map(
        (c) => `
      <div class="chat-item ${currentChatId === c.id ? "active" : ""}" data-id="${c.id}">
        <div class="avatar-chat">⚽</div>
        <div class="chat-meta">
          <div class="chat-title">${escapeHtml(c.title)}</div>
          <div class="chat-preview">${escapeHtml(c.preview || "")}</div>
        </div>
        <button class="delete-btn" data-id="${c.id}" title="Delete">🗑</button>
      </div>
    `
      )
      .join("");
  }

  render(els.chatList, todayChats);
  render(els.prevChatList, prevChats);

  // Wire click + delete
  document.querySelectorAll(".chat-item").forEach((el) => {
    el.addEventListener("click", (e) => {
      if (e.target.classList.contains("delete-btn") || e.target.closest(".delete-btn")) return;
      loadChat(el.dataset.id);
    });
  });
  document.querySelectorAll(".delete-btn").forEach((btn) => {
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      deleteChat(btn.dataset.id);
    });
  });
}

function loadChat(id) {
  const c = findChat(id);
  if (!c) return;
  currentChatId = id;
  els.chatTitle.textContent = c.title;
  renderChatLists();
  closeSidebar();

  els.emptyState.classList.add("hidden");
  els.messages.innerHTML = "";

  c.messages.forEach((m) => {
    appendMessage(m.role, m.content, m.sources || [], false);
  });
  scrollBottom();
}

function newChat() {
  currentChatId = null;
  els.chatTitle.textContent = "New Conversation";
  renderChatLists();
  closeSidebar();
  els.emptyState.classList.remove("hidden");
  els.messages.innerHTML = "";
  els.messageInput.value = "";
  els.messageInput.style.height = "auto";
}

function deleteChat(id) {
  chats = chats.filter((c) => c.id !== id);
  saveChats();
  renderChatLists();
  if (currentChatId === id) newChat();
}

function addChat(message, response, sources) {
  const now = new Date();
  const id = Date.now().toString();
  const title = shortTitle(message);
  const date = now.toDateString();

  const entry = {
    id,
    title,
    preview: response.slice(0, 90),
    date,
    messages: [
      { role: "user", content: message },
      { role: "assistant", content: response, sources },
    ],
  };

  chats.unshift(entry);
  saveChats();
  currentChatId = id;
  renderChatLists();
  els.chatTitle.textContent = title;
}

/* ---------- Composer autosize ---------- */
function autosize(el) {
  el.style.height = "auto";
  el.style.height = Math.min(el.scrollHeight, 120) + "px";
}

els.welcomeInput.addEventListener("input", () => autosize(els.welcomeInput));
els.welcomeInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    sendFromWelcome();
  }
});
els.welcomeSend.addEventListener("click", sendFromWelcome);

function sendFromWelcome() {
  const text = els.welcomeInput.value.trim();
  if (!text || isStreaming) return;
  els.welcomeInput.value = "";
  autosize(els.welcomeInput);
  startConversation(text);
}

els.chips.addEventListener("click", (e) => {
  const chip = e.target.closest(".chip");
  if (!chip || isStreaming) return;
  els.welcomeInput.value = chip.dataset.q || "";
  autosize(els.welcomeInput);
  sendFromWelcome();
});

els.messageInput.addEventListener("input", () => autosize(els.messageInput));
els.messageInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    sendMessage();
  }
});

els.promptForm.addEventListener("submit", (e) => {
  e.preventDefault();
  sendMessage();
});

/* ---------- Message rendering ---------- */
function appendMessage(role, content, sources = [], scroll = true) {
  els.emptyState.classList.add("hidden");

  const wrapper = document.createElement("div");
  wrapper.className = `msg ${role}`;

  if (role === "user") {
    wrapper.innerHTML = `
      <div class="bubble">${escapeHtml(content)}</div>
      <div class="avatar">⚽</div>
    `;
  } else {
    const sourcesHtml = sources.length
      ? `
      <div class="sources-wrap">
        <div class="sources-pill" id="pill-${wrapper.dataset.id || Math.random()}">
          <span class="em-dot" aria-hidden="true"></span>
          Sources &middot; <span class="src-count">${sources.length}</span> article${sources.length !== 1 ? "s" : ""}
        </div>
        <div class="sources-body" id="body-${wrapper.dataset.id || Math.random()}">
          ${sources
            .map(
              (s) => `
            <div class="source-item">
              <div class="src-title">${escapeHtml(s.source_title || s.title || "Untitled")}</div>
              <div class="src-meta">${escapeHtml(s.section || "")}</div>
              <div class="src-excerpt">${escapeHtml(s.excerpt || "")}</div>
            </div>
          `
            )
            .join("")}
        </div>
      </div>
      `
      : "";
    wrapper.innerHTML = `
      <div class="avatar">⚽</div>
      <div class="bubble">${renderMarkdown(content)}</div>
      ${sourcesHtml}
      <div class="msg-actions" style="margin-top:6px; display:flex; align-items:center; gap:8px;">
        <button class="copy-btn" title="Copy response">⎌</button>
      </div>
    `;
    // wire pill toggle
    const pill = wrapper.querySelector(".sources-pill");
    const body = wrapper.querySelector(".sources-body");
    if (pill && body) {
      pill.addEventListener("click", () => {
        const open = body.classList.toggle("open");
      });
    }
    // wire copy
    const copyBtn = wrapper.querySelector(".copy-btn");
    if (copyBtn) {
      copyBtn.addEventListener("click", () => {
        navigator.clipboard.writeText(content).then(() => {
          const orig = copyBtn.textContent;
          copyBtn.textContent = "✓";
          setTimeout(() => (copyBtn.textContent = orig), 1200);
        });
      });
    }
  }

  els.messages.appendChild(wrapper);
  if (scroll) scrollBottom();
  return wrapper;
}

function showTyping() {
  if (typingEl) return;
  typingEl = document.createElement("div");
  typingEl.className = "msg bot typing-msg";
  typingEl.innerHTML = `
    <div class="avatar">⚽</div>
    <div class="typing"><span></span><span></span><span></span></div>
  `;
  els.messages.appendChild(typingEl);
  scrollBottom();
}

function hideTyping() {
  if (typingEl) {
    typingEl.remove();
    typingEl = null;
  }
}

function scrollBottom() {
  requestAnimationFrame(() => {
    els.chatContainer.scrollTop = els.chatContainer.scrollHeight;
  });
}

/* ---------- SSE chat ---------- */
function startConversation(message) {
  appendMessage("user", message, [], false);
  els.emptyState.classList.add("hidden");
  const bot = appendMessage("assistant", "", [], false);
  showTyping();
  isStreaming = true;
  setComposerState(false);

  let fullText = "";
  let fullSources = [];
  let sourcesRendered = false;
  let pillEl = null;
  let bodyEl = null;

  const pill = bot.querySelector(".sources-pill");
  const body = bot.querySelector(".sources-body");

  controller = new AbortController();

  fetch(API_CHAT, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message, history: [] }),
    signal: controller.signal,
  })
    .then(async (res) => {
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      let currentEvent = null;

      hideTyping();

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });

        // Split on \n\n event boundary, keep trailing partial in buffer
        const parts = buffer.split("\n\n");
        buffer = parts.pop() || "";

        for (const raw of parts) {
          if (!raw.trim()) continue;
          let eventName = null;
          let dataStr = "";
          for (const line of raw.split("\n")) {
            if (line.startsWith("event: ")) eventName = line.slice(7).trim();
            else if (line.startsWith("data: ")) dataStr += line.slice(6) + "\n";
          }
          dataStr = dataStr.trim();
          if (!eventName || !dataStr) continue;
          handleSSE(eventName, dataStr, { pill, body, bot, userMessage: message });
        }
      }

      // flush remaining buffer as a final event if present
      if (buffer.trim()) {
        const lines = buffer.trim().split("\n");
        let eventName = null;
        let dataStr = "";
        for (const line of lines) {
          if (line.startsWith("event: ")) eventName = line.slice(7).trim();
          else if (line.startsWith("data: ")) dataStr += line.slice(6) + "\n";
        }
        if (eventName) handleSSE(eventName, dataStr.trim(), { pill, body, bot, userMessage: message });
      }

      handleSSE("done", "{}", { pill, body, bot, userMessage: message });
    })
    .catch((err) => {
      hideTyping();
      isStreaming = false;
      setComposerState(true);
      if (err.name === "AbortError") {
        if (fullText) {
          bot.querySelector(".bubble").innerHTML = renderMarkdown(fullText + "\n\n*Stopped.*");
        }
        return;
      }
      const bubble = bot.querySelector(".bubble");
      bubble.innerHTML = renderMarkdown(
        (fullText ? fullText + "\n\n" : "") +
          "*Something went wrong. Please try again.*"
      );
      console.error("Chat error:", err);
    });
}

function handleSSE(event, data, ui) {
  if (event === "sources") {
    try {
      fullSources = JSON.parse(data);
    } catch (e) {
      fullSources = [];
    }
    const bubble = ui.bot.querySelector(".bubble");
    let pill = ui.bot.querySelector(".sources-pill");
    let body = ui.bot.querySelector(".sources-body");
    if (!pill) {
      pill = document.createElement("div");
      pill.className = "sources-pill";
      pill.innerHTML = `
        <span class="em-dot" aria-hidden="true"></span>
        Sources &middot; <span class="src-count">${fullSources.length}</span> article${fullSources.length !== 1 ? "s" : ""}
      `;
      body = document.createElement("div");
      body.className = "sources-body";
      const actions = document.createElement("div");
      actions.className = "msg-actions";
      actions.style.cssText = "margin-top:6px; display:flex; align-items:center; gap:8px;";
      const copyBtn = document.createElement("button");
      copyBtn.className = "copy-btn";
      copyBtn.title = "Copy response";
      copyBtn.textContent = "⎌";
      actions.appendChild(copyBtn);
      bubble.parentNode.insertBefore(pill, bubble.nextSibling);
      bubble.parentNode.insertBefore(body, pill.nextSibling);
      bubble.parentNode.insertBefore(actions, body.nextSibling);
      pill.addEventListener("click", () => body.classList.toggle("open"));
      copyBtn.addEventListener("click", () => {
        const bubbleText = ui.bot.querySelector(".bubble").textContent || "";
        navigator.clipboard.writeText(bubbleText).then(() => {
          const orig = copyBtn.textContent;
          copyBtn.textContent = "✓";
          setTimeout(() => (copyBtn.textContent = orig), 1200);
        });
      });
    }
    const count = pill.querySelector(".src-count");
    if (count) count.textContent = String(fullSources.length);
    body.innerHTML = fullSources
      .map(
        (s) => `
        <div class="source-item">
          <div class="src-title">${escapeHtml(s.source_title || s.title || "Untitled")}</div>
          <div class="src-meta">${escapeHtml(s.section || "")}</div>
          <div class="src-excerpt">${escapeHtml(s.excerpt || "")}</div>
        </div>
      `
      )
      .join("");
    sourcesRendered = true;
  } else if (event === "token") {
    try {
      const obj = JSON.parse(data);
      const text = obj.text || "";
      fullText += text;
      const bubble = ui.bot.querySelector(".bubble");
      bubble.innerHTML = renderMarkdown(fullText);
      scrollBottom();
    } catch (e) {
      // ignore malformed token frames
    }
  } else if (event === "done") {
    isStreaming = false;
    setComposerState(true);
    // Persist conversation
    if (currentChatId) {
      const c = findChat(currentChatId);
      if (c) {
        c.messages.push({ role: "assistant", content: fullText, sources: fullSources });
        c.preview = fullText.slice(0, 90);
        saveChats();
        renderChatLists();
      }
    } else {
      addChat(ui.userMessage, fullText, fullSources);
    }
    scrollBottom();
  } else if (event === "error") {
    hideTyping();
    isStreaming = false;
    setComposerState(true);
    let msg = "Unable to answer right now. Please try again.";
    try {
      const obj = JSON.parse(data);
      if (obj.message) msg = obj.message;
    } catch (e) {}
    const bubble = ui.bot.querySelector(".bubble");
    bubble.innerHTML = renderMarkdown((fullText ? fullText + "\n\n" : "") + "*" + msg + "*");
    scrollBottom();
    console.error("SSE error:", data);
  }
}

function setComposerState(enabled) {
  els.stopBtn.classList.toggle("hidden", enabled);
  els.sendBtn.classList.toggle("hidden", !enabled);
  els.messageInput.disabled = !enabled;
  if (enabled) els.messageInput.focus();
}

function sendMessage() {
  const text = els.messageInput.value.trim();
  if (!text || isStreaming) return;
  els.messageInput.value = "";
  autosize(els.messageInput);
  startConversation(text);
}

els.stopBtn.addEventListener("click", () => {
  if (controller) controller.abort();
  controller = null;
});
els.sendBtn.addEventListener("click", sendMessage);

/* ---------- Init ---------- */
function init() {
  renderChatLists();
  renderTopics();

  // Restore last chat if any
  if (chats.length) {
    loadChat(chats[0].id);
  }

  // Health check (silent, no UI status text to avoid forbidden words)
  fetch(API_HEALTH).catch(() => {});
}

init();
