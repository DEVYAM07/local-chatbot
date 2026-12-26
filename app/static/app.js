(function () {
  'use strict';

  /* ---------- Configuration ---------- */
  const BASE = window.location.origin;
  const API_HEALTH = `${BASE}/api/health`;
  const API_SOURCES = `${BASE}/api/sources`;
  const API_CHAT = `${BASE}/api/chat`;

  const STORAGE_KEY = 'football_assistant_chats';
  const MAX_CHATS = 50;
  const TOP_K = 4;

  /* ---------- DOM references ---------- */
  const els = {
    navToggle: document.getElementById('navToggle'),
    closeSidebar: document.getElementById('closeSidebar'),
    sidebar: document.getElementById('sidebar'),
    backdrop: document.getElementById('backdrop'),
    headerToggle: document.getElementById('headerToggle'),
    newChatBtn: document.getElementById('newChatBtn'),
    searchChats: document.getElementById('searchChats'),
    searchClear: document.getElementById('searchClear'),
    chatList: document.getElementById('chatList'),
    prevChatList: document.getElementById('prevChatList'),
    topicsBtn: document.getElementById('topicsBtn'),
    topicsPanel: document.getElementById('topicsPanel'),
    topicsList: document.getElementById('topicsList'),
    chatTitle: document.getElementById('chatTitle'),
    messages: document.getElementById('messages'),
    emptyState: document.getElementById('emptyState'),
    chatContainer: document.getElementById('chatContainer'),
    welcomeInput: document.getElementById('welcomeInput'),
    welcomeSend: document.getElementById('welcomeSend'),
    chips: document.getElementById('chips'),
    promptForm: document.getElementById('promptForm'),
    messageInput: document.getElementById('messageInput'),
    stopBtn: document.getElementById('stopBtn'),
    sendBtn: document.getElementById('sendBtn'),
    composerDock: document.querySelector('.composer-dock'),
  };

  /* ---------- Module-level state ---------- */
  let chats = loadChats();
  let currentChatId = null;
  let controller = null;
  let isStreaming = false;
  let typingEl = null;
  let topicsOpen = false;
  let view = 'welcome';
  let searchQuery = '';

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
    return t.length > 60 ? t.slice(0, 57) + '...' : t;
  }

  function findChat(id) {
    return chats.find((c) => c.id === id);
  }

  function sourceTitle(s) {
    return s.title || s.source_title || 'Untitled';
  }

  function sourceUrl(s) {
    return s.url || s.source_url || '#';
  }

  function sourceSection(s) {
    return s.section || '';
  }

  function sourceExcerpt(s) {
    return s.excerpt || '';
  }

  function sourceRank(s) {
    return s.rank != null ? s.rank : s.index != null ? s.index : 0;
  }

  /* ---------- View state ---------- */
  function setView(next) {
    if (view === next) return;
    view = next;
    if (next === 'welcome') {
      els.emptyState.classList.remove('hidden');
      if (els.composerDock) els.composerDock.classList.add('hidden');
    } else {
      els.emptyState.classList.add('hidden');
      if (els.composerDock) els.composerDock.classList.remove('hidden');
    }
  }

  /* ---------- Escape / markdown ---------- */
  function escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
  }

  function renderMarkdown(text) {
    let html = escapeHtml(text);
    html = html.replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>');
    html = html.replace(/\*(.*?)\*/g, '<strong>$1</strong>');
    html = html.replace(
      /\[(\d+)\]/g,
      '<button type="button" class="cite-btn" data-cite="$1">[$1]</button>'
    );
    html = html.replace(/\n/g, '<br>');
    return '<div class="md">' + html + '</div>';
  }

  /* ---------- SSE parsing ---------- */
  function parseSSE(block) {
    let eventName = null;
    let dataStr = '';
    for (const line of block.split('\n')) {
      if (line.startsWith('event: ')) {
        eventName = line.slice(7).trim();
      } else if (line.startsWith('data: ')) {
        dataStr += line.slice(6) + '\n';
      }
    }
    return { event: eventName, data: dataStr.trim() };
  }

  /* ---------- Sidebar / nav ---------- */
  function toggleSidebar() {
    const open = els.sidebar.classList.toggle('open');
    els.backdrop.style.display = open ? 'block' : 'none';
    document.body.style.overflow = open ? 'hidden' : '';
  }

  function closeSidebar() {
    els.sidebar.classList.remove('open');
    els.backdrop.style.display = 'none';
    document.body.style.overflow = '';
  }

  els.navToggle.addEventListener('click', toggleSidebar);
  els.headerToggle.addEventListener('click', toggleSidebar);
  els.closeSidebar.addEventListener('click', closeSidebar);
  els.backdrop.addEventListener('click', closeSidebar);

  /* ---------- Topics panel ---------- */
  els.topicsBtn.addEventListener('click', () => {
    topicsOpen = !topicsOpen;
    els.topicsBtn.setAttribute('aria-expanded', String(topicsOpen));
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
            (a) =>
              '<div class="topic-item">' +
              '<a href="' +
              escapeHtml(a.source_url || '#') +
              '" target="_blank" rel="noopener noreferrer">' +
              escapeHtml(a.title || 'Untitled') +
              '</a>' +
              '</div>'
          )
          .join('');
      })
      .catch(() => {
        els.topicsList.innerHTML = '';
      });
  }

  /* ---------- Chat list ---------- */
  function matchesQuery(chat, query) {
    if (!query) return true;
    const q = query.toLowerCase();
    const title = (chat.title || '').toLowerCase();
    if (title.includes(q)) return true;
    return (chat.messages || []).some((m) => {
      const text = (m.text || m.content || '').toLowerCase();
      return text.includes(q);
    });
  }

  function renderChatLists() {
    const now = new Date();
    const todayStr = now.toDateString();

    const filtered = chats.filter((c) => matchesQuery(c, searchQuery));
    const todayChats = filtered.filter((c) => c.date === todayStr);
    const prevChats = filtered.filter((c) => c.date !== todayStr);

    const todaySection = els.chatList.parentElement;
    const prevSection = els.prevChatList.parentElement;

    function render(sectionEl, listEl, list, emptyLabel) {
      if (!list.length) {
        listEl.innerHTML = '';
        if (searchQuery) {
          sectionEl.style.display = 'none';
        } else {
          sectionEl.style.display = '';
          listEl.innerHTML = '<div class="empty-chats">' + escapeHtml(emptyLabel) + '</div>';
        }
        return;
      }
      sectionEl.style.display = '';
      listEl.innerHTML = list
        .map(
          (c) =>
            '<div class="chat-item ' +
            (currentChatId === c.id ? 'active' : '') +
            '" data-id="' +
            escapeHtml(c.id) +
            '">' +
            '<div class="avatar-chat">\u26BD</div>' +
            '<div class="chat-meta">' +
            '<div class="chat-title">' +
            escapeHtml(c.title) +
            '</div>' +
            '<div class="chat-preview">' +
            escapeHtml(c.preview || '') +
            '</div>' +
            '</div>' +
            '<button class="delete-btn" data-id="' +
            escapeHtml(c.id) +
            '" title="Delete">\u2624</button>' +
            '</div>'
        )
        .join('');
    }

    render(todaySection, els.chatList, todayChats, 'No conversations yet');
    render(prevSection, els.prevChatList, prevChats, 'No past conversations');

    if (searchQuery && filtered.length === 0) {
      todaySection.style.display = '';
      prevSection.style.display = 'none';
      els.chatList.innerHTML = '<div class="empty-chats">No matching chats</div>';
    }

    document.querySelectorAll('.chat-item').forEach((el) => {
      el.addEventListener('click', (e) => {
        if (e.target.classList.contains('delete-btn') || e.target.closest('.delete-btn')) {
          return;
        }
        loadChat(el.dataset.id);
      });
    });
    document.querySelectorAll('.delete-btn').forEach((btn) => {
      btn.addEventListener('click', (e) => {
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

    els.messages.innerHTML = '';
    c.messages.forEach((m) => {
      appendMessage(m.role, m.content, m.sources || [], false);
    });
    scrollBottom();
    setView(c.messages && c.messages.length ? 'chat' : 'welcome');
  }

  function newChat() {
    currentChatId = null;
    els.chatTitle.textContent = 'New Conversation';
    renderChatLists();
    closeSidebar();
    els.messages.innerHTML = '';
    els.messageInput.value = '';
    els.messageInput.style.height = 'auto';
    setView('welcome');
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
    const entry = {
      id,
      title: shortTitle(message),
      preview: response.slice(0, 90),
      date: now.toDateString(),
      messages: [
        { role: 'user', content: message },
        { role: 'assistant', content: response, sources },
      ],
    };
    chats.unshift(entry);
    saveChats();
    currentChatId = id;
    renderChatLists();
    els.chatTitle.textContent = entry.title;
    setView('chat');
  }

  /* ---------- Composer autosize ---------- */
  function autosize(el) {
    el.style.height = 'auto';
    el.style.height = Math.min(el.scrollHeight, 120) + 'px';
  }

  /* ---------- Sources drawer helpers ---------- */
  function renderSourcesBody(sources) {
    return (
      '<div class="sources-body">' +
      sources
        .map(
          (s, i) =>
            '<div class="source-item" data-rank="' +
            escapeHtml(String(sourceRank(s) || i + 1)) +
            '">' +
            '<div class="src-head">' +
            '<span class="src-rank">#' +
            escapeHtml(String(sourceRank(s) || i + 1)) +
            '</span>' +
            '<a href="' +
            escapeHtml(sourceUrl(s)) +
            '" target="_blank" rel="noopener noreferrer" class="src-title-link">' +
            escapeHtml(sourceTitle(s)) +
            '</a>' +
            '</div>' +
            (sourceSection(s)
              ? '<div class="src-meta">' + escapeHtml(sourceSection(s)) + '</div>'
              : '') +
            '<div class="src-excerpt">' +
            escapeHtml(sourceExcerpt(s)) +
            '</div>' +
            '</div>'
        )
        .join('') +
      '</div>'
    );
  }

  /* ---------- Message rendering ---------- */
  function appendMessage(role, content, sources = [], scroll = true) {
    if (role === 'assistant') setView('chat');

    const wrapper = document.createElement('div');
    wrapper.className = 'msg ' + role;

    if (role === 'user') {
      wrapper.innerHTML =
        '<div class="bubble">' + escapeHtml(content) + '</div>' + '<div class="avatar">\u26BD</div>';
    } else {
      const hasSources = sources && sources.length > 0;
      const pillDisplay = hasSources ? 'inline-flex' : 'none';
      const sourcesHtml =
        '<div class="sources-wrap">' +
        '<button type="button" class="sources-pill" style="display:' +
        pillDisplay +
        ';" aria-expanded="false">' +
        '<span class="em-dot" aria-hidden="true"></span>' +
        'Sources &middot; <span class="src-count">' +
        (sources && sources.length ? sources.length : 0) +
        '</span> article' +
        ((!sources || sources.length !== 1) ? 's' : '') +
        '</button>' +
        renderSourcesBody(sources || []) +
        '</div>';
      wrapper.innerHTML =
        '<div class="avatar">\u26BD</div>' +
        '<div class="bubble">' +
        renderMarkdown(content) +
        '</div>' +
        sourcesHtml +
        '<div class="msg-actions" style="margin-top:6px; display:flex; align-items:center; gap:8px;">' +
        '<button class="copy-btn" title="Copy response">\u233A</button>' +
        '</div>';

      const pill = wrapper.querySelector('.sources-pill');
      const body = wrapper.querySelector('.sources-body');
      if (pill && body) {
        pill.addEventListener('click', () => {
          const open = !body.classList.contains('open');
          body.classList.toggle('open');
          pill.setAttribute('aria-expanded', String(open));
        });
      }
      const copyBtn = wrapper.querySelector('.copy-btn');
      if (copyBtn) {
        copyBtn.addEventListener('click', () => {
          navigator.clipboard.writeText(content).then(() => {
            const orig = copyBtn.textContent;
            copyBtn.textContent = '\u2713';
            setTimeout(() => {
              copyBtn.textContent = orig;
            }, 1200);
          });
        });
      }
      // Wire citation badges within this message
      wrapper.querySelectorAll('.cite-btn').forEach((btn) => {
        btn.addEventListener('click', (e) => {
          e.preventDefault();
          e.stopPropagation();
          const citeNum = btn.getAttribute('data-cite');
          if (!body) return;
          body.classList.add('open');
          if (pill) pill.setAttribute('aria-expanded', 'true');
          const target = body.querySelector('.source-item[data-rank="' + escapeHtml(citeNum) + '"]');
          if (target) {
            target.classList.add('cite-highlight');
            target.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
            setTimeout(() => {
              target.classList.remove('cite-highlight');
            }, 1400);
          }
        });
      });
    }

    els.messages.appendChild(wrapper);
    if (scroll) scrollBottom();
    return wrapper;
  }

  function showTyping() {
    if (typingEl) return;
    typingEl = document.createElement('div');
    typingEl.className = 'msg bot typing-msg';
    typingEl.innerHTML =
      '<div class="avatar">\u26BD</div>' +
      '<div class="typing"><span></span><span></span><span></span></div>';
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

  /* ---------- Composer state ---------- */
  function setComposerState(enabled) {
    els.stopBtn.classList.toggle('hidden', enabled);
    els.sendBtn.classList.toggle('hidden', !enabled);
    els.messageInput.disabled = !enabled;
    if (enabled) els.messageInput.focus();
  }

  /* ---------- SSE chat ---------- */
  function handleSSE(event, data, turn) {
    if (event === 'sources') {
      try {
        turn.sources = JSON.parse(data);
      } catch (e) {
        turn.sources = [];
      }
      if (turn.sourcesEl) {
        const countEl = turn.sourcesEl.parentNode.querySelector('.src-count');
        if (countEl) countEl.textContent = String(turn.sources && turn.sources.length ? turn.sources.length : 0);
        turn.sourcesEl.innerHTML = renderSourcesBody(turn.sources || []);
        const pill = turn.assistantMsg.querySelector('.sources-pill');
        if (pill) {
          pill.style.display = turn.sources && turn.sources.length ? 'inline-flex' : 'none';
        }
        // Re-wire citation badges after sources body is re-rendered (streaming case)
        turn.assistantMsg.querySelectorAll('.cite-btn').forEach((btn) => {
          btn.addEventListener('click', (e) => {
            e.preventDefault();
            e.stopPropagation();
            const citeNum = btn.getAttribute('data-cite');
            if (!turn.sourcesEl) return;
            turn.sourcesEl.classList.add('open');
            if (pill) pill.setAttribute('aria-expanded', 'true');
            const target = turn.sourcesEl.querySelector('.source-item[data-rank="' + escapeHtml(citeNum) + '"]');
            if (target) {
              target.classList.add('cite-highlight');
              target.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
              setTimeout(() => {
                target.classList.remove('cite-highlight');
              }, 1400);
            }
          });
        });
        // Re-wire pill toggle
        if (pill && turn.sourcesEl) {
          pill.onclick = null;
          pill.addEventListener('click', () => {
            const open = !turn.sourcesEl.classList.contains('open');
            turn.sourcesEl.classList.toggle('open');
            pill.setAttribute('aria-expanded', String(open));
          });
        }
      }
    } else if (event === 'token') {
      try {
        const obj = JSON.parse(data);
        const text = obj.text || '';
        turn.text += text;
        if (turn.contentEl) {
          turn.contentEl.innerHTML = renderMarkdown(turn.text);
        }
        scrollBottom();
      } catch (e) {
        // ignore malformed token frames
      }
    } else if (event === 'done') {
      if (turn.doneReceived) return;
      turn.doneReceived = true;
      isStreaming = false;
      setComposerState(true);
      if (turn.conversation) {
        turn.conversation.messages.push({
          role: 'assistant',
          content: turn.text,
          sources: turn.sources,
        });
        turn.conversation.preview = turn.text.slice(0, 90);
        saveChats();
        renderChatLists();
      } else {
        addChat(turn.userMessage, turn.text, turn.sources);
      }
      scrollBottom();
    } else if (event === 'error') {
      hideTyping();
      isStreaming = false;
      setComposerState(true);
      let msg = 'Unable to answer right now. Please try again.';
      try {
        const obj = JSON.parse(data);
        if (obj.message) msg = obj.message;
      } catch (e) {}
      if (turn.contentEl) {
        turn.contentEl.innerHTML =
          renderMarkdown((turn.text ? turn.text + '\n\n' : '') + '*' + msg + '*');
      }
      scrollBottom();
      console.error('SSE error:', data);
    }
  }

  function sendMessage(promptText) {
    const text = promptText.trim();
    if (!text || isStreaming) return;

    const conversation = currentChatId ? findChat(currentChatId) : null;
    const history = conversation ? conversation.messages.slice() : [];

    const turn = {
      text: '',
      sources: [],
      userMessage: text,
      assistantMsg: null,
      conversation,
      contentEl: null,
      sourcesEl: null,
      actionsEl: null,
      doneReceived: false,
    };

    if (els.messageInput && els.messageInput.value) {
      els.messageInput.value = '';
      autosize(els.messageInput);
    }
    if (els.welcomeInput && els.welcomeInput.value) {
      els.welcomeInput.value = '';
      autosize(els.welcomeInput);
    }

    appendMessage('user', text, [], false);

    turn.assistantMsg = appendMessage('assistant', '', [], false);
    turn.contentEl = turn.assistantMsg.querySelector('.bubble');
    turn.sourcesEl = turn.assistantMsg.querySelector('.sources-body');
    turn.actionsEl = turn.assistantMsg.querySelector('.msg-actions');

    const pill = turn.assistantMsg.querySelector('.sources-pill');
    if (pill && turn.sourcesEl) {
      pill.addEventListener('click', () => {
        const open = !turn.sourcesEl.classList.contains('open');
        turn.sourcesEl.classList.toggle('open');
        pill.setAttribute('aria-expanded', String(open));
      });
    }

    showTyping();
    isStreaming = true;
    setComposerState(false);

    controller = new AbortController();

    fetch(API_CHAT, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ message: text, history, top_k: TOP_K }),
      signal: controller.signal,
    })
      .then(async (res) => {
        if (!res.ok) throw new Error('HTTP ' + res.status);
        const reader = res.body.getReader();
        const decoder = new TextDecoder();
        let buffer = '';

        hideTyping();

        while (true) {
          const result = await reader.read();
          if (result.done) break;
          buffer += decoder.decode(result.value, { stream: true });
          const parts = buffer.split('\n\n');
          buffer = parts.pop() || '';
          for (const raw of parts) {
            if (!raw.trim()) continue;
            const parsed = parseSSE(raw);
            if (parsed.event) handleSSE(parsed.event, parsed.data, turn);
          }
        }

        if (buffer.trim()) {
          const parsed = parseSSE(buffer.trim());
          if (parsed.event) handleSSE(parsed.event, parsed.data, turn);
        }
      })
      .catch((err) => {
        hideTyping();
        isStreaming = false;
        setComposerState(true);
        if (err.name === 'AbortError') {
          if (turn.text && turn.contentEl) {
            turn.contentEl.innerHTML = renderMarkdown(turn.text + '\n\n*Stopped.*');
          }
          return;
        }
        if (turn.contentEl) {
          turn.contentEl.innerHTML =
            renderMarkdown((turn.text ? turn.text + '\n\n' : '') + '*Something went wrong. Please try again.*');
        }
        console.error('Chat error:', err);
      });
  }

  function sendFromWelcome() {
    const text = els.welcomeInput.value.trim();
    if (!text || isStreaming) return;
    sendMessage(text);
  }

  /* ---------- Composer wiring ---------- */
  els.welcomeInput.addEventListener('input', () => autosize(els.welcomeInput));
  els.welcomeInput.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      sendFromWelcome();
    }
  });
  els.welcomeSend.addEventListener('click', sendFromWelcome);

  els.chips.addEventListener('click', (e) => {
    const chip = e.target.closest('.chip');
    if (!chip || isStreaming) return;
    els.welcomeInput.value = chip.dataset.q || '';
    autosize(els.welcomeInput);
    sendFromWelcome();
  });

  els.messageInput.addEventListener('input', () => autosize(els.messageInput));
  els.messageInput.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      sendMessage();
    }
  });

  els.promptForm.addEventListener('submit', (e) => {
    e.preventDefault();
    sendMessage();
  });

  els.stopBtn.addEventListener('click', () => {
    if (controller) controller.abort();
    controller = null;
  });
  els.sendBtn.addEventListener('click', sendMessage);

  /* ---------- New chat ---------- */
  els.newChatBtn.addEventListener('click', newChat);

  /* ---------- Search chats ---------- */
  function updateSearchClear() {
    els.searchClear.hidden = !els.searchChats.value;
  }

  els.searchChats.addEventListener('input', (e) => {
    searchQuery = (e.target.value || '').trim().toLowerCase();
    updateSearchClear();
    renderChatLists();
  });

  els.searchChats.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      els.searchChats.value = '';
      searchQuery = '';
      updateSearchClear();
      renderChatLists();
    }
  });

  els.searchClear.addEventListener('click', () => {
    els.searchChats.value = '';
    searchQuery = '';
    updateSearchClear();
    els.searchChats.focus();
    renderChatLists();
  });

  /* ---------- Init ---------- */
  function init() {
    renderChatLists();
    renderTopics();

    if (chats.length) {
      loadChat(chats[0].id);
    } else {
      setView('welcome');
    }

    fetch(API_HEALTH).catch(() => {});
  }

  init();
})();
