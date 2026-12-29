const state = {
  view: "all",        // "all" | "bookmarked" | "hidden" | "topic"
  topicSlug: null,
  lens: "all",        // "all" | "rising" | "hot" | "weekly"
  displayMode: localStorage.getItem("huginn_display_mode") || "cards",
  search: "",
  sort: "momentum",
  translateLang: localStorage.getItem("huginn_translate_lang") || "auto",
  showOriginalIds: new Set(),
  compareIds: new Set(),
  topics: [],
  repos: [],
  stats: null,
  activeProvider: "gemini",
};

const LANG_COLORS = {
  Python: "#3572A5",
  TypeScript: "#3178C6",
  JavaScript: "#F1E05A",
  Rust: "#DEA584",
  Go: "#00ADD8",
  "C++": "#F34B7D",
  C: "#555555",
  "C#": "#178600",
  Java: "#B07219",
  GDScript: "#355570",
  Swift: "#F05138",
  Kotlin: "#A97BFF",
  Shell: "#89E051",
};

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => Array.from(document.querySelectorAll(sel));

async function api(url, options = {}) {
  const resp = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    throw new Error(data.detail || `HTTP ${resp.status}`);
  }
  return data;
}

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function showToast(msg) {
  const el = $("#toast");
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(showToast._t);
  showToast._t = setTimeout(() => el.classList.add("hidden"), 3200);
}

function showBanner(msg, isError = false) {
  const el = $("#banner");
  if (!msg) {
    el.classList.add("hidden");
    return;
  }
  el.classList.toggle("error", isError);
  el.innerHTML = `<span>${escapeHtml(msg)}</span><button class="icon-btn" onclick="showBanner('')">✕</button>`;
  el.classList.remove("hidden");
}

function formatNumber(n) {
  if (n >= 1000) return (n / 1000).toFixed(1).replace(/\.0$/, "") + "k";
  return String(n);
}

function formatAgeDays(iso) {
  const diff = Math.max(1, Math.floor((Date.now() - new Date(iso).getTime()) / 86400000));
  if (diff < 30) return `${diff} дн.`;
  const months = Math.floor(diff / 30);
  if (months < 12) return `${months} мес.`;
  return `${(diff / 365).toFixed(1)} г.`;
}

function renderSparkline(snapshots, currentStars) {
  const pts = (snapshots || []).map((s) => Number(s.stars));
  if (pts.length < 2) {
    // Subtle baseline indicator on first scan
    return `<svg class="sparkline" viewBox="0 0 72 28" title="Снимков: ${pts.length}. При следующем скане появится график роста">
      <line x1="4" y1="22" x2="68" y2="10" stroke="#2dd4bf" stroke-width="1.8" stroke-dasharray="3 3" opacity="0.55" />
      <circle cx="68" cy="10" r="2.6" fill="#2dd4bf" />
    </svg>`;
  }
  const min = Math.min(...pts);
  const max = Math.max(...pts);
  const range = Math.max(max - min, 1);
  const coords = pts.map((v, idx) => {
    const x = 4 + (idx / (pts.length - 1)) * 64;
    const y = 24 - ((v - min) / range) * 18;
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  });
  const last = coords[coords.length - 1].split(",");
  return `<svg class="sparkline" viewBox="0 0 72 28" title="История звёзд (${pts.length} снимков, сейчас ${currentStars})">
    <polyline fill="none" stroke="#2dd4bf" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" points="${coords.join(" ")}" />
    <circle cx="${last[0]}" cy="${last[1]}" r="2.6" fill="#2dd4bf" />
  </svg>`;
}

async function loadStats() {
  const s = await api("/api/stats");
  state.stats = s;
  $("#count-all").textContent = s.total;
  $("#count-bookmarked").textContent = s.bookmarked;
  $("#count-hidden").textContent = s.hidden;
  $("#lens-all-cnt").textContent = `(${s.total})`;
  $("#lens-rising-cnt").textContent = `(${s.rising})`;
  $("#lens-hot-cnt").textContent = `(${s.hot})`;

  const ghEl = $("#status-github");
  ghEl.className = `status-pill ${s.github_authenticated ? "ok" : "warn"}`;
  ghEl.querySelector("span:last-child").textContent = s.github_authenticated
    ? "GitHub Token: активен"
    : "GitHub: без токена (60/ч)";

  const llmEl = $("#status-llm");
  const providerLabels = {
    gemini: "Gemini",
    openai_compatible: "OpenAI/OpenRouter",
    ollama: "Ollama (локально)",
  };
  llmEl.className = `status-pill ${s.llm_configured ? "ok" : "warn"}`;
  llmEl.querySelector("span:last-child").textContent = s.llm_configured
    ? `LLM: ${providerLabels[s.llm_provider] || s.llm_provider}`
    : "LLM: не настроена";
}

async function loadTopics() {
  state.topics = await api("/api/topics");
  const container = $("#topics-list");
  container.innerHTML = state.topics
    .map((t) => {
      const active = state.view === "topic" && state.topicSlug === t.slug ? "active" : "";
      return `<div class="topic-row">
        <button class="nav-item ${active}" data-topic="${escapeHtml(t.slug)}">
          <span class="nav-icon">${escapeHtml(t.icon || "📡")}</span>
          <span class="nav-text">${escapeHtml(t.name)}</span>
          <span class="nav-badge">${t.repo_count || 0}</span>
        </button>
        <button class="icon-btn topic-edit-btn" data-edit-topic="${escapeHtml(t.slug)}" title="Редактировать рубрику">✎</button>
      </div>`;
    })
    .join("");

  container.querySelectorAll("[data-topic]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.view = "topic";
      state.topicSlug = btn.dataset.topic;
      updateNavSelection();
      loadRepos();
    });
  });

  container.querySelectorAll("[data-edit-topic]").forEach((btn) => {
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      const topic = state.topics.find((t) => t.slug === btn.dataset.editTopic);
      if (topic) openTopicModal(topic);
    });
  });
}

function updateNavSelection() {
  $$(".sidebar .nav-item").forEach((el) => el.classList.remove("active"));
  if (state.view === "topic" && state.topicSlug) {
    const t = state.topics.find((x) => x.slug === state.topicSlug);
    const activeBtn = document.querySelector(`[data-topic="${CSS.escape(state.topicSlug)}"]`);
    if (activeBtn) activeBtn.classList.add("active");
    $("#view-title").textContent = t ? `${t.icon} ${t.name}` : state.topicSlug;
    $("#view-subtitle").textContent = t?.description || "Тематическая подборка GitHub";
    $("#btn-scan").textContent = "⟳ Сканировать рубрику";
  } else {
    const activeBtn = document.querySelector(`[data-view="${state.view}"]`);
    if (activeBtn) activeBtn.classList.add("active");
    if (state.view === "bookmarked") {
      $("#view-title").textContent = "★ Избранное";
      $("#view-subtitle").textContent = "Сохранённые вами проекты";
    } else if (state.view === "early") {
      $("#view-title").textContent = "⚡ Ранние сигналы (Hugging Face + arXiv)";
      $("#view-subtitle").textContent = "Новые статьи и трендовые модели до того, как они взорвутся на GitHub";
    } else if (state.view === "hidden") {
      $("#view-title").textContent = "⊘ Скрытые";
      $("#view-subtitle").textContent = "Проекты, убранные из основной ленты";
    } else {
      $("#view-title").textContent = "Все рубрики";
      $("#view-subtitle").textContent = "Свежие быстрорастущие репозитории GitHub с ИИ-разбором";
    }
    $("#btn-scan").textContent = "⟳ Запустить радар";
  }
}

function updateRssLink() {
  const params = new URLSearchParams();
  if (state.view === "topic" && state.topicSlug) params.set("topic", state.topicSlug);
  if (state.lens !== "all") params.set("lens", state.lens);
  const qs = params.toString();
  const link = $("#link-rss");
  if (link) link.href = qs ? `/rss.xml?${qs}` : "/rss.xml";

  const exp = $("#link-export-md");
  if (exp) {
    const ep = new URLSearchParams(params);
    if (state.view === "bookmarked") ep.set("bookmarked", "true");
    exp.href = `/api/export/markdown?${ep.toString()}`;
  }
}

function updateCompareBar() {
  const bar = $("#compare-bar");
  const count = state.compareIds.size;
  if (count === 0) {
    bar.classList.add("hidden");
    return;
  }
  bar.classList.remove("hidden");
  $("#compare-bar-text").textContent = `Выбрано для сравнения: ${count} / 4`;
  $("#btn-compare-open").disabled = count < 2;
}

async function loadBriefingCached() {
  const box = $("#briefing-box");
  if (state.view === "early" || state.view === "hidden" || state.view === "bookmarked") {
    box.classList.add("hidden");
    return;
  }
  const slug = state.view === "topic" ? state.topicSlug : "";
  const res = await api(`/api/briefing${slug ? `?topic=${encodeURIComponent(slug)}` : ""}`);
  if (res.briefing) {
    renderBriefing(res.briefing);
  } else {
    box.classList.add("hidden");
  }
}

function renderBriefing(b) {
  const box = $("#briefing-box");
  if (!b) {
    box.classList.add("hidden");
    return;
  }
  const picksHtml = (b.picks || [])
    .map(
      (p) => `<div class="briefing-pick">
        <div><a href="${escapeHtml(p.url || `https://github.com/${p.repo}`)}" target="_blank" rel="noopener"><strong>${escapeHtml(p.repo)}</strong></a></div>
        <div class="hint" style="margin-top:4px;color:var(--text-muted);">${escapeHtml(p.reason || "")}</div>
      </div>`
    )
    .join("");

  box.innerHTML = `
    <div class="briefing-head">
      <h3>📰 ${escapeHtml(b.title || "Сводка")}</h3>
      <div class="card-actions">
        <span class="model-stamp">${escapeHtml(b.model_name || "")}</span>
        <button class="btn btn-ghost btn-sm" id="btn-briefing-refresh">⟳ Обновить</button>
        <button class="icon-btn" id="btn-briefing-close">✕</button>
      </div>
    </div>
    <p class="digest-text">${escapeHtml(b.overview || "")}</p>
    ${picksHtml ? `<div class="briefing-picks">${picksHtml}</div>` : ""}
    ${b.watch_out ? `<div class="hint">⚠ ${escapeHtml(b.watch_out)}</div>` : ""}
  `;
  box.classList.remove("hidden");
  $("#btn-briefing-refresh")?.addEventListener("click", () => runBriefing(true));
  $("#btn-briefing-close")?.addEventListener("click", () => box.classList.add("hidden"));
}

async function runBriefing(force = false) {
  const btn = $("#btn-briefing");
  const prev = btn.textContent;
  btn.disabled = true;
  btn.textContent = "Генерация сводки...";
  try {
    const res = await api("/api/briefing", {
      method: "POST",
      body: JSON.stringify({
        topic_slug: state.view === "topic" ? state.topicSlug : null,
        force,
      }),
    });
    renderBriefing(res.briefing);
    showToast("Редакционная сводка готова");
  } catch (err) {
    showBanner(err.message, true);
  } finally {
    btn.disabled = false;
    btn.textContent = prev;
  }
}

async function loadEarlySignals(force = false) {
  const feed = $("#feed");
  $("#briefing-box").classList.add("hidden");
  feed.innerHTML = `<div class="empty-state"><p>Загружаю свежие тренды с Hugging Face и arXiv...</p></div>`;
  try {
    const data = await api(`/api/early-signals?force=${force ? "true" : "false"}`);
    const papers = data.papers || [];
    const models = data.models || [];

    const papersHtml = papers
      .map(
        (p) => `<article class="card">
          <div class="card-header">
            <div class="card-identity">
              <div class="repo-link-row">
                <a class="repo-name" href="${escapeHtml(p.url || p.arxiv_url)}" target="_blank" rel="noopener">${escapeHtml(p.title)}</a>
                <span class="badge badge-rising">▲ ${p.upvotes}</span>
              </div>
            </div>
          </div>
          <p class="raw-desc">${escapeHtml(p.summary)}</p>
          <div class="card-footer">
            <div class="card-actions">
              <a class="btn btn-secondary btn-sm" href="${escapeHtml(p.arxiv_url)}" target="_blank" rel="noopener">arXiv ↗</a>
              <a class="btn btn-ghost btn-sm" href="${escapeHtml(p.url)}" target="_blank" rel="noopener">HF Paper ↗</a>
              ${p.github_url ? `<a class="btn btn-primary btn-sm" href="${escapeHtml(p.github_url)}" target="_blank" rel="noopener">GitHub ★ ${p.github_stars || ""} ↗</a>` : ""}
            </div>
          </div>
        </article>`
      )
      .join("");

    const modelsHtml = models
      .map(
        (m) => `<article class="card">
          <div class="card-header">
            <div class="card-identity">
              <div class="repo-link-row">
                <a class="repo-name" href="${escapeHtml(m.url)}" target="_blank" rel="noopener">${escapeHtml(m.title)}</a>
                ${m.pipeline_tag ? `<span class="badge badge-hot">${escapeHtml(m.pipeline_tag)}</span>` : ""}
              </div>
              <div class="meta-row">
                <span>♥ ${formatNumber(m.likes)}</span>
                <span>⬇ ${formatNumber(m.downloads)}</span>
              </div>
            </div>
            <a class="btn btn-ghost btn-sm" href="${escapeHtml(m.url)}" target="_blank" rel="noopener">Hugging Face ↗</a>
          </div>
        </article>`
      )
      .join("");

    feed.innerHTML = `
      <div class="early-section-title">📄 Daily Papers (Hugging Face / arXiv)</div>
      ${papersHtml || '<div class="hint">Нет данных</div>'}
      <div class="early-section-title" style="margin-top:18px;">🤗 Hugging Face Trending Models</div>
      ${modelsHtml || '<div class="hint">Нет данных</div>'}
    `;
  } catch (err) {
    showBanner(err.message, true);
  }
}

async function openSimilarModal(repoId, repoName) {
  $("#similar-modal-title").textContent = `🔎 Похожие на ${repoName}`;
  $("#similar-list").innerHTML = `<p class="hint">Ищу аналоги на GitHub...</p>`;
  $("#modal-similar").classList.remove("hidden");
  try {
    const res = await api(`/api/repos/${repoId}/similar`);
    const items = res.items || [];
    if (!items.length) {
      $("#similar-list").innerHTML = `<p class="hint">Аналоги не найдены.</p>`;
      return;
    }
    $("#similar-list").innerHTML = `<div class="repo-table-wrap">
      <table class="repo-table">
        <thead><tr><th>Репозиторий</th><th>Язык</th><th>Звёзды</th><th>Действия</th></tr></thead>
        <tbody>
          ${items
            .map(
              (r) => `<tr>
                <td>
                  <a class="repo-name" href="${escapeHtml(r.html_url)}" target="_blank" rel="noopener">${escapeHtml(r.full_name)}</a>
                  <div class="hint" style="margin-top:4px;">${escapeHtml((r.description || "").slice(0, 140))}</div>
                </td>
                <td>${escapeHtml(r.language || "—")}</td>
                <td style="font-family:var(--font-mono);">★ ${formatNumber(r.stars)}</td>
                <td>
                  ${r.id ? `<button class="btn btn-secondary btn-sm" data-sim-compare="${r.id}">⚖ Сравнить</button>` : ""}
                </td>
              </tr>`
            )
            .join("")}
        </tbody>
      </table>
    </div>`;

    $("#similar-list").querySelectorAll("[data-sim-compare]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const sid = Number(btn.dataset.simCompare);
        state.compareIds.add(repoId);
        state.compareIds.add(sid);
        updateCompareBar();
        btn.textContent = "✓ Добавлен";
        btn.disabled = true;
      });
    });
  } catch (err) {
    $("#similar-list").innerHTML = `<p style="color:var(--danger)">${escapeHtml(err.message)}</p>`;
  }
}

async function loadRepos() {
  updateRssLink();
  if (state.view === "early") {
    await loadEarlySignals(false);
    return;
  }
  loadBriefingCached().catch(() => {});
  const params = new URLSearchParams();
  if (state.view === "topic" && state.topicSlug) params.set("topic", state.topicSlug);
  if (state.view === "bookmarked") params.set("bookmarked", "true");
  if (state.view === "hidden") params.set("hidden", "true");
  if (state.lens !== "all") params.set("lens", state.lens);
  if (state.search.trim()) params.set("search", state.search.trim());
  params.set("sort", state.sort);

  state.repos = await api(`/api/repos?${params.toString()}`);
  renderFeed();
}

function resolveEffectiveTargetLang(text, requested) {
  if (requested && requested !== "auto") return requested;
  const letters = (text || "").match(/\p{L}/gu) || [];
  if (!letters.length) return "ru";
  const cyr = (text || "").match(/[а-яА-ЯёЁ]/g) || [];
  return cyr.length / letters.length >= 0.4 ? "en" : "ru";
}

function getActiveTranslation(repo) {
  const effective = resolveEffectiveTargetLang(repo.description || "", state.translateLang);
  const tr = (repo.translations || {})[effective];
  if (!tr) return null;
  return { ...tr, target_lang: effective };
}

function renderRepoCard(repo) {
  const s = repo.summary;
  const langColor = LANG_COLORS[repo.language] || "#60a5fa";
  const lensBadge =
    repo.lens === "rising"
      ? `<span class="badge badge-rising">🔥 RISING</span>`
      : `<span class="badge badge-hot">⚡ HOT</span>`;

  const deltaText =
    repo.star_delta > 0
      ? `+${formatNumber(repo.star_delta)} (${repo.growth_pct}%)`
      : `~${repo.stars_per_day}/день`;

  const tr = getActiveTranslation(repo);
  const showingOriginal = state.showOriginalIds.has(repo.id);
  const hasDesc = Boolean((repo.description || "").trim());

  let bodyHtml = "";
  if (s) {
    const reqTag = s.requirements
      ? `<span class="tag tag-req">⚙ ${escapeHtml(s.requirements)}</span>`
      : "";
    let hwTag = "";
    if (s.hardware_fit === "fits") {
      hwTag = `<span class="tag tag-hw-fits">✅ Пойдёт локально${s.hardware_note ? ": " + escapeHtml(s.hardware_note) : ""}</span>`;
    } else if (s.hardware_fit === "tight") {
      hwTag = `<span class="tag tag-hw-tight">⚠ Впритык${s.hardware_note ? ": " + escapeHtml(s.hardware_note) : ""}</span>`;
    } else if (s.hardware_fit === "cloud_only") {
      hwTag = `<span class="tag tag-hw-cloud">❌ Нужен GPU/API${s.hardware_note ? ": " + escapeHtml(s.hardware_note) : ""}</span>`;
    }
    const tagsHtml = (s.tags || [])
      .map((tag) => `<span class="tag">#${escapeHtml(tag)}</span>`)
      .join("");
    const installHtml = s.install_cmd
      ? `<div class="install-bar">
          <code class="install-cmd">${escapeHtml(s.install_cmd)}</code>
          <button class="btn btn-ghost btn-sm" data-copy="${escapeHtml(s.install_cmd)}">Копировать</button>
        </div>`
      : "";

    bodyHtml = `
      <h3 class="digest-headline">${escapeHtml(s.headline || repo.name)}</h3>
      <div class="digest-grid">
        <div class="digest-block">
          <div class="digest-label">Что это</div>
          <p class="digest-text">${escapeHtml(s.what_is_it)}</p>
        </div>
        <div class="digest-block">
          <div class="digest-label">Где полезно</div>
          <p class="digest-text">${escapeHtml(s.where_useful)}</p>
        </div>
        <div class="digest-block">
          <div class="digest-label">Что интересного</div>
          <p class="digest-text">${escapeHtml(s.whats_interesting)}</p>
        </div>
        <div class="digest-block">
          <div class="digest-label">Как использовать</div>
          <p class="digest-text">${escapeHtml(s.how_to_use)}</p>
        </div>
      </div>
      ${installHtml}
      <div class="tags-row">${hwTag}${reqTag}${tagsHtml}</div>
    `;
  } else {
    const rawTags = (repo.topics || [])
      .slice(0, 6)
      .map((t) => `<span class="tag">#${escapeHtml(t)}</span>`)
      .join("");

    let descHtml = "";
    if (tr && !showingOriginal) {
      const pair = `${escapeHtml(tr.source_lang)} → ${escapeHtml(tr.target_lang)}`;
      descHtml = `<p class="raw-desc"><span class="translation-pill">${pair}</span>${escapeHtml(tr.translated_text)}</p>`;
    } else {
      descHtml = `<p class="raw-desc">${escapeHtml(repo.description || "Описание не указано на GitHub.")}</p>`;
    }

    bodyHtml = `
      ${descHtml}
      ${rawTags ? `<div class="tags-row">${rawTags}</div>` : ""}
    `;
  }

  let translateBtnHtml = "";
  if (hasDesc && !s) {
    if (tr) {
      translateBtnHtml = `<button class="btn btn-ghost btn-sm" data-toggle-orig="${repo.id}">
        ${showingOriginal ? "🌐 Показать перевод" : "Оригинал"}
      </button>`;
    } else {
      translateBtnHtml = `<button class="btn btn-ghost btn-sm" data-translate="${repo.id}">
        🌐 Перевести
      </button>`;
    }
  }

  const previewHtml = repo.preview_image
    ? `<a class="preview-wrap" href="${escapeHtml(repo.preview_image)}" target="_blank" rel="noopener">
        <img class="preview-img" src="${escapeHtml(repo.preview_image)}" alt="${escapeHtml(repo.full_name)}" loading="lazy" onerror="this.parentElement.remove()" />
      </a>`
    : "";

  const releaseBadge = repo.latest_release
    ? `<span class="badge badge-release">🏷 ${escapeHtml(repo.latest_release)}</span>`
    : "";

  const hnBadge =
    repo.hn_points > 0
      ? `<a class="badge badge-hn" href="${escapeHtml(repo.hn_url || "https://news.ycombinator.com")}" target="_blank" rel="noopener">🟠 HN ${repo.hn_points}</a>`
      : "";

  const isComparing = state.compareIds.has(repo.id);

  return `<article class="card" data-repo-id="${repo.id}">
    <div class="card-header">
      <div class="card-identity">
        <div class="repo-link-row">
          <a class="repo-name" href="${escapeHtml(repo.html_url)}" target="_blank" rel="noopener">${escapeHtml(repo.full_name)}</a>
          ${lensBadge}
          ${releaseBadge}
          ${hnBadge}
        </div>
        <div class="meta-row">
          ${repo.language ? `<span><span class="lang-dot" style="background:${langColor}"></span>${escapeHtml(repo.language)}</span>` : ""}
          ${repo.license_name ? `<span>⚖ ${escapeHtml(repo.license_name)}</span>` : ""}
          <span>Возраст: ${formatAgeDays(repo.created_at)}</span>
          <span>Форки: ${formatNumber(repo.forks)}</span>
          <span>Импульс: ${repo.momentum_score}</span>
        </div>
      </div>
      <div class="card-metrics">
        ${renderSparkline(repo.snapshots, repo.stars)}
        <div class="metric-block">
          <div class="metric-stars">★ ${formatNumber(repo.stars)}</div>
          <div class="metric-velocity">${escapeHtml(deltaText)}</div>
        </div>
      </div>
    </div>

    ${previewHtml}
    ${bodyHtml}

    <div class="card-footer">
      <div class="card-actions">
        <button class="btn ${s ? "btn-ghost" : "btn-secondary"} btn-sm" data-summarize="${repo.id}" data-force="${s ? "1" : "0"}">
          ${s ? "⟳ Обновить ИИ-разбор" : "✦ Разобрать с ИИ"}
        </button>
        ${translateBtnHtml}
        <button class="btn btn-ghost btn-sm ${isComparing ? "btn-compare-active" : ""}" data-compare="${repo.id}">
          ${isComparing ? "⚖ В сравнении" : "⚖ Сравнить"}
        </button>
        <button class="btn btn-ghost btn-sm" data-similar="${repo.id}" data-name="${escapeHtml(repo.full_name)}">
          🔎 Аналоги
        </button>
        <button class="btn btn-ghost btn-sm" data-bookmark="${repo.id}" data-val="${repo.is_bookmarked ? "0" : "1"}">
          ${repo.is_bookmarked ? "★ В избранном" : "☆ В избранное"}
        </button>
        <button class="btn btn-ghost btn-sm" data-hide="${repo.id}" data-val="${repo.is_hidden ? "0" : "1"}">
          ${repo.is_hidden ? "Вернуть в ленту" : "Скрыть"}
        </button>
        <a class="btn btn-ghost btn-sm" href="${escapeHtml(repo.html_url)}" target="_blank" rel="noopener">GitHub ↗</a>
      </div>
      ${s ? `<span class="model-stamp">${escapeHtml(s.model_name || "")}</span>` : ""}
    </div>
  </article>`;
}

function renderTableView() {
  const rows = state.repos
    .map((repo) => {
      const s = repo.summary;
      const tr = getActiveTranslation(repo);
      const desc = s?.headline || s?.what_is_it || tr?.translated_text || repo.description || "—";
      const deltaText =
        repo.star_delta > 0 ? `+${formatNumber(repo.star_delta)}` : `~${repo.stars_per_day}/д`;
      const isComparing = state.compareIds.has(repo.id);
      const hnHtml =
        repo.hn_points > 0
          ? `<a class="badge badge-hn" href="${escapeHtml(repo.hn_url)}" target="_blank" rel="noopener">HN ${repo.hn_points}</a>`
          : "";

      return `<tr>
        <td>
          <div class="repo-link-row">
            <a class="repo-name" href="${escapeHtml(repo.html_url)}" target="_blank" rel="noopener">${escapeHtml(repo.full_name)}</a>
            ${hnHtml}
          </div>
          <div class="hint" style="margin-top:4px;max-width:420px;">${escapeHtml(desc.slice(0, 150))}</div>
        </td>
        <td>${escapeHtml(repo.language || "—")}</td>
        <td>${escapeHtml(repo.license_name || "—")}</td>
        <td style="font-family:var(--font-mono);white-space:nowrap;">
          <div>★ ${formatNumber(repo.stars)}</div>
          <div class="metric-velocity">${escapeHtml(deltaText)}</div>
        </td>
        <td>
          <div>${escapeHtml(s?.requirements || "—")}</div>
          ${repo.latest_release ? `<span class="badge badge-release">${escapeHtml(repo.latest_release)}</span>` : ""}
        </td>
        <td style="white-space:nowrap;">
          <button class="btn btn-ghost btn-sm ${isComparing ? "btn-compare-active" : ""}" data-compare="${repo.id}">⚖</button>
          <button class="btn btn-ghost btn-sm" data-summarize="${repo.id}" data-force="${s ? "1" : "0"}">✦</button>
        </td>
      </tr>`;
    })
    .join("");

  return `<div class="repo-table-wrap">
    <table class="repo-table">
      <thead>
        <tr>
          <th>Репозиторий</th>
          <th>Язык</th>
          <th>Лицензия</th>
          <th>Звёзды / Рост</th>
          <th>Требования / Релиз</th>
          <th>Действия</th>
        </tr>
      </thead>
      <tbody>${rows}</tbody>
    </table>
  </div>`;
}

function renderFeed() {
  const feed = $("#feed");
  if (!state.repos.length) {
    feed.innerHTML = `<div class="empty-state">
      <h3>Пока нет проектов в этой ленте</h3>
      <p>Нажмите «Запустить радар», чтобы собрать свежие быстрорастущие репозитории с GitHub.</p>
      <button class="btn btn-primary" onclick="runScan()">⟳ Запустить радар</button>
    </div>`;
    return;
  }

  feed.innerHTML =
    state.displayMode === "table"
      ? renderTableView()
      : state.repos.map(renderRepoCard).join("");

  feed.querySelectorAll("[data-compare]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const id = Number(btn.dataset.compare);
      if (state.compareIds.has(id)) {
        state.compareIds.delete(id);
      } else {
        if (state.compareIds.size >= 4) {
          showToast("Можно сравнить до 4 проектов одновременно");
          return;
        }
        state.compareIds.add(id);
      }
      updateCompareBar();
      renderFeed();
    });
  });

  feed.querySelectorAll("[data-similar]").forEach((btn) => {
    btn.addEventListener("click", () => {
      openSimilarModal(Number(btn.dataset.similar), btn.dataset.name);
    });
  });

  feed.querySelectorAll("[data-copy]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      await navigator.clipboard.writeText(btn.dataset.copy);
      showToast("Команда скопирована");
    });
  });

  feed.querySelectorAll("[data-translate]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const id = Number(btn.dataset.translate);
      btn.disabled = true;
      btn.textContent = "Перевод...";
      try {
        const res = await api(`/api/repos/${id}/translate`, {
          method: "POST",
          body: JSON.stringify({ target_lang: state.translateLang }),
        });
        const repo = state.repos.find((r) => r.id === id);
        if (repo) {
          repo.translations = repo.translations || {};
          repo.translations[res.target_lang] = {
            source_lang: res.source_lang,
            translated_text: res.translated_text,
          };
          state.showOriginalIds.delete(id);
        }
        renderFeed();
      } catch (err) {
        showBanner(err.message, true);
        btn.disabled = false;
        btn.textContent = "🌐 Перевести";
      }
    });
  });

  feed.querySelectorAll("[data-toggle-orig]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const id = Number(btn.dataset.toggleOrig);
      if (state.showOriginalIds.has(id)) {
        state.showOriginalIds.delete(id);
      } else {
        state.showOriginalIds.add(id);
      }
      renderFeed();
    });
  });

  feed.querySelectorAll("[data-summarize]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const id = Number(btn.dataset.summarize);
      const force = btn.dataset.force === "1";
      btn.disabled = true;
      btn.textContent = "Анализ README...";
      try {
        await api(`/api/repos/${id}/summarize`, {
          method: "POST",
          body: JSON.stringify({ force }),
        });
        showToast("ИИ-выжимка готова");
        await Promise.all([loadStats(), loadRepos()]);
      } catch (err) {
        showBanner(err.message, true);
        btn.disabled = false;
        btn.textContent = force ? "⟳ Обновить ИИ-разбор" : "✦ Разобрать с ИИ";
      }
    });
  });

  feed.querySelectorAll("[data-bookmark]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const id = Number(btn.dataset.bookmark);
      const is_bookmarked = btn.dataset.val === "1";
      await api(`/api/repos/${id}`, {
        method: "PATCH",
        body: JSON.stringify({ is_bookmarked }),
      });
      await Promise.all([loadStats(), loadRepos()]);
    });
  });

  feed.querySelectorAll("[data-hide]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const id = Number(btn.dataset.hide);
      const is_hidden = btn.dataset.val === "1";
      await api(`/api/repos/${id}`, {
        method: "PATCH",
        body: JSON.stringify({ is_hidden }),
      });
      await Promise.all([loadStats(), loadTopics(), loadRepos()]);
    });
  });
}

async function runScan() {
  const btn = $("#btn-scan");
  const prevText = btn.textContent;
  btn.disabled = true;
  btn.textContent = "Сканирование GitHub...";
  showBanner("");
  try {
    const payload = {
      topic_slug: state.view === "topic" ? state.topicSlug : null,
      auto_summarize: 0,
    };
    const res = await api("/api/scan", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    showToast(`Найдено новых: ${res.added}, обновлено: ${res.updated}, отсеяно шума: ${res.filtered_out}`);
    if (res.errors && res.errors.length) {
      showBanner(res.errors[0], true);
    }
    await Promise.all([loadStats(), loadTopics(), loadRepos()]);
  } catch (err) {
    showBanner(err.message, true);
  } finally {
    btn.disabled = false;
    btn.textContent = prevText;
  }
}

async function runEnrichFeed() {
  const targets = state.repos.filter((r) => !r.enriched_at).slice(0, 12);
  if (!targets.length) {
    showToast("Все верхние проекты уже обогащены (превью + HN)");
    return;
  }
  const btn = $("#btn-enrich-feed");
  const prev = btn.textContent;
  btn.disabled = true;
  btn.textContent = "Загрузка превью...";
  try {
    const res = await api("/api/repos/enrich-batch", {
      method: "POST",
      body: JSON.stringify({ repo_ids: targets.map((r) => r.id) }),
    });
    showToast(`Обогащено проектов: ${res.enriched}`);
    await loadRepos();
  } catch (err) {
    showBanner(err.message, true);
  } finally {
    btn.disabled = false;
    btn.textContent = prev;
  }
}

async function runSendTelegram() {
  if (!state.stats?.telegram_configured) {
    openSettingsModal();
    showToast("Укажите Telegram Bot Token и Chat ID в Настройках");
    return;
  }
  const btn = $("#btn-send-tg");
  btn.disabled = true;
  try {
    const res = await api("/api/telegram/send", {
      method: "POST",
      body: JSON.stringify({
        topic_slug: state.view === "topic" ? state.topicSlug : null,
        lens: state.lens,
        limit: 6,
        lang: state.translateLang === "auto" ? "ru" : state.translateLang,
      }),
    });
    showToast(`Отправлено в Telegram (${res.count} проектов)`);
  } catch (err) {
    showBanner(err.message, true);
  } finally {
    btn.disabled = false;
  }
}

async function openCompareModal(withAi = false) {
  const ids = Array.from(state.compareIds);
  if (ids.length < 2) return;
  $("#modal-compare").classList.remove("hidden");
  const aiBox = $("#compare-ai-box");
  if (!withAi) {
    aiBox.classList.add("hidden");
    aiBox.innerHTML = "";
  } else {
    aiBox.classList.remove("hidden");
    aiBox.innerHTML = "<span>ИИ сравнивает выбранные проекты...</span>";
  }

  try {
    const res = await api("/api/repos/compare", {
      method: "POST",
      body: JSON.stringify({ repo_ids: ids, with_ai: withAi }),
    });
    const repos = res.repos || [];
    const headerCols = repos.map((r) => `<th><a href="${escapeHtml(r.html_url)}" target="_blank" rel="noopener">${escapeHtml(r.full_name)}</a></th>`).join("");
    const row = (label, fn) => `<tr><th>${label}</th>${repos.map((r) => `<td>${fn(r)}</td>`).join("")}</tr>`;
    $("#compare-table-wrap").innerHTML = `<div class="repo-table-wrap">
      <table class="repo-table">
        <thead><tr><th>Параметр</th>${headerCols}</tr></thead>
        <tbody>
          ${row("Звёзды", (r) => `★ ${formatNumber(r.stars)}`)}
          ${row("Скорость", (r) => `~${r.stars_per_day}/день`)}
          ${row("Форки", (r) => formatNumber(r.forks))}
          ${row("Язык", (r) => escapeHtml(r.language || "—"))}
          ${row("Лицензия", (r) => escapeHtml(r.license_name || "—"))}
          ${row("Релиз", (r) => escapeHtml(r.latest_release || "—"))}
          ${row("Hacker News", (r) => (r.hn_points ? `🟠 ${r.hn_points}` : "—"))}
          ${row("Требования", (r) => escapeHtml(r.summary?.requirements || "—"))}
          ${row("Суть", (r) => escapeHtml(r.summary?.what_is_it || r.description || "—"))}
        </tbody>
      </table>
    </div>`;

    if (res.ai) {
      const recs = (res.ai.recommendations || [])
        .map(
          (x) =>
            `<div><strong>${escapeHtml(x.repo)}</strong>: ${escapeHtml(x.best_for)}<br/><span class="hint">+ ${escapeHtml(x.pros)} | − ${escapeHtml(x.cons)}</span></div>`
        )
        .join("");
      aiBox.classList.remove("hidden");
      aiBox.innerHTML = `<div><strong>Вердикт ИИ (${escapeHtml(res.ai.model || "")}):</strong> ${escapeHtml(res.ai.verdict)}</div>${recs}`;
    }
  } catch (err) {
    aiBox.classList.remove("hidden");
    aiBox.innerHTML = `<span style="color:var(--danger)">${escapeHtml(err.message)}</span>`;
  }
}

async function runTranslateFeed() {
  const targets = state.repos.filter(
    (r) => !r.summary && (r.description || "").trim()
  );
  if (!targets.length) {
    showToast("Нет непереведённых описаний в ленте");
    return;
  }
  const btn = $("#btn-translate-feed");
  const prevText = btn.textContent;
  btn.disabled = true;
  btn.textContent = "Перевод...";
  showBanner("");
  try {
    const res = await api("/api/repos/translate-batch", {
      method: "POST",
      body: JSON.stringify({
        repo_ids: targets.map((r) => r.id),
        target_lang: state.translateLang,
      }),
    });
    for (const item of res.results || []) {
      const repo = state.repos.find((r) => r.id === item.repo_id);
      if (repo && item.translated_text) {
        repo.translations = repo.translations || {};
        repo.translations[item.target_lang] = {
          source_lang: item.source_lang,
          translated_text: item.translated_text,
        };
        state.showOriginalIds.delete(repo.id);
      }
    }
    renderFeed();
    showToast(`Переведено описаний: ${res.translated}`);
    if (res.errors && res.errors.length) {
      showBanner(res.errors[0], true);
    }
  } catch (err) {
    showBanner(err.message, true);
  } finally {
    btn.disabled = false;
    btn.textContent = prevText;
  }
}

async function runBatchSummarize() {
  const btn = $("#btn-batch-ai");
  const prevText = btn.textContent;
  btn.disabled = true;
  btn.textContent = "Генерация выжимок...";
  showBanner("");
  try {
    const res = await api("/api/repos/summarize-batch", {
      method: "POST",
      body: JSON.stringify({
        topic_slug: state.view === "topic" ? state.topicSlug : null,
        limit: 5,
      }),
    });
    showToast(`Готово ИИ-выжимок: ${res.summarized}`);
    if (res.errors && res.errors.length) {
      showBanner(res.errors[0], true);
    }
    await Promise.all([loadStats(), loadRepos()]);
  } catch (err) {
    showBanner(err.message, true);
  } finally {
    btn.disabled = false;
    btn.textContent = prevText;
  }
}

/* Settings Modal */
function switchProviderTab(provider) {
  state.activeProvider = provider;
  $$("#provider-tabs .provider-tab").forEach((el) => {
    el.classList.toggle("active", el.dataset.provider === provider);
  });
  $$(".provider-panel").forEach((el) => {
    el.classList.toggle("hidden", el.dataset.panel !== provider);
  });
}

async function openSettingsModal() {
  const s = await api("/api/settings");
  $("#set-github-token").value = "";
  $("#set-github-token").placeholder = s.github_token_set
    ? `Сохранён: ${s.github_token_masked} (введите новый, чтобы заменить)`
    : "ghp_...";

  $("#set-gemini-key").value = "";
  $("#set-gemini-key").placeholder = s.gemini_api_key_set
    ? `Сохранён: ${s.gemini_api_key_masked}`
    : "AIza...";
  $("#set-gemini-model").value = s.gemini_model || "gemini-2.5-flash";

  $("#set-llm-base").value = s.llm_base_url || "https://openrouter.ai/api/v1";
  $("#set-llm-key").value = "";
  $("#set-llm-key").placeholder = s.llm_api_key_set
    ? `Сохранён: ${s.llm_api_key_masked}`
    : "sk-... (не нужен для LM Studio)";
  $("#set-llm-model").value = s.llm_model || "google/gemini-2.0-flash-exp:free";

  $("#set-ollama-url").value = s.ollama_url || "http://127.0.0.1:11434";
  $("#set-ollama-model").value = s.ollama_model || "qwen2.5:7b";

  $("#set-scan-interval").value = s.scan_interval_hours ?? 24;
  $("#set-tg-chat").value = s.telegram_chat_id || "";
  $("#set-tg-token").value = "";
  $("#set-tg-token").placeholder = s.telegram_bot_token_set
    ? `Сохранён: ${s.telegram_bot_token_masked}`
    : "123456:ABC... (от @BotFather)";
  $("#set-user-hardware").value = s.user_hardware || "";

  switchProviderTab(s.llm_provider || "gemini");
  $("#modal-settings").classList.remove("hidden");
}

async function saveSettings(e) {
  e.preventDefault();
  const payload = {
    llm_provider: state.activeProvider,
    gemini_model: $("#set-gemini-model").value.trim(),
    llm_base_url: $("#set-llm-base").value.trim(),
    llm_model: $("#set-llm-model").value.trim(),
    ollama_url: $("#set-ollama-url").value.trim(),
    ollama_model: $("#set-ollama-model").value.trim(),
    scan_interval_hours: Number($("#set-scan-interval").value || 0),
    telegram_chat_id: $("#set-tg-chat").value.trim(),
    user_hardware: $("#set-user-hardware").value.trim(),
  };
  if ($("#set-tg-token").value.trim()) {
    payload.telegram_bot_token = $("#set-tg-token").value.trim();
  }
  if ($("#set-github-token").value.trim()) {
    payload.github_token = $("#set-github-token").value.trim();
  }
  if ($("#set-gemini-key").value.trim()) {
    payload.gemini_api_key = $("#set-gemini-key").value.trim();
  }
  if ($("#set-llm-key").value.trim()) {
    payload.llm_api_key = $("#set-llm-key").value.trim();
  }

  await api("/api/settings", {
    method: "POST",
    body: JSON.stringify(payload),
  });
  $("#modal-settings").classList.add("hidden");
  showToast("Настройки сохранены в .env");
  await loadStats();
}

/* Topic Modal */
function openTopicModal(topic = null) {
  $("#topic-modal-title").textContent = topic ? "Редактировать рубрику" : "Новая рубрика";
  $("#topic-slug").value = topic ? topic.slug : "";
  $("#topic-icon").value = topic ? topic.icon : "📡";
  $("#topic-name").value = topic ? topic.name : "";
  $("#topic-desc").value = topic ? topic.description : "";
  $("#topic-keywords").value = topic ? (topic.keywords || []).join(", ") : "";
  $("#topic-lang").value = topic ? topic.language : "";
  $("#topic-min-stars").value = topic ? topic.min_stars : 30;
  $("#topic-max-stars").value = topic ? topic.max_stars : 20000;
  $("#topic-days").value = topic ? topic.days_back : 120;
  $("#btn-delete-topic").classList.toggle("hidden", !topic);
  $("#modal-topic").classList.remove("hidden");
}

async function saveTopic(e) {
  e.preventDefault();
  const keywords = $("#topic-keywords")
    .value.split(",")
    .map((k) => k.trim())
    .filter(Boolean);
  if (!keywords.length) {
    showToast("Добавьте хотя бы одно ключевое слово");
    return;
  }
  const payload = {
    slug: $("#topic-slug").value.trim(),
    icon: $("#topic-icon").value.trim() || "📡",
    name: $("#topic-name").value.trim(),
    description: $("#topic-desc").value.trim(),
    keywords,
    language: $("#topic-lang").value.trim(),
    min_stars: Number($("#topic-min-stars").value) || 30,
    max_stars: Number($("#topic-max-stars").value) || 20000,
    days_back: Number($("#topic-days").value) || 120,
  };
  await api("/api/topics", {
    method: "POST",
    body: JSON.stringify(payload),
  });
  $("#modal-topic").classList.add("hidden");
  showToast("Рубрика сохранена");
  await loadTopics();
  updateNavSelection();
}

function bindEvents() {
  $$(".sidebar [data-view]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.view = btn.dataset.view;
      state.topicSlug = null;
      updateNavSelection();
      loadRepos();
    });
  });

  $$(".lens-tab").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.lens = btn.dataset.lens;
      $$(".lens-tab").forEach((x) => x.classList.toggle("active", x === btn));
      loadRepos();
    });
  });

  let searchTimer = null;
  $("#search-input").addEventListener("input", (e) => {
    state.search = e.target.value;
    clearTimeout(searchTimer);
    searchTimer = setTimeout(loadRepos, 220);
  });

  $("#sort-select").addEventListener("change", (e) => {
    state.sort = e.target.value;
    loadRepos();
  });

  const trSelect = $("#translate-lang");
  trSelect.value = state.translateLang;
  trSelect.addEventListener("change", (e) => {
    state.translateLang = e.target.value;
    localStorage.setItem("huginn_translate_lang", state.translateLang);
    state.showOriginalIds.clear();
    renderFeed();
  });

  $("#btn-translate-feed").addEventListener("click", runTranslateFeed);
  $("#btn-briefing").addEventListener("click", () => runBriefing(false));
  $("#btn-enrich-feed").addEventListener("click", runEnrichFeed);
  $("#btn-send-tg").addEventListener("click", runSendTelegram);
  $("#btn-compare-open").addEventListener("click", () => openCompareModal(false));
  $("#btn-compare-ai").addEventListener("click", () => openCompareModal(true));
  $("#btn-compare-clear").addEventListener("click", () => {
    state.compareIds.clear();
    updateCompareBar();
    renderFeed();
  });

  $$(".view-btn").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.display === state.displayMode);
    btn.addEventListener("click", () => {
      state.displayMode = btn.dataset.display;
      localStorage.setItem("huginn_display_mode", state.displayMode);
      $$(".view-btn").forEach((b) => b.classList.toggle("active", b === btn));
      renderFeed();
    });
  });

  $("#btn-scan").addEventListener("click", runScan);
  $("#btn-batch-ai").addEventListener("click", runBatchSummarize);
  $("#btn-open-settings").addEventListener("click", openSettingsModal);
  $("#btn-add-topic").addEventListener("click", () => openTopicModal(null));

  $$("[data-close]").forEach((btn) => {
    btn.addEventListener("click", () => {
      $(`#${btn.dataset.close}`).classList.add("hidden");
    });
  });

  $$("#provider-tabs .provider-tab").forEach((btn) => {
    btn.addEventListener("click", () => switchProviderTab(btn.dataset.provider));
  });

  $$("[data-preset]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const p = btn.dataset.preset;
      if (p === "openrouter") {
        $("#set-llm-base").value = "https://openrouter.ai/api/v1";
        $("#set-llm-model").value = "google/gemini-2.0-flash-exp:free";
      } else if (p === "groq") {
        $("#set-llm-base").value = "https://api.groq.com/openai/v1";
        $("#set-llm-model").value = "llama-3.3-70b-versatile";
      } else if (p === "lmstudio") {
        $("#set-llm-base").value = "http://127.0.0.1:1234/v1";
        $("#set-llm-model").value = "local-model";
      }
      showToast("Пресет применён");
    });
  });

  $("#btn-detect-ollama").addEventListener("click", async () => {
    const res = await api("/api/ollama/models");
    const dl = $("#ollama-models-datalist");
    dl.innerHTML = (res.models || []).map((m) => `<option value="${escapeHtml(m)}"></option>`).join("");
    if (res.models && res.models.length) {
      $("#set-ollama-model").value = res.models[0];
      $("#ollama-detect-hint").textContent = `Найдено моделей в Ollama: ${res.models.join(", ")}`;
    } else {
      $("#ollama-detect-hint").textContent = `Ollama на ${res.ollama_url} не ответила или нет скачанных моделей.`;
    }
  });

  $("#btn-check-gh").addEventListener("click", async () => {
    const res = await api("/api/github/rate-limit");
    if (res.ok) {
      $("#gh-quota-info").textContent = ` | Остаток: Core ${res.core_remaining}/${res.core_limit}, Search ${res.search_remaining}/${res.search_limit}`;
    } else {
      $("#gh-quota-info").textContent = " | Не удалось проверить лимит";
    }
  });

  $("#settings-form").addEventListener("submit", saveSettings);
  $("#topic-form").addEventListener("submit", saveTopic);

  $("#btn-delete-topic").addEventListener("click", async () => {
    const slug = $("#topic-slug").value;
    if (!slug) return;
    await api(`/api/topics/${encodeURIComponent(slug)}`, { method: "DELETE" });
    $("#modal-topic").classList.add("hidden");
    if (state.topicSlug === slug) {
      state.view = "all";
      state.topicSlug = null;
    }
    showToast("Рубрика удалена");
    await Promise.all([loadTopics(), loadRepos()]);
    updateNavSelection();
  });
}

async function init() {
  bindEvents();
  await Promise.all([loadStats(), loadTopics()]);
  updateNavSelection();
  await loadRepos();
}

init().catch((err) => showBanner(err.message, true));
