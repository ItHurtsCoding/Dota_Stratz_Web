// Dota 2 Meta & Team Tracker — Web SPA (Zero-Build ES Module)

const ROLE_META = {
  1: { name: "Carry", posId: "POSITION_1", accent: "#60a5fa" },
  2: { name: "Mid", posId: "POSITION_2", accent: "#38bdf8" },
  3: { name: "Offlane", posId: "POSITION_3", accent: "#f59e0b" },
  4: { name: "Soft Support", posId: "POSITION_4", accent: "#f472b6" },
  5: { name: "Hard Support", posId: "POSITION_5", accent: "#34d399" },
};

const LANE_SHORT = { STOMP: "В+", WIN: "В", TIE: "Н", LOSS: "П", STOMPED: "П-", UNKNOWN: "—" };
const LANE_RU = { STOMP: "Разгром (мы)", WIN: "Победа", TIE: "Ничья", LOSS: "Поражение", STOMPED: "Разгром (враг)", UNKNOWN: "Нет данных" };

const state = {
  bootstrap: null,
  heroesById: new Map(),
  activeTab: "navigator",
  navigatorActiveIdx: 0,
  gameMode: "ALL_PICK_RANKED",
  overviewFormMode: "ranked", // "ranked" | "other" | "all"
  overviewRankTier: "IMMORTAL", // "IMMORTAL" | "DIVINE" | "OTHER"
  // Meta filters
  metaBracket: "ALL",
  metaPosition: "ALL",
  metaView: "tierlist",
  metaSearch: "",
  // Team state
  teamSelectedSid: 0,
  teamPreviewHeroId: 0,
  teamSearch: "",
  teamBracket: "AUTO", // "AUTO" (ранг игрока) | "IMMORTAL" | "DIVINE" | "ANCIENT" | "LEGEND" | "OTHER" | "ALL"
  // Profile state (by SteamID64)
  profileSteamId: (() => { try { return localStorage.getItem("dota_profile_sid") || ""; } catch { return ""; } })(),
  profileHistory: (() => { try { return JSON.parse(localStorage.getItem("dota_profile_history") || "[]"); } catch { return []; } })(),
  profileChartMetric: "rolling_wr", // "rolling_wr" | "imp" | "gpm"
  profileData: null,
  // Matches state
  matchesSubview: "list", // "list" | "analytics"
  matchChartMode: "nw",   // "nw" | "wr" | "kills"
  matchesScope: "ALL",
  matchesSteamId: 0,
  matchesMode: "ALL_PICK_RANKED",
  matchesLimit: 2000,
  matchesSelectedId: 0,
  matchesSelectedPlayerSid: 0,
  matchesImportPreset: "500:1:2",
  // Draft Simulator state
  draftAllies: { 1: 0, 2: 0, 3: 0, 4: 0, 5: 0 },
  draftEnemies: [0, 0, 0, 0, 0],
  draftRandomMode: "best_mixed",
  draftRecSlot: 0,
  draftRecData: null,
  draftRecWizard: false,
  draftSearch: "",
  draftSearchTarget: "", // "" (auto) | "ally:1".."ally:5" | "enemy:0".."enemy:4"
  // Universal Sorting State across all tables & grids
  sort: {
    overviewMeta: { key: "rating", dir: "desc" },
    meta: { key: "sort_score", dir: "desc" },
    teamPool: { key: "score", dir: "desc" },
    matchesList: { key: "date", dir: "desc" },
    scoreboard: { key: "networth", dir: "desc" },
    topHeroes: { key: "games", dir: "desc" },
    playerProfiles: { key: "matches", dir: "desc" },
    factors: { key: "confidence", dir: "desc" },
    profileHeroes: { key: "match_count", dir: "desc" },
  },
};

function sortList(list, spec, getters) {
  const getter = getters[spec.key];
  if (!getter) return [...list];
  const mul = spec.dir === "asc" ? 1 : -1;
  return [...list].sort((a, b) => {
    const va = getter(a);
    const vb = getter(b);
    const aNull = va === null || va === undefined || Number.isNaN(va);
    const bNull = vb === null || vb === undefined || Number.isNaN(vb);
    if (aNull && bNull) return 0;
    if (aNull) return 1;
    if (bNull) return -1;
    if (typeof va === "string" || typeof vb === "string") {
      return String(va).localeCompare(String(vb), "ru") * mul;
    }
    return (Number(va) - Number(vb)) * mul;
  });
}

function toggleSort(tableKey, colKey, defaultDir = "desc") {
  const spec = state.sort[tableKey];
  if (!spec) return;
  if (spec.key === colKey) {
    spec.dir = spec.dir === "desc" ? "asc" : "desc";
  } else {
    spec.key = colKey;
    spec.dir = defaultDir;
  }
}

function sortTh(tableKey, colKey, label, defaultDir = "desc") {
  const spec = state.sort[tableKey] || {};
  const active = spec.key === colKey;
  const arrow = active ? (spec.dir === "desc" ? "↓" : "↑") : "↕";
  return `<th class="sortable-th ${active ? "sort-active" : ""}" data-sort-table="${tableKey}" data-sort-key="${colKey}" data-sort-def="${defaultDir}" title="Сортировать по: ${esc(label)}">${label}<span class="sort-arrow">${arrow}</span></th>`;
}

function wireSortHeaders(root, tableKey, onSorted) {
  root.querySelectorAll(`th[data-sort-table="${tableKey}"]`).forEach((th) => {
    th.addEventListener("click", () => {
      toggleSort(tableKey, th.dataset.sortKey, th.dataset.sortDef || "desc");
      onSorted();
    });
  });
}

// ------------------------------------------------------------------
// Utilities
// ------------------------------------------------------------------
function esc(val) {
  return String(val ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function fmtDur(sec) {
  const s = Math.max(0, Number(sec || 0));
  const m = Math.floor(s / 60);
  const r = s % 60;
  return `${m}:${String(r).padStart(2, "0")}`;
}

function fmtNum(n) {
  return Number(n || 0).toLocaleString("ru-RU");
}

function fmtDate(ts) {
  const sec = Number(ts || 0);
  if (!sec) return "—";
  const d = new Date(sec * 1000);
  if (Number.isNaN(d.getTime())) return "—";
  return d.toLocaleDateString("ru-RU", { day: "2-digit", month: "2-digit", year: "2-digit" });
}

function wrColor(wr) {
  if (wr >= 52) return { bar: "#2ea043", txt: "#56e37a" };
  if (wr <= 47.5) return { bar: "#d9534f", txt: "#ff7b7b" };
  return { bar: "#4d79a8", txt: "#e6edf3" };
}

function renderWrBar(wr, showDecimal = true) {
  if (wr === null || wr === undefined) return `<span class="text-muted">—</span>`;
  const val = Number(wr);
  const ratio = Math.max(6, Math.min(100, ((val - 35) / 30) * 100));
  const c = wrColor(val);
  return `
    <div class="wr-bar-cell">
      <div class="wr-bar-val" style="color:${c.txt}">${showDecimal ? val.toFixed(1) : Math.round(val)}%</div>
      <div class="wr-bar-track"><div class="wr-bar-fill" style="width:${ratio}%;background:${c.bar}"></div></div>
    </div>`;
}

function toast(msg, kind = "ok") {
  const host = document.getElementById("toast-container");
  const el = document.createElement("div");
  el.className = `toast ${kind}`;
  el.textContent = msg;
  host.appendChild(el);
  setTimeout(() => el.remove(), 4200);
}

function getAdminToken() {
  try { return localStorage.getItem("dota_admin_token") || ""; } catch { return ""; }
}

function setAdminToken(tok) {
  try {
    if (tok) localStorage.setItem("dota_admin_token", tok);
    else localStorage.removeItem("dota_admin_token");
  } catch {}
}

function isAdminMode() {
  const a = state.bootstrap?.auth;
  return !a?.admin_required || !!a?.is_admin;
}

async function api(url, opts = {}) {
  const headers = { "Content-Type": "application/json", ...(opts.headers || {}) };
  const adminTok = getAdminToken();
  if (adminTok) headers["X-Admin-Token"] = adminTok;
  const res = await fetch(url, { ...opts, headers });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || data.message || `HTTP ${res.status}`);
  return data;
}

function openModal(title, html) {
  document.getElementById("modal-title").textContent = title;
  document.getElementById("modal-body").innerHTML = html;
  document.getElementById("modal-backdrop").classList.remove("hidden");
}

function closeModal() {
  document.getElementById("modal-backdrop").classList.add("hidden");
}

function heroOptionsHtml(selectedId, placeholder = "— Выберите героя —") {
  const heroes = state.bootstrap?.heroes || [];
  let html = `<option value="0">${esc(placeholder)}</option>`;
  for (const h of heroes) {
    html += `<option value="${h.hero_id}" ${h.hero_id === Number(selectedId) ? "selected" : ""}>${esc(h.label)}</option>`;
  }
  return html;
}

// ------------------------------------------------------------------
// Bootstrap & Navigation
// ------------------------------------------------------------------
async function init() {
  const boot = await api("/api/bootstrap");
  state.bootstrap = boot;
  state.heroesById = new Map(boot.heroes.map((h) => [h.hero_id, h]));
  state.gameMode = boot.selected_game_mode || "ALL_PICK_RANKED";
  state.matchesMode = state.gameMode;

  const localTheme = (() => { try { return localStorage.getItem("dota_theme"); } catch { return null; } })();
  const localFont = (() => { try { return localStorage.getItem("dota_font"); } catch { return null; } })();
  document.documentElement.dataset.theme = localTheme || boot.theme || "dark";
  document.documentElement.dataset.font = localFont || boot.font_preset || "onest";
  document.getElementById("sidebar-version").textContent = `v${boot.version} Web · STRATZ & Valve`;
  document.getElementById("topbar-sync-meta").textContent = boot.last_sync_meta ? `Обновлено ${boot.last_sync_meta}` : "";
  document.getElementById("token-banner").classList.toggle("hidden", !!boot.has_token);
  document.getElementById("global-refresh-btn")?.classList.toggle("hidden", !isAdminMode());

  const modeSel = document.getElementById("global-mode-select");
  modeSel.innerHTML = boot.game_modes
    .map((m) => `<option value="${esc(m.code)}" ${m.code === state.gameMode ? "selected" : ""}>${esc(m.label)}</option>`)
    .join("");
  modeSel.addEventListener("change", () => {
    state.gameMode = modeSel.value;
    state.matchesMode = modeSel.value;
    renderActiveTab();
  });

  document.querySelectorAll(".nav-btn, .mnav-btn").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });
  document.getElementById("brand-home-btn")?.addEventListener("click", () => switchTab("navigator"));

  document.getElementById("banner-open-settings").addEventListener("click", () => switchTab("settings"));
  document.getElementById("modal-close-btn").addEventListener("click", closeModal);
  document.getElementById("modal-backdrop").addEventListener("click", (e) => {
    if (e.target.id === "modal-backdrop") closeModal();
  });

  document.getElementById("global-refresh-btn").addEventListener("click", async () => {
    const btn = document.getElementById("global-refresh-btn");
    btn.disabled = true;
    btn.textContent = "Обновление...";
    try {
      const rep = await api(`/api/sync/all?game_mode=${encodeURIComponent(state.gameMode)}`, { method: "POST" });
      toast(rep.message || "Данные обновлены!", rep.ok ? "ok" : "err");
      await refreshBootstrap();
      await renderActiveTab();
    } catch (e) {
      toast(e.message, "err");
    } finally {
      btn.disabled = false;
      btn.textContent = "Обновить";
    }
  });

  await renderActiveTab();
}

async function refreshBootstrap() {
  const boot = await api("/api/bootstrap");
  state.bootstrap = boot;
  state.heroesById = new Map(boot.heroes.map((h) => [h.hero_id, h]));
  document.getElementById("token-banner").classList.toggle("hidden", !!boot.has_token);
  document.getElementById("topbar-sync-meta").textContent = boot.last_sync_meta ? `Обновлено ${boot.last_sync_meta}` : "";
  document.getElementById("global-refresh-btn")?.classList.toggle("hidden", !isAdminMode());
}

function switchTab(tab) {
  state.activeTab = tab;
  document.querySelectorAll(".nav-btn, .mnav-btn").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
  window.scrollTo({ top: 0, behavior: "instant" });
  renderActiveTab();
}

async function renderActiveTab() {
  const view = document.getElementById("main-view");
  view.innerHTML = `<div class="loading-state">Загрузка...</div>`;
  try {
    if (state.activeTab === "overview") await renderOverview(view);
    else if (state.activeTab === "meta") await renderMeta(view);
    else if (state.activeTab === "team") await renderTeam(view);
    else if (state.activeTab === "matches") await renderMatches(view);
    else if (state.activeTab === "draft") await renderDraft(view);
    else if (state.activeTab === "profile") await renderProfile(view);
    else if (state.activeTab === "navigator") renderNavigator(view);
    else if (state.activeTab === "settings") await renderSettings(view);
  } catch (err) {
    view.innerHTML = `<div class="card text-red">Ошибка загрузки: ${esc(err.message)}</div>`;
  }
}

// ------------------------------------------------------------------
// 1. OVERVIEW
// ------------------------------------------------------------------
async function renderOverview(view) {
  const rankTier = state.overviewRankTier || "IMMORTAL";
  const OV_RANK_META = {
    IMMORTAL: { short: "Immortal", sectionTitle: "Immortal 7k+ Мета по 5 позициям", sub: "Immortal-меты", btn: "Обновить 7k+ мету" },
    DIVINE: { short: "Divine", sectionTitle: "Divine Мета по 5 позициям", sub: "Divine-меты", btn: "Обновить Divine мету" },
    OTHER: { short: "Все остальные", sectionTitle: "Мета по 5 позициям (Все остальные ранги)", sub: "меты (Herald–Ancient)", btn: "Обновить мету" },
  };
  const rm = OV_RANK_META[rankTier] || OV_RANK_META.IMMORTAL;
  const data = await api(`/api/overview?game_mode=${encodeURIComponent(state.gameMode)}&rank_tier=${encodeURIComponent(rankTier)}`);
  const st = data.stack_stats || {};
  const lm = data.last_5stack;
  const ar = data.avg_rank;
  const formAll = data.team_form || {};
  const activeForm = formAll[state.overviewFormMode] || formAll.ranked || formAll;
  const sc = data.slice_cache || {};

  const ovGetters = {
    rating: (e) => e.rating,
    win_rate: (e) => e.win_rate,
    match_count: (e) => e.match_count,
  };
  const roleCols = [1, 2, 3, 4, 5].map((slot) => {
    const r = ROLE_META[slot];
    const items = sortList(data.role_meta[r.posId] || [], state.sort.overviewMeta, ovGetters);
    return `
      <div class="card" style="padding:12px;">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;">
          <span class="fw-800" style="color:${r.accent};font-size:13px;">${r.name}</span>
          <span class="muted-label">POS ${slot}</span>
        </div>
        <div style="display:flex;flex-direction:column;gap:7px;">
          ${items.length ? items.map((h) => `
            <div class="chip" style="padding:7px 9px;cursor:pointer;" data-open-hero="${h.hero_id}" data-open-pos="${r.posId}">
              <div style="display:flex;align-items:center;justify-content:space-between;gap:6px;">
                <div class="hero-cell" style="font-size:12px;">
                  <img class="hero-icon" src="${esc(h.icon)}" alt="" />
                  <span>${esc(h.hero_name)}</span>
                </div>
                <div style="display:flex;align-items:center;gap:5px;">
                  <span class="fw-700" style="color:${wrColor(h.win_rate).txt};font-size:11.5px;">${h.win_rate.toFixed(1)}%</span>
                  <span class="badge tier-${esc(h.tier)}">${esc(h.tier)}</span>
                </div>
              </div>
              ${h.build_items?.length ? `
                <div style="display:flex;gap:4px;margin-top:6px;">
                  ${h.build_items.map((bi) => `<img class="item-icon" src="${esc(bi.icon)}" title="${esc(bi.item_name)} (~${bi.avg_minute}м)" alt="" />`).join("")}
                </div>` : ""}
            </div>
          `).join("") : `<div class="muted-label">Нет данных — нажмите «${esc(rm.btn)}»</div>`}
        </div>
      </div>`;
  }).join("");

  view.innerHTML = `
    <div class="page-header">
      <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;">
        <div class="section-title">Обзор команды и меты</div>
        ${sc.is_refreshing ? `<span class="badge" style="background:#142d3b;color:#58c4dc;">Обновляем...</span>` : ""}
      </div>
      <div class="toolbar-row">
        <button id="ov-sync-meta" class="btn btn-cyan">${esc(rm.btn)}</button>
        <button id="ov-open-draft" class="btn btn-primary">Открыть Draft Simulator 9000</button>
      </div>
    </div>

    <div class="grid-5">
      <div class="card">
        <div class="kpi-title">Актуальный патч</div>
        <div class="kpi-value">${esc(data.patch.version)}</div>
        <div class="kpi-sub">Героев в базе: ${data.patch.heroes_count}</div>
      </div>
      <div class="card" style="cursor:pointer;" id="ov-stack-wr-card" title="Открыть командную аналитику и ошибки">
        <div class="kpi-title">Винрейт 5-стака</div>
        <div class="kpi-value" style="color:${st.five_matches ? wrColor(st.five_wr).txt : "var(--text-strong)"}">${st.five_matches ? `${st.five_wr.toFixed(1)}% WR` : (st.total_matches ? `${st.total_wr.toFixed(1)}% WR` : "—")}</div>
        <div class="kpi-sub">${st.five_matches ? `${st.five_wins}В – ${st.five_losses}П (${st.five_matches} игр)${st.party_matches ? ` · Пати 2–4: ${st.party_wr.toFixed(0)}%` : ""}` : (st.total_matches ? `Всего матчей в БД: ${st.total_matches}` : "Загрузите матчи команды")}</div>
      </div>
      <div class="card" style="cursor:pointer;" id="ov-last-match-card">
        <div class="kpi-title">Последний матч 5-стака</div>
        <div class="kpi-value ${lm ? (lm.is_victory ? "text-green" : "text-red") : ""}">${lm ? `${lm.is_victory ? "Победа" : "Поражение"} · ${fmtDur(lm.duration_seconds)}` : "Нет 5-стака"}</div>
        <div class="kpi-sub">${lm ? `${esc(lm.verdict_tag)} · IMP ${lm.avg_imp >= 0 ? "+" : ""}${lm.avg_imp}` : "Загрузите матчи команды"}</div>
      </div>
      <div class="card">
        <div class="kpi-title">Средний рейтинг команды</div>
        <div class="kpi-value text-cyan">${esc(ar.medal)}</div>
        <div class="kpi-sub">${ar.mmr ? `~${fmtNum(ar.mmr)} MMR${ar.spread ? ` · ${esc(ar.spread)}` : ""}` : "Обновите команду"}</div>
      </div>
      <div class="card">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:4px;margin-bottom:4px;">
          <div class="kpi-title" style="margin:0;">Форма команды (10 игр)</div>
          <div class="pill-group" style="padding:1px;">
            <button type="button" class="pill-btn ${state.overviewFormMode === "ranked" ? "active" : ""}" data-form-mode="ranked" style="padding:2px 6px;font-size:10px;" title="Ranked All Pick (командные матчи)">Ranked</button>
            <button type="button" class="pill-btn ${state.overviewFormMode === "other" ? "active" : ""}" data-form-mode="other" style="padding:2px 6px;font-size:10px;" title="Остальные режимы (Unranked / Turbo / SD)">Другие</button>
            <button type="button" class="pill-btn ${state.overviewFormMode === "all" ? "active" : ""}" data-form-mode="all" style="padding:2px 6px;font-size:10px;" title="Все командные матчи">Все</button>
          </div>
        </div>
        <div class="kpi-value" style="color:${activeForm.recent_matches ? wrColor(activeForm.recent_wr).txt : "var(--text-muted)"}">${activeForm.recent_matches ? `${activeForm.recent_wr.toFixed(0)}% WR` : "—"}</div>
        <div class="kpi-sub">
          ${activeForm.recent_matches
            ? `<span style="margin-right:6px;">${activeForm.recent_wins}В–${activeForm.recent_losses ?? (activeForm.recent_matches - activeForm.recent_wins)}П</span>` + activeForm.streak.map((x) => `<span style="color:${x === "W" ? "#56e37a" : "#ff7b7b"};font-weight:800;margin-right:3px;">${x}</span>`).join("")
            : "Нет командных матчей в этом режиме"}
        </div>
      </div>
    </div>

    <div class="page-header" style="margin-top:4px;gap:10px;flex-wrap:wrap;">
      <div class="section-title">${esc(rm.sectionTitle)}</div>
      <div class="toolbar-row" style="gap:10px;align-items:center;flex-wrap:wrap;">
        <div class="pill-group" role="group" aria-label="Ранг меты">
          <button type="button" class="pill-btn ${rankTier === "IMMORTAL" ? "active" : ""}" data-ov-rank="IMMORTAL">Immortal</button>
          <button type="button" class="pill-btn ${rankTier === "DIVINE" ? "active" : ""}" data-ov-rank="DIVINE">Divine</button>
          <button type="button" class="pill-btn ${rankTier === "OTHER" ? "active" : ""}" data-ov-rank="OTHER">Все остальные</button>
        </div>
        <div class="filter-field">
          <label class="muted-label" for="ov-meta-sort">Сортировка:</label>
          <select id="ov-meta-sort" class="select-input">
            <option value="rating" ${state.sort.overviewMeta.key === "rating" ? "selected" : ""}>По рейтингу (тир)</option>
            <option value="win_rate" ${state.sort.overviewMeta.key === "win_rate" ? "selected" : ""}>По винрейту ↓</option>
            <option value="match_count" ${state.sort.overviewMeta.key === "match_count" ? "selected" : ""}>По матчам ↓</option>
          </select>
        </div>
      </div>
    </div>
    <div id="ov-role-meta-grid" class="grid-5">${roleCols}</div>

    <div class="card">
      <div class="page-header" style="margin-bottom:10px;">
        <div class="section-title">Состав команды</div>
        <button id="ov-manage-roster" class="btn btn-sm">Управление составом</button>
      </div>
      <div class="grid-5">
        ${data.team_summaries.map((s) => `
          <div class="chip" style="display:flex;align-items:center;gap:10px;cursor:pointer;" data-goto-team="${s.steam_account_id}">
            ${s.avatar ? `<img class="avatar-img" src="${esc(s.avatar)}" alt="" />` : `<div class="avatar-img"></div>`}
            <div style="min-width:0;">
              <div class="pos-badge" style="display:inline-block;margin-bottom:3px;">POS ${s.slot} · ${esc(s.role)}</div>
              <div class="fw-700">${esc(s.custom_name)}</div>
              <div class="muted-label">${esc(s.rank)} · WR ${s.win_rate.toFixed(1)}%</div>
            </div>
          </div>
        `).join("")}
      </div>
    </div>
  `;

  view.querySelector("#ov-open-draft")?.addEventListener("click", () => switchTab("draft"));
  view.querySelector("#ov-meta-sort")?.addEventListener("change", (e) => {
    state.sort.overviewMeta = { key: e.target.value, dir: "desc" };
    renderOverview(view);
  });
  view.querySelectorAll("[data-ov-rank]").forEach((b) => {
    b.addEventListener("click", async () => {
      const nextTier = b.dataset.ovRank;
      if (!nextTier || nextTier === state.overviewRankTier) return;
      state.overviewRankTier = nextTier;
      view.querySelectorAll("[data-ov-rank]").forEach((btn) => btn.classList.toggle("active", btn === b));
      const grid = view.querySelector("#ov-role-meta-grid");
      if (grid) { grid.style.opacity = "0.55"; grid.style.pointerEvents = "none"; }
      await renderOverview(view);
    });
  });
  view.querySelector("#ov-manage-roster")?.addEventListener("click", () => openRosterModal());
  view.querySelector("#ov-stack-wr-card")?.addEventListener("click", () => {
    state.matchesSubview = "analytics";
    state.matchesMode = state.gameMode;
    if (st.five_matches) state.matchesScope = "STACK5";
    switchTab("matches");
  });
  view.querySelector("#ov-last-match-card")?.addEventListener("click", () => {
    if (lm) { state.matchesSelectedId = lm.match_id; state.matchesMode = state.gameMode; state.matchesSubview = "list"; switchTab("matches"); }
  });
  view.querySelector("#ov-sync-meta")?.addEventListener("click", async (e) => {
    e.target.disabled = true;
    try {
      const rep = await api(`/api/sync/overview-meta?game_mode=${encodeURIComponent(state.gameMode)}&rank_tier=${encodeURIComponent(state.overviewRankTier)}`, { method: "POST" });
      toast(rep.message, rep.ok ? "ok" : "err");
      await renderOverview(view);
    } catch (err) { toast(err.message, "err"); }
  });
  view.querySelectorAll("[data-form-mode]").forEach((b) => {
    b.addEventListener("click", (e) => {
      e.stopPropagation();
      state.overviewFormMode = b.dataset.formMode;
      renderOverview(view);
    });
  });
  view.querySelectorAll("[data-open-hero]").forEach((el) => {
    el.addEventListener("click", () => openHeroBuildsModal(Number(el.dataset.openHero), el.dataset.openPos || "AUTO", state.overviewRankTier));
  });
  view.querySelectorAll("[data-goto-team]").forEach((el) => {
    el.addEventListener("click", () => { state.teamSelectedSid = Number(el.dataset.gotoTeam); switchTab("team"); });
  });
  if (sc.is_refreshing) {
    setTimeout(() => { if (state.activeTab === "overview") renderOverview(view); }, 4500);
  }
}

// ------------------------------------------------------------------
// 2. META & ITEM BUILDS
// ------------------------------------------------------------------
async function renderMeta(view) {
  const data = await api(`/api/meta?game_mode=${encodeURIComponent(state.gameMode)}&bracket=${encodeURIComponent(state.metaBracket)}&position=${encodeURIComponent(state.metaPosition)}`);
  const q = state.metaSearch.trim().toLowerCase();
  const metaGetters = {
    sort_score: (r) => r.sort_score,
    hero_name: (r) => r.hero_name,
    win_rate: (r) => r.win_rate,
    win_rate_delta: (r) => r.win_rate_delta,
    pick_rate: (r) => r.pick_rate,
    match_count: (r) => r.match_count,
  };
  const filtered = sortList(
    data.rows.filter((r) => !q || r.hero_name.toLowerCase().includes(q)),
    state.sort.meta,
    metaGetters
  );

  let contentHtml = "";
  if (state.metaView === "tierlist") {
    const tiers = ["S", "A", "B", "C", "D"];
    const tColors = { S: ["#f0b429", "#0f141b"], A: ["#2ea043", "#fff"], B: ["#388bfd", "#fff"], C: ["#4b5b70", "#fff"], D: ["#c94a38", "#fff"] };
    contentHtml = `<div style="display:flex;flex-direction:column;gap:9px;">
      ${tiers.map((t) => {
        const list = filtered.filter((r) => r.tier === t);
        if (!list.length) return "";
        const [bg, fg] = tColors[t];
        return `
          <div class="tier-row">
            <div class="tier-row-label" style="background:${bg};color:${fg};">${t}</div>
            <div class="tier-row-heroes">
              ${list.map((r) => `
                <div class="hero-tile" data-open-hero="${r.hero_id}" title="${esc(r.hero_name)} · WR ${r.win_rate.toFixed(1)}% · ${fmtNum(r.match_count)} игр">
                  <img class="hero-icon" src="${esc(r.icon)}" alt="" />
                  <div>
                    <div class="fw-700" style="font-size:12px;">${esc(r.hero_name)}</div>
                    <div style="font-size:11px;color:${wrColor(r.win_rate).txt};font-weight:700;">${r.win_rate.toFixed(1)}%</div>
                  </div>
                </div>
              `).join("")}
            </div>
          </div>`;
      }).join("")}
    </div>`;
  } else {
    contentHtml = `
      <div class="data-table-wrap">
        <table class="data-table">
          <thead>
            <tr>
              ${sortTh("meta", "sort_score", "Тир")}
              ${sortTh("meta", "hero_name", "Герой", "asc")}
              ${sortTh("meta", "win_rate", "Винрейт")}
              ${sortTh("meta", "win_rate_delta", "Тренд 3д")}
              ${sortTh("meta", "pick_rate", "Пикрейт")}
              ${sortTh("meta", "match_count", "Матчи")}
            </tr>
          </thead>
          <tbody>
            ${filtered.map((r) => `
              <tr data-open-hero="${r.hero_id}">
                <td>${r.tier ? `<span class="badge tier-${esc(r.tier)}">${esc(r.tier)}</span>` : `<span class="text-muted">—</span>`}</td>
                <td><div class="hero-cell"><img class="hero-icon" src="${esc(r.icon)}" alt="" /><span>${esc(r.hero_name)}</span></div></td>
                <td>${renderWrBar(r.win_rate)}</td>
                <td class="fw-700 ${r.win_rate_delta >= 0.4 ? "text-green" : r.win_rate_delta <= -0.4 ? "text-red" : "text-muted"}">${r.win_rate_delta >= 0 ? "+" : ""}${r.win_rate_delta.toFixed(1)}%</td>
                <td>${r.pick_rate.toFixed(1)}%</td>
                <td class="text-muted">${fmtNum(r.match_count)}</td>
              </tr>
            `).join("")}
          </tbody>
        </table>
      </div>`;
  }

  const metaSortVal = `${state.sort.meta.key}:${state.sort.meta.dir}`;
  const msc = data.slice_cache || {};
  view.innerHTML = `
    <div class="page-header">
      <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;">
        <div class="section-title">Мета и билды (${filtered.length} героев)</div>
        ${msc.is_refreshing ? `<span class="badge" style="background:#142d3b;color:#58c4dc;">Обновляем...</span>` : ""}
      </div>
      <div class="toolbar-row">
        <div class="pill-group">
          <button class="pill-btn ${state.metaView === "tierlist" ? "active" : ""}" data-mview="tierlist">Тирлист</button>
          <button class="pill-btn ${state.metaView === "table" ? "active" : ""}" data-mview="table">Таблица</button>
        </div>
        <button id="meta-sync-slice" class="btn btn-primary">Обновить срез</button>
      </div>
    </div>

    <div class="card toolbar-row">
      <div class="pill-group">
        ${state.bootstrap.positions.map((p) => `<button class="pill-btn ${state.metaPosition === p.code ? "active" : ""}" data-mpos="${esc(p.code)}">${esc(p.label)}</button>`).join("")}
      </div>
      <select id="meta-bracket-sel" class="select-input">
        ${state.bootstrap.brackets.map((b) => `<option value="${esc(b.code)}" ${b.code === state.metaBracket ? "selected" : ""}>${esc(b.label)}</option>`).join("")}
      </select>
      <div class="filter-field">
        <label class="muted-label" for="meta-sort-sel">Сортировка:</label>
        <select id="meta-sort-sel" class="select-input">
          <option value="sort_score:desc" ${metaSortVal === "sort_score:desc" ? "selected" : ""}>По рейтингу (тир)</option>
          <option value="win_rate:desc" ${metaSortVal === "win_rate:desc" ? "selected" : ""}>Винрейт ↓</option>
          <option value="win_rate:asc" ${metaSortVal === "win_rate:asc" ? "selected" : ""}>Винрейт ↑</option>
          <option value="win_rate_delta:desc" ${metaSortVal === "win_rate_delta:desc" ? "selected" : ""}>Тренд 3д ↓</option>
          <option value="pick_rate:desc" ${metaSortVal === "pick_rate:desc" ? "selected" : ""}>Пикрейт ↓</option>
          <option value="match_count:desc" ${metaSortVal === "match_count:desc" ? "selected" : ""}>Матчи ↓</option>
          <option value="hero_name:asc" ${metaSortVal === "hero_name:asc" ? "selected" : ""}>Герой А–Я</option>
        </select>
      </div>
      <input id="meta-search-in" class="text-input" placeholder="Поиск героя..." value="${esc(state.metaSearch)}" style="min-width:170px;margin-left:auto;" />
    </div>

    ${filtered.length ? contentHtml : `<div class="card muted-label">Нет данных для выбранного среза — нажмите «Обновить срез».</div>`}
  `;

  view.querySelectorAll("[data-mview]").forEach((b) => b.addEventListener("click", () => { state.metaView = b.dataset.mview; renderMeta(view); }));
  view.querySelectorAll("[data-mpos]").forEach((b) => b.addEventListener("click", () => { state.metaPosition = b.dataset.mpos; renderMeta(view); }));
  view.querySelector("#meta-bracket-sel").addEventListener("change", (e) => { state.metaBracket = e.target.value; renderMeta(view); });
  view.querySelector("#meta-sort-sel").addEventListener("change", (e) => {
    const [k, d] = e.target.value.split(":");
    state.sort.meta = { key: k, dir: d || "desc" };
    renderMeta(view);
  });
  view.querySelector("#meta-search-in").addEventListener("input", (e) => { state.metaSearch = e.target.value; renderMeta(view); });
  wireSortHeaders(view, "meta", () => renderMeta(view));
  view.querySelector("#meta-sync-slice").addEventListener("click", async (e) => {
    e.target.disabled = true;
    try {
      const rep = await api(`/api/sync/meta?game_mode=${encodeURIComponent(state.gameMode)}&bracket=${encodeURIComponent(state.metaBracket)}&position=${encodeURIComponent(state.metaPosition)}`, { method: "POST" });
      toast(rep.message, rep.ok ? "ok" : "err");
      await renderMeta(view);
    } catch (err) { toast(err.message, "err"); }
  });
  view.querySelectorAll("[data-open-hero]").forEach((el) => {
    const pos = state.metaPosition && state.metaPosition !== "ALL" ? state.metaPosition : "AUTO";
    el.addEventListener("click", () => openHeroBuildsModal(Number(el.dataset.openHero), pos, state.metaBracket));
  });
  if (msc.is_refreshing) {
    setTimeout(() => { if (state.activeTab === "meta") renderMeta(view); }, 4500);
  }
}

async function openHeroBuildsModal(heroId, posId = "AUTO", bracket = null) {
  const h = state.heroesById.get(heroId);
  const posLabels = { POSITION_1: "Carry", POSITION_2: "Mid", POSITION_3: "Offlane", POSITION_4: "Soft Support", POSITION_5: "Hard Support" };
  const MODAL_BRACKETS = [
    ["IMMORTAL", "Immortal 7k+"],
    ["DIVINE", "Divine"],
    ["ANCIENT", "Ancient"],
    ["LEGEND", "Legend"],
    ["OTHER", "Все остальные"],
    ["ALL", "Все ранги"],
  ];
  const reqBracket = (bracket || state.overviewRankTier || "IMMORTAL").toUpperCase();
  const reqBracketLbl = MODAL_BRACKETS.find((x) => x[0] === reqBracket)?.[1] || reqBracket;
  openModal(
    `Гайд и сборки (${reqBracketLbl}) — ${h?.label || "Герой #" + heroId}`,
    `<div class="loading-state">Загрузка актуального гайда (${esc(reqBracketLbl)}) и примеров игр...</div>`
  );
  try {
    const data = await api(
      `/api/meta/hero/${heroId}/builds?bracket=${encodeURIComponent(reqBracket)}&position=${encodeURIComponent(posId)}&game_mode=${encodeURIComponent(state.gameMode)}`
    );
    const activePos = data.position_id || "POSITION_1";
    const activeBracket = data.bracket_key || reqBracket;
    const bracketLabel = data.bracket_label || reqBracketLbl;
    const shares = data.position_shares || [];
    const activeShare = shares.find((x) => x.position_id === activePos);
    const ci = data.cache_info || {};
    const pb = data.pro_build;

    const titleEl = document.getElementById("modal-title");
    if (titleEl) titleEl.textContent = `Гайд и сборки (${bracketLabel}) — ${h?.label || "Герой #" + heroId}`;

    // 0. Переключатель ранга (брекета) прямо внутри карточки героя
    const bracketTabsHtml = `
      <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:2px;">
        <span class="muted-label" style="font-size:11px;font-weight:700;">Ранг статистики:</span>
        <div class="pill-group" role="group" aria-label="Ранг статистики героя">
          ${MODAL_BRACKETS.map(([code, lbl]) => `
            <button type="button" class="pill-btn ${activeBracket === code ? "active" : ""}" data-hero-bracket-tab="${code}" style="padding:3px 8px;font-size:11px;">${esc(lbl)}</button>
          `).join("")}
        </div>
      </div>`;

    // 1. Позиционные вкладки (POS 1–5 с долей пиков и WR выбранного брекета)
    const posTabsHtml = shares.length ? `
      <div style="display:flex;gap:6px;flex-wrap:wrap;">
        ${shares.map((s) => `
          <button type="button" class="pill-btn ${s.position_id === activePos ? "active" : ""}" data-hero-pos-tab="${s.position_id}" style="padding:5px 9px;font-size:11.5px;border:1px solid var(--border);${s.share_pct < 5 && s.position_id !== activePos ? "opacity:0.55;" : ""}">
            POS ${s.slot} ${esc(s.role_name)}
            <span style="opacity:0.8;margin-left:3px;">${s.share_pct.toFixed(0)}%</span>
            ${s.win_rate != null ? `<span style="color:${wrColor(s.win_rate).txt};font-weight:800;margin-left:4px;">${s.win_rate.toFixed(1)}%</span>` : ""}
          </button>
        `).join("")}
      </div>` : "";

    // 2. Шапка героя и статистики строго на выбранной позиции и ранге
    const headHtml = `
      <div class="chip" style="display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;">
        <div class="hero-cell">
          ${h?.icon ? `<img class="hero-icon-lg" src="${esc(h.icon)}" alt="" />` : ""}
          <div>
            <div class="fw-800" style="font-size:15px;">${esc(h?.label || "Герой")} · <span class="text-cyan">${esc(posLabels[activePos] || activePos)}</span> <span class="badge" style="background:#1c2736;color:#f0b429;border:1px solid rgba(240,180,41,0.35);font-size:10.5px;margin-left:4px;">${esc(bracketLabel)}</span></div>
            <div class="muted-label" style="font-size:11.5px;">
              ${pb ? `${esc(bracketLabel)} WR: <b style="color:${wrColor(pb.win_rate).txt}">${pb.win_rate.toFixed(1)}%</b> · ${fmtNum(pb.match_count)} матчей` : (activeShare?.win_rate != null ? `${esc(bracketLabel)} WR: <b style="color:${wrColor(activeShare.win_rate).txt}">${activeShare.win_rate.toFixed(1)}%</b> · ${fmtNum(activeShare.match_count)} игр` : `Данные ${esc(bracketLabel)}`)}
              ${activeShare ? ` · Доля роли: <b>${activeShare.share_pct.toFixed(0)}%</b>` : ""}
              ${activeShare?.tier ? ` · <span class="badge tier-${esc(activeShare.tier)}" style="padding:0 5px;">${esc(activeShare.tier)}</span>` : ""}
            </div>
          </div>
        </div>
      </div>`;

    // 3. Реальные примеры 7k+ / Pro игроков
    const examples = data.pro_examples || [];
    const examplesHtml = examples.length ? `
      <div class="chip" style="display:flex;flex-direction:column;gap:8px;border-left:3px solid #f0b429;">
        <div class="fw-700 text-gold" style="font-size:12.5px;">Пример хайскилл-игрока (7k+ Immortal / Pro)</div>
        ${examples.map((ex) => `
          <div style="display:flex;flex-direction:column;gap:6px;background:var(--card);border:1px solid var(--border);border-radius:8px;padding:9px 11px;">
            <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
              <div style="display:flex;align-items:center;gap:7px;flex-wrap:wrap;">
                ${ex.is_pro ? `<span class="badge" style="background:#3b2a08;color:#facc15;border:1px solid #a16207;">PRO${ex.pro_team ? ` · ${esc(ex.pro_team)}` : ""}</span>` : `<span class="badge" style="background:#182738;color:#7dd3fc;">${esc(ex.rank || "Immortal")}</span>`}
                <span class="fw-800" style="font-size:13px;">${esc(ex.player_name)}</span>
                <span class="muted-label" style="font-size:11px;">${esc(posLabels[ex.position_id] || ex.position_id)} · ${fmtDur(ex.duration_seconds)}</span>
                <span class="badge" style="background:${ex.is_victory ? "#133624" : "#3b171b"};color:${ex.is_victory ? "#56e37a" : "#ff7b7b"};">${ex.is_victory ? "ПОБЕДА" : "ПОРАЖЕНИЕ"}</span>
              </div>
              <a href="${esc(ex.stratz_url)}" target="_blank" rel="noopener" class="btn btn-sm btn-ghost" style="text-decoration:none;">Матч #${ex.match_id} ↗</a>
            </div>
            <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;">
              <div style="display:flex;gap:10px;font-size:12px;flex-wrap:wrap;">
                <span>K/D/A: <b>${ex.kills}/${ex.deaths}/${ex.assists}</b></span>
                <span>GPM/XPM: <b>${ex.gpm}/${ex.xpm}</b></span>
                <span>Урон: <b>${(ex.hero_damage / 1000).toFixed(1)}k</b></span>
                <span>IMP: <b class="${ex.imp >= 0 ? "text-green" : "text-red"}">${ex.imp >= 0 ? "+" : ""}${ex.imp}</b></span>
              </div>
              <div style="display:flex;gap:4px;flex-wrap:wrap;">
                ${(ex.items || []).map((it) => `<img class="item-icon" src="${esc(it.icon)}" title="${esc(it.item_name)}" alt="${esc(it.item_name)}" />`).join("")}
              </div>
            </div>
          </div>
        `).join("")}
      </div>` : "";

    // 4. Сборки предметов (строгий фильтр ценности — без капель и дешёвых компонентов в кор/ситуативных!)
    const renderStartingBlock = (items) => items?.length ? `
      <div class="chip">
        <div class="fw-700 text-gold" style="margin-bottom:8px;font-size:12px;">Стартовый закуп</div>
        <div style="display:flex;flex-wrap:wrap;gap:7px;">
          ${items.slice(0, 7).map((it) => `
            <div style="display:flex;align-items:center;gap:6px;background:var(--card);border:1px solid var(--border);border-radius:6px;padding:5px 8px;" title="${esc(it.item_name)}">
              <img class="item-icon" src="${esc(it.icon)}" alt="" />
              <span style="font-size:12px;font-weight:600;">${esc(it.item_name)}</span>
            </div>
          `).join("")}
        </div>
      </div>` : "";

    const renderItemsBlock = (title, items) => items?.length ? `
      <div class="chip">
        <div class="fw-700 text-gold" style="margin-bottom:8px;font-size:12px;">${title}</div>
        <div style="display:flex;flex-wrap:wrap;gap:7px;">
          ${items.slice(0, 9).map((it) => `
            <div style="display:flex;align-items:center;gap:6px;background:var(--card);border:1px solid var(--border);border-radius:6px;padding:5px 8px;">
              <img class="item-icon" src="${esc(it.icon)}" alt="" />
              <div>
                <div style="font-size:12px;font-weight:600;">${esc(it.item_name)}</div>
                <div class="muted-label" style="font-size:10.5px;">${it.avg_minute ? `~${it.avg_minute}м · ` : ""}<span style="color:${wrColor(it.win_rate).txt}">${it.win_rate.toFixed(1)}%</span>${it.match_count ? ` · ${fmtNum(it.match_count)}` : ""}</div>
              </div>
            </div>
          `).join("")}
        </div>
      </div>` : "";

    const itemsHtml = pb
      ? renderStartingBlock(pb.starting_items)
        + renderItemsBlock(`Ключевые предметы (${esc(bracketLabel)})`, pb.core_items)
        + renderItemsBlock("Ситуативные предметы", pb.situational_items)
      : renderItemsBlock("Ранняя игра (Early)", data.stages.early)
        + renderItemsBlock("Ключевые предметы (Core)", data.stages.core)
        + renderItemsBlock("Поздняя игра (Late)", data.stages.late);

    // 5. Прокачка 1–10 и перевёрнутое Дерево талантов (25 / 20 / 15 / 10 — как в Dota 2!)
    const sortedTalents = pb?.talents?.length ? [...pb.talents].sort((a, b) => Number(b.level) - Number(a.level)) : [];
    const skillsHtml = pb && (pb.skill_order?.length || sortedTalents.length) ? `
      <div class="chip" style="display:flex;flex-direction:column;gap:8px;">
        ${pb.skill_order?.length ? `
          <div>
            <div class="fw-700 text-cyan" style="margin-bottom:6px;font-size:12px;">Прокачка способностей (1–10 уровень)</div>
            <div style="display:flex;gap:6px;flex-wrap:wrap;">
              ${pb.skill_order.map((sk) => `
                <div style="display:flex;flex-direction:column;align-items:center;gap:2px;background:#141e2b;border:1px solid #2b3b50;border-radius:6px;padding:4px 5px;min-width:44px;" title="Ур. ${sk.level}: ${esc(sk.ability_name)}">
                  <span style="font-size:10px;font-weight:800;color:#7dd3fc;">Ур. ${sk.level}</span>
                  ${sk.icon ? `<img src="${esc(sk.icon)}" alt="${esc(sk.ability_name)}" style="width:28px;height:28px;border-radius:4px;object-fit:cover;" />` : `<span style="font-size:10px;max-width:52px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${esc(sk.ability_name)}</span>`}
                </div>`).join("")}
            </div>
          </div>` : ""}
        ${sortedTalents.length ? `
          <div>
            <div class="fw-700 text-cyan" style="margin-bottom:6px;font-size:12px;">Дерево талантов (25 / 20 / 15 / 10)</div>
            <div style="display:flex;flex-direction:column;gap:5px;">
              ${sortedTalents.map((t) => `
                <div style="display:grid;grid-template-columns:1fr 42px 1fr;gap:8px;font-size:11.5px;align-items:center;">
                  <div style="text-align:right;color:${t.left.pick_rate >= t.right.pick_rate ? "#f0b429" : "#94a3b8"}">${esc(t.left.name)} <b>(${t.left.pick_rate.toFixed(0)}%)</b></div>
                  <div class="badge" style="background:#233042;color:#f0b429;">${t.level}</div>
                  <div style="color:${t.right.pick_rate > t.left.pick_rate ? "#f0b429" : "#94a3b8"}">${esc(t.right.name)} <b>(${t.right.pick_rate.toFixed(0)}%)</b></div>
                </div>`).join("")}
            </div>
          </div>` : ""}
      </div>` : "";

    // 6. Лучшие/худшие матчапы и союзники
    const mu = data.matchups || {};
    const renderMuCol = (title, list, posCol) => list?.length ? `
      <div class="chip" style="padding:8px 10px;">
        <div class="fw-700" style="font-size:11.5px;margin-bottom:6px;color:${posCol};">${title}</div>
        <div style="display:flex;flex-direction:column;gap:5px;">
          ${list.map((x) => `
            <div style="display:flex;justify-content:space-between;align-items:center;font-size:11.5px;">
              <div class="hero-cell"><img class="hero-icon" src="${esc(x.icon)}" alt="" /><span>${esc(x.hero_name)}</span></div>
              <span class="fw-800" style="color:${x.synergy >= 0 ? "#56e37a" : "#ff7b7b"}">${x.synergy >= 0 ? "+" : ""}${x.synergy.toFixed(1)}%</span>
            </div>`).join("")}
        </div>
      </div>` : "";
    const muHtml = (mu.good_against?.length || mu.bad_against?.length || mu.best_with?.length) ? `
      <div class="grid-3">
        ${renderMuCol("Силён против", mu.good_against, "#56e37a")}
        ${renderMuCol("Тяжело против", mu.bad_against, "#ff7b7b")}
        ${renderMuCol("Лучшие союзники", mu.best_with, "#7dd3fc")}
      </div>` : "";

    const bodyHtml = bracketTabsHtml + posTabsHtml + headHtml + examplesHtml + itemsHtml + skillsHtml + muHtml;
    const modalBody = document.getElementById("modal-body");
    modalBody.innerHTML = bodyHtml || `<div class="muted-label">Не удалось загрузить гайд для этого героя (проверьте STRATZ API ключ в Настройках).</div>`;
    modalBody.querySelectorAll("[data-hero-pos-tab]").forEach((btn) => {
      btn.addEventListener("click", () => openHeroBuildsModal(heroId, btn.dataset.heroPosTab, activeBracket));
    });
    modalBody.querySelectorAll("[data-hero-bracket-tab]").forEach((btn) => {
      btn.addEventListener("click", () => openHeroBuildsModal(heroId, activePos, btn.dataset.heroBracketTab));
    });
  } catch (err) {
    document.getElementById("modal-body").innerHTML = `<div class="text-red">${esc(err.message)}</div>`;
  }
}

// ------------------------------------------------------------------
// 3. TEAM PAGE + STEAMID64 ROSTER MODAL
// ------------------------------------------------------------------
async function renderTeam(view) {
  const data = await api(`/api/team?game_mode=${encodeURIComponent(state.gameMode)}`);
  const slotted = [1, 2, 3, 4, 5].map((s) => data.slots[s]).filter(Boolean);
  if (!state.teamSelectedSid || !slotted.some((p) => p.steam_account_id === state.teamSelectedSid)) {
    state.teamSelectedSid = slotted[0]?.steam_account_id || 0;
  }

  let poolData = null;
  if (state.teamSelectedSid > 0) {
    poolData = await api(`/api/team/player/${state.teamSelectedSid}/pool?game_mode=${encodeURIComponent(state.gameMode)}`);
  }

  const selPlayer = slotted.find((p) => p.steam_account_id === state.teamSelectedSid);
  const rows = poolData?.rows || [];
  if (!state.teamPreviewHeroId || !rows.some((r) => r.hero_id === state.teamPreviewHeroId)) {
    state.teamPreviewHeroId = selPlayer?.selected_hero_id || rows[0]?.hero_id || 0;
  }
  const preview = rows.find((r) => r.hero_id === state.teamPreviewHeroId) || rows[0];
  const q = state.teamSearch.trim().toLowerCase();
  const teamGetters = {
    hero_name: (r) => r.hero_name,
    match_count: (r) => r.match_count,
    win_rate: (r) => r.win_rate,
    meta_win_rate: (r) => (r.role_fit !== false && r.meta_win_rate != null ? r.meta_win_rate : null),
    synergy_score: (r) => r.synergy_score,
    score: (r) => r.score,
  };
  const filteredRows = sortList(
    rows.filter((r) => !q || r.hero_name.toLowerCase().includes(q)),
    state.sort.teamPool,
    teamGetters
  );

  const roster = state.bootstrap.roster || [];
  const reserveList = data.reserve || [];
  const teamPlayerOpts = (slot, curSid) => roster.map((m) => {
    const tag = m.slot === slot ? m.custom_name : (m.slot ? `${m.custom_name} (POS ${m.slot})` : `${m.custom_name} (Запас)`);
    return `<option value="${m.steam_account_id}" ${m.steam_account_id === curSid ? "selected" : ""}>${esc(tag)}</option>`;
  }).join("") + `<option value="0" ${!curSid ? "selected" : ""}>— Свободный слот —</option>`;

  view.innerHTML = `
    <div class="page-header">
      <div class="section-title">Команда и подбор героев</div>
      <div class="toolbar-row">
        <button id="team-add-reserve" class="btn btn-cyan">+ Добавить в запас</button>
        <button id="team-open-roster" class="btn">Состав команды (${roster.length})</button>
        <button id="team-sync-btn" class="btn btn-primary">Обновить состав (5)</button>
      </div>
    </div>

    <div class="grid-5">
      ${[1, 2, 3, 4, 5].map((slot) => {
        const p = data.slots[slot];
        if (!p) {
          return `<div class="player-card" style="border-style:dashed;">
            <div class="player-card-head"><span class="pos-badge">POS ${slot} · ${ROLE_META[slot].name}</span><span class="rank-badge">Свободно</span></div>
            <select class="select-input" data-team-slot-player="${slot}" style="width:100%;padding:5px 7px;font-weight:700;">
              ${teamPlayerOpts(slot, 0)}
            </select>
            <button type="button" class="btn btn-sm btn-ghost" data-open-roster-slot="${slot}" style="margin-top:auto;">+ Новый игрок (SteamID64)</button>
          </div>`;
        }
        const isSel = p.steam_account_id === state.teamSelectedSid;
        const expTag = p.selected_hero_matches >= 80 ? "Мейн" : p.selected_hero_matches >= 30 ? "Уверенно" : "Освоен";
        return `
          <div class="player-card ${isSel ? "selected" : ""}" data-select-player="${p.steam_account_id}" data-slot="${slot}">
            <div class="player-card-head">
              <span class="pos-badge">POS ${slot} · ${ROLE_META[slot].name}</span>
              <span class="rank-badge">${esc(p.rank)}</span>
            </div>
            <select class="select-input" data-team-slot-player="${slot}" style="width:100%;padding:4px 7px;font-weight:700;" title="Переключить игрока на этой позиции (включая запас)">
              ${teamPlayerOpts(slot, p.steam_account_id)}
            </select>
            <div class="player-card-id">
              ${p.avatar ? `<img class="avatar-img" src="${esc(p.avatar)}" alt="" />` : `<div class="avatar-img"></div>`}
              <div style="min-width:0;">
                <div class="fw-700" style="font-size:14px;">${esc(p.custom_name)}</div>
                <div class="muted-label" style="font-size:11px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${esc(p.persona_name || "")}</div>
              </div>
            </div>
            <div style="font-size:12px;font-weight:700;color:${wrColor(p.win_rate).txt};">Винрейт ${p.win_rate.toFixed(1)}%</div>
            <div class="chip" style="display:flex;align-items:center;gap:8px;padding:7px 8px;">
              ${(p.selected_hero_icon || p.top_hero_icon) ? `<img class="hero-icon" src="${esc(p.selected_hero_icon || p.top_hero_icon)}" alt="" />` : ""}
              <div style="min-width:0;">
                <div class="fw-700 text-gold" style="font-size:12px;">${esc(p.selected_hero_name || "Пик не выбран")}</div>
                <div class="muted-label" style="font-size:11px;">${p.selected_hero_id ? (p.selected_hero_wr ? `${expTag} · ${Math.round(p.selected_hero_wr)}% WR` : "Новый герой") : `Мейн: ${esc(p.top_hero_name || "—")}`}</div>
              </div>
            </div>
          </div>`;
      }).join("")}
    </div>

    ${reserveList.length ? `
      <div class="card" style="display:flex;flex-direction:column;gap:8px;">
        <div class="page-header">
          <div class="fw-700" style="font-size:13.5px;">Запас (${reserveList.length})</div>
        </div>
        <div style="display:flex;flex-wrap:wrap;gap:8px;">
          ${reserveList.map((rm) => `
            <div class="chip" style="display:flex;align-items:center;gap:9px;padding:7px 10px;">
              <div>
                <div class="fw-700" style="font-size:12.5px;">${esc(rm.custom_name)}</div>
                <div class="muted-label" style="font-size:11px;">${rm.match_count > 0 ? `${esc(rm.rank)} · WR ${rm.win_rate.toFixed(0)}%` : "В запасе · загрузится при выборе"}</div>
              </div>
              <select class="select-input" data-reserve-put="${rm.steam_account_id}" style="padding:4px 7px;font-size:11.5px;">
                <option value="0">В состав →</option>
                ${[1, 2, 3, 4, 5].map((s) => `<option value="${s}">На POS ${s} (${ROLE_META[s].name})</option>`).join("")}
              </select>
            </div>
          `).join("")}
        </div>
      </div>` : ""}

    ${selPlayer ? `
      <div class="card toolbar-row">
        <span class="fw-700">Герой для ${esc(selPlayer.custom_name)}:</span>
        <input id="team-hero-search" class="text-input" placeholder="Поиск героя..." value="${esc(state.teamSearch)}" style="width:170px;" />
        <select id="team-hero-select" class="select-input" style="min-width:190px;">
          ${heroOptionsHtml(selPlayer.selected_hero_id, "— Не выбран —")}
        </select>
        <div class="filter-field">
          <label class="muted-label" for="team-pool-sort">Сортировка:</label>
          <select id="team-pool-sort" class="select-input">
            <option value="score:desc" ${state.sort.teamPool.key === "score" ? "selected" : ""}>Оценка (вердикт) ↓</option>
            <option value="win_rate:desc" ${state.sort.teamPool.key === "win_rate" && state.sort.teamPool.dir === "desc" ? "selected" : ""}>Личный WR ↓</option>
            <option value="win_rate:asc" ${state.sort.teamPool.key === "win_rate" && state.sort.teamPool.dir === "asc" ? "selected" : ""}>Личный WR ↑</option>
            <option value="match_count:desc" ${state.sort.teamPool.key === "match_count" ? "selected" : ""}>Опыт (игры) ↓</option>
            <option value="meta_win_rate:desc" ${state.sort.teamPool.key === "meta_win_rate" ? "selected" : ""}>В мете (${esc(selPlayer.role)}) ↓</option>
            <option value="synergy_score:desc" ${state.sort.teamPool.key === "synergy_score" ? "selected" : ""}>Синергия ↓</option>
            <option value="hero_name:asc" ${state.sort.teamPool.key === "hero_name" ? "selected" : ""}>Герой А–Я</option>
          </select>
        </div>
        <div class="filter-field">
          <label class="muted-label" for="team-bracket-sel">Ранг гайдов:</label>
          <select id="team-bracket-sel" class="select-input">
            <option value="AUTO" ${state.teamBracket === "AUTO" ? "selected" : ""}>Ранг игрока (${esc(selPlayer.rank_bracket || "IMMORTAL")})</option>
            <option value="IMMORTAL" ${state.teamBracket === "IMMORTAL" ? "selected" : ""}>Immortal 7k+</option>
            <option value="DIVINE" ${state.teamBracket === "DIVINE" ? "selected" : ""}>Divine</option>
            <option value="ANCIENT" ${state.teamBracket === "ANCIENT" ? "selected" : ""}>Ancient</option>
            <option value="LEGEND" ${state.teamBracket === "LEGEND" ? "selected" : ""}>Legend</option>
            <option value="OTHER" ${state.teamBracket === "OTHER" ? "selected" : ""}>Все остальные</option>
            <option value="ALL" ${state.teamBracket === "ALL" ? "selected" : ""}>Все ранги</option>
          </select>
        </div>
        <button id="team-clear-pick" class="btn btn-ghost" ${selPlayer.selected_hero_id ? "" : "disabled"}>Сбросить пик</button>
      </div>

      ${preview ? `
        <div class="card" style="display:flex;align-items:center;gap:16px;flex-wrap:wrap;">
          <img class="hero-icon" style="width:62px;height:36px;cursor:pointer;" src="${esc(preview.icon)}" alt="" data-team-open-guide="${preview.hero_id}" title="Открыть гайд и сборки на ранге" />
          <div style="min-width:210px;">
            <div style="display:flex;align-items:center;gap:8px;">
              <span class="fw-800" style="font-size:15px;cursor:pointer;" data-team-open-guide="${preview.hero_id}">${esc(preview.hero_name)}</span>
              <span class="badge" style="background:#141e2b;color:${preview.verdict_color};border:1px solid ${preview.verdict_color};">${esc(preview.verdict_label)} · ${preview.score}/100</span>
            </div>
            <div class="muted-label" style="margin-top:3px;">${esc(preview.experience_label)} · ${esc(preview.meta_label)}</div>
          </div>
          <div style="flex:1;min-width:260px;font-size:12px;color:#cbd5e1;display:flex;flex-direction:column;gap:3px;">
            ${preview.highlights.map((h) => `<div>• ${esc(h)}</div>`).join("")}
          </div>
          <div class="toolbar-row" style="gap:6px;">
            <button type="button" class="btn btn-gold" data-team-open-guide="${preview.hero_id}">Гайд и билд</button>
            <button id="team-pick-preview" class="btn ${preview.is_picked ? "" : "btn-cyan"}" ${preview.is_picked ? "disabled" : ""}>
              ${preview.is_picked ? "Выбран в пик" : "Выбрать в пик"}
            </button>
          </div>
        </div>` : ""}

      <div class="data-table-wrap">
        <table class="data-table">
          <thead>
            <tr>
              ${sortTh("teamPool", "hero_name", "Герой", "asc")}
              ${sortTh("teamPool", "match_count", "Опыт")}
              ${sortTh("teamPool", "win_rate", "Личный WR")}
              ${sortTh("teamPool", "meta_win_rate", `В мете · POS ${selPlayer.slot}`)}
              ${sortTh("teamPool", "synergy_score", "Связка с командой")}
              ${sortTh("teamPool", "score", "Вердикт")}
              <th style="width:74px;">Гайд</th>
            </tr>
          </thead>
          <tbody>
            ${filteredRows.map((r) => `
              <tr class="${r.hero_id === preview?.hero_id ? "selected-row" : ""}" data-pool-hero="${r.hero_id}">
                <td><div class="hero-cell"><img class="hero-icon" src="${esc(r.icon)}" alt="" /><span style="${r.is_picked ? "color:#f0b429;" : ""}">${esc(r.hero_name)}</span></div></td>
                <td class="text-muted">${r.match_count} игр · ${esc(r.experience_label)}</td>
                <td>${renderWrBar(r.win_rate, false)}</td>
                <td>${r.role_fit !== false && r.meta_win_rate != null
                  ? `<span class="fw-700" style="color:${wrColor(r.meta_win_rate).txt}" title="Винрейт на POS ${selPlayer.slot} (${esc(selPlayer.role)})${r.role_share_pct != null ? ` · доля роли ${r.role_share_pct}%` : ""}">${r.meta_win_rate.toFixed(1)}%</span>${r.meta_tier ? `<span class="badge tier-${esc(r.meta_tier)}" style="margin-left:5px;padding:1px 5px;font-size:10px;">${esc(r.meta_tier)}</span>` : ""}`
                  : `<span class="text-muted" style="font-size:11.5px;" title="${r.role_fit === false ? `Не играется на POS ${selPlayer.slot} (${r.role_share_pct ?? 0}%) · Мейн: ${esc(r.main_role_name || "другая роль")}` : "Нет данных меты"}">${r.role_fit === false ? `Не POS ${selPlayer.slot}` : "—"}</span>`}</td>
                <td style="color:${r.synergy_short.startsWith("В стаке тяжело") ? "#ff7b7b" : (r.synergy_short.startsWith("Топ связка") || r.synergy_score >= 3 ? "#56e37a" : "#7dd3fc")};font-weight:600;">${esc(r.synergy_short)}</td>
                <td class="fw-700" style="color:${r.verdict_color};">${esc(r.verdict_label)} <span class="muted-label" style="font-size:11px;">(${r.score})</span></td>
                <td><button type="button" class="btn btn-sm btn-ghost" data-team-open-guide="${r.hero_id}" data-team-guide-fit="${r.role_fit !== false ? "1" : "0"}" title="Открыть гайд и сборки героя">Билд</button></td>
              </tr>
            `).join("")}
          </tbody>
        </table>
      </div>
    ` : ""}
  `;

  view.querySelector("#team-open-roster")?.addEventListener("click", () => openRosterModal());
  view.querySelector("#team-add-reserve")?.addEventListener("click", () => openRosterModal(0));
  view.querySelector("#team-sync-btn")?.addEventListener("click", async (e) => {
    e.target.disabled = true;
    try {
      const rep = await api(`/api/sync/team?game_mode=${encodeURIComponent(state.gameMode)}`, { method: "POST" });
      toast(rep.message, rep.ok ? "ok" : "err");
      await renderTeam(view);
    } catch (err) { toast(err.message, "err"); }
    finally { e.target.disabled = false; }
  });
  view.querySelectorAll("[data-open-roster-slot]").forEach((el) => {
    el.addEventListener("click", (e) => { e.stopPropagation(); openRosterModal(Number(el.dataset.openRosterSlot)); });
  });
  view.querySelectorAll("[data-team-slot-player]").forEach((sel) => {
    sel.addEventListener("click", (e) => e.stopPropagation());
    sel.addEventListener("change", async (e) => {
      e.stopPropagation();
      const slot = Number(sel.dataset.teamSlotPlayer);
      const newSid = Number(sel.value);
      const curPlayer = data.slots[slot];
      try {
        let res;
        if (newSid > 0) {
          res = await api(`/api/team/member/${newSid}/slot`, { method: "PATCH", body: JSON.stringify({ slot, swap: true }) });
          state.teamSelectedSid = newSid;
        } else if (curPlayer) {
          res = await api(`/api/team/member/${curPlayer.steam_account_id}/slot`, { method: "PATCH", body: JSON.stringify({ slot: 0, swap: false }) });
        }
        await refreshBootstrap();
        toast(res?.synced_player ? "Игрок переведён в состав и его данные подгружены из STRATZ!" : "Состав обновлён!");
        renderTeam(view);
      } catch (err) {
        toast(err.message, "err");
        renderTeam(view);
      }
    });
  });
  view.querySelectorAll("[data-reserve-put]").forEach((sel) => {
    sel.addEventListener("change", async () => {
      const slot = Number(sel.value);
      const sid = Number(sel.dataset.reservePut);
      if (!slot) return;
      try {
        const res = await api(`/api/team/member/${sid}/slot`, { method: "PATCH", body: JSON.stringify({ slot, swap: true }) });
        state.teamSelectedSid = sid;
        await refreshBootstrap();
        toast(res?.synced_player ? "Игрок переведён в состав и его данные подгружены из STRATZ!" : `Игрок назначен на POS ${slot}!`);
        renderTeam(view);
      } catch (err) {
        toast(err.message, "err");
        renderTeam(view);
      }
    });
  });
  view.querySelectorAll("[data-select-player]").forEach((el) => {
    el.addEventListener("click", (e) => {
      if (e.target.closest("select, button")) return;
      state.teamSelectedSid = Number(el.dataset.selectPlayer);
      state.teamPreviewHeroId = 0;
      renderTeam(view);
    });
    el.addEventListener("dblclick", (e) => {
      if (e.target.closest("select, button")) return;
      openRosterModal(Number(el.dataset.slot));
    });
  });
  view.querySelector("#team-hero-search")?.addEventListener("input", (e) => { state.teamSearch = e.target.value; renderTeam(view); });
  view.querySelector("#team-pool-sort")?.addEventListener("change", (e) => {
    const [k, d] = e.target.value.split(":");
    state.sort.teamPool = { key: k, dir: d || "desc" };
    renderTeam(view);
  });
  wireSortHeaders(view, "teamPool", () => renderTeam(view));
  view.querySelector("#team-hero-select")?.addEventListener("change", async (e) => {
    await api(`/api/team/member/${state.teamSelectedSid}/hero`, { method: "PATCH", body: JSON.stringify({ hero_id: Number(e.target.value) }) });
    await refreshBootstrap();
    renderTeam(view);
  });
  view.querySelector("#team-clear-pick")?.addEventListener("click", async () => {
    await api(`/api/team/member/${state.teamSelectedSid}/hero`, { method: "PATCH", body: JSON.stringify({ hero_id: 0 }) });
    await refreshBootstrap();
    renderTeam(view);
  });
  view.querySelector("#team-pick-preview")?.addEventListener("click", async () => {
    await api(`/api/team/member/${state.teamSelectedSid}/hero`, { method: "PATCH", body: JSON.stringify({ hero_id: preview.hero_id }) });
    await refreshBootstrap();
    renderTeam(view);
  });
  view.querySelector("#team-bracket-sel")?.addEventListener("change", (e) => {
    state.teamBracket = e.target.value;
    renderTeam(view);
  });
  view.querySelectorAll("[data-team-open-guide]").forEach((el) => {
    el.addEventListener("click", (e) => {
      e.stopPropagation();
      const hid = Number(el.dataset.teamOpenGuide);
      const effBracket = state.teamBracket !== "AUTO" ? state.teamBracket : (selPlayer?.rank_bracket || state.overviewRankTier || "IMMORTAL");
      const rowMatch = rows.find((r) => r.hero_id === hid);
      const effPos = (rowMatch && rowMatch.role_fit !== false && selPlayer?.slot >= 1 && selPlayer?.slot <= 5) ? `POSITION_${selPlayer.slot}` : "AUTO";
      openHeroBuildsModal(hid, effPos, effBracket);
    });
  });
  view.querySelectorAll("[data-pool-hero]").forEach((tr) => {
    tr.addEventListener("click", (e) => {
      if (e.target.closest("button")) return;
      state.teamPreviewHeroId = Number(tr.dataset.poolHero);
      renderTeam(view);
    });
    tr.addEventListener("dblclick", async () => {
      await api(`/api/team/member/${state.teamSelectedSid}/hero`, { method: "PATCH", body: JSON.stringify({ hero_id: Number(tr.dataset.poolHero) }) });
      await refreshBootstrap();
      renderTeam(view);
    });
  });
}

async function openRosterModal(prefillSlot = null) {
  await refreshBootstrap();
  const roster = state.bootstrap.roster || [];
  const activeMembers = roster.filter((m) => m.slot >= 1 && m.slot <= 5).sort((a, b) => a.slot - b.slot);
  const reserveMembers = roster.filter((m) => !m.slot || m.slot < 1 || m.slot > 5);
  const effSlot = prefillSlot !== null ? prefillSlot : (activeMembers.length >= 5 ? 0 : ([1, 2, 3, 4, 5].find((s) => !activeMembers.some((m) => m.slot === s)) ?? 0));
  const slotOpts = (cur) => [1, 2, 3, 4, 5].map((s) => `<option value="${s}" ${cur === s ? "selected" : ""}>POS ${s} · ${ROLE_META[s].name}</option>`).join("") + `<option value="0" ${cur === 0 ? "selected" : ""}>Запас (список выбора)</option>`;

  const renderRosterRows = (list) => list.map((m) => `
    <tr>
      <td>
        <select class="select-input" data-roster-slot="${m.steam_account_id}" style="padding:4px 8px;">${slotOpts(m.slot)}</select>
      </td>
      <td>
        <input class="text-input" data-roster-name="${m.steam_account_id}" value="${esc(m.custom_name)}" style="padding:4px 8px;width:100%;" />
      </td>
      <td class="text-muted">${esc(m.steam_id64)}</td>
      <td class="text-muted">${m.steam_account_id}</td>
      <td><button type="button" class="btn btn-sm btn-rose" data-roster-del="${m.steam_account_id}">Удалить</button></td>
    </tr>
  `).join("");

  openModal("Управление составом и запасом (SteamID64 / Позиции / Имена)", `
    <div class="muted-label">Можно добавить сколько угодно игроков в <b>Запас</b>. Данные из STRATZ загружаются только для 5 активных позиций (POS 1–5) — при переводе игрока из запаса в состав его статистика подгружается автоматически.</div>
    <form id="roster-add-form" class="chip" style="display:grid;grid-template-columns:195px 1fr 160px auto;gap:8px;align-items:center;">
      <select name="slot" class="select-input">${slotOpts(effSlot)}</select>
      <input name="steam_id" class="text-input" placeholder="SteamID64, Friend ID или ссылка STRATZ/Dotabuff..." required />
      <input name="custom_name" class="text-input" placeholder="Имя / псевдоним..." />
      <button type="submit" class="btn btn-primary">Добавить</button>
    </form>
    <div class="data-table-wrap">
      <table class="data-table">
        <thead><tr><th>Позиция (swap)</th><th>Имя игрока</th><th>SteamID64</th><th>Friend ID</th><th></th></tr></thead>
        <tbody>
          <tr><td colspan="5" style="background:rgba(46,160,67,0.12);color:#56e37a;font-weight:800;font-size:11.5px;padding:6px 12px;">АКТИВНЫЙ СОСТАВ (${activeMembers.length}/5 · данные загружаются из STRATZ)</td></tr>
          ${activeMembers.length ? renderRosterRows(activeMembers) : `<tr><td colspan="5" class="muted-label">Активных слотов пока нет</td></tr>`}
          <tr><td colspan="5" style="background:rgba(56,189,248,0.10);color:#7dd3fc;font-weight:800;font-size:11.5px;padding:6px 12px;">ЗАПАС / СПИСОК ВЫБОРА (${reserveMembers.length} · данные не грузятся, пока не в составе)</td></tr>
          ${reserveMembers.length ? renderRosterRows(reserveMembers) : `<tr><td colspan="5" class="muted-label">В запасе пока никого — добавьте 6-го и следующих игроков выше</td></tr>`}
        </tbody>
      </table>
    </div>
  `);

  document.getElementById("roster-add-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    try {
      const sl = Number(fd.get("slot"));
      const res = await api("/api/team/member", {
        method: "POST",
        body: JSON.stringify({
          slot: sl,
          steam_id: String(fd.get("steam_id")),
          custom_name: String(fd.get("custom_name") || ""),
        }),
      });
      toast(sl === 0 ? "Игрок добавлен в запас (без загрузки STRATZ)!" : (res.synced_player ? "Игрок добавлен в состав и его данные подгружены!" : "Игрок сохранён в составе!"));
      await openRosterModal(effSlot);
      if (state.activeTab === "team" || state.activeTab === "draft") renderActiveTab();
    } catch (err) { toast(err.message, "err"); }
  });

  document.querySelectorAll("[data-roster-slot]").forEach((sel) => {
    sel.addEventListener("change", async () => {
      try {
        const res = await api(`/api/team/member/${sel.dataset.rosterSlot}/slot`, {
          method: "PATCH",
          body: JSON.stringify({ slot: Number(sel.value), swap: true }),
        });
        toast(res.synced_player ? "Позиции обновлены и данные игрока подгружены!" : "Позиции обновлены!");
        await openRosterModal(effSlot);
        if (state.activeTab === "team" || state.activeTab === "draft") renderActiveTab();
      } catch (err) { toast(err.message, "err"); }
    });
  });

  document.querySelectorAll("[data-roster-name]").forEach((inp) => {
    inp.addEventListener("change", async () => {
      if (!inp.value.trim()) return;
      try {
        await api(`/api/team/member/${inp.dataset.rosterName}/rename`, {
          method: "PATCH",
          body: JSON.stringify({ custom_name: inp.value.trim() }),
        });
        toast("Имя обновлено!");
        await refreshBootstrap();
        if (state.activeTab === "team" || state.activeTab === "draft") renderActiveTab();
      } catch (err) { toast(err.message, "err"); }
    });
  });

  document.querySelectorAll("[data-roster-del]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      if (!confirm("Удалить игрока из списка команды?")) return;
      try {
        await api(`/api/team/member/${btn.dataset.rosterDel}`, { method: "DELETE" });
        toast("Игрок удалён.");
        await openRosterModal(effSlot);
        if (state.activeTab === "team" || state.activeTab === "draft") renderActiveTab();
      } catch (err) { toast(err.message, "err"); }
    });
  });
}

// ------------------------------------------------------------------
// 4. MATCHES & TEAM ERRORS (Interactive Charts & Full Statistics)
// ------------------------------------------------------------------
function fmtSignedK(v) {
  const n = Number(v || 0);
  const sign = n > 0 ? "+" : n < 0 ? "−" : "";
  const abs = Math.abs(n);
  return abs >= 1000 ? `${sign}${(abs / 1000).toFixed(1)}k` : `${sign}${Math.round(abs)}`;
}

function buildMatchChartHtml(detail, mode) {
  const nw = detail.nw_leads || [];
  const xp = detail.xp_leads || [];
  const wr = detail.win_rates || [];
  const okRaw = detail.our_kills_by_min || [];
  const ekRaw = detail.enemy_kills_by_min || [];
  const toCum = (arr) => {
    if (!arr.length) return [];
    const isNonDec = arr.every((v, i) => i === 0 || v >= arr[i - 1]);
    if (isNonDec && arr[arr.length - 1] >= 12) return arr;
    let s = 0;
    return arr.map((v) => (s += Number(v || 0)));
  };
  const ok = toCum(okRaw);
  const ek = toCum(ekRaw);
  const hasNw = nw.length >= 2;
  const hasWr = wr.length >= 2;
  const hasKills = ok.length >= 2 && ek.length >= 2;

  let activeMode = mode;
  if (activeMode === "wr" && !hasWr) activeMode = "nw";
  if (activeMode === "kills" && !hasKills) activeMode = "nw";

  if (!hasNw && !hasWr && !hasKills) {
    return `<div class="chart-box"><div class="muted-label" style="padding:20px;text-align:center;">Нет поминутных графиков для этого матча (матч не разобран STRATZ).</div></div>`;
  }

  const w = 680, h = 230, padL = 48, padR = 16, padT = 20, padB = 28;
  const plotW = w - padL - padR;
  const plotH = h - padT - padB;
  const uid = `mc${detail.match_id}_${activeMode}`;

  let svgInner = "";
  let legendHtml = "";
  let count = 0;

  if (activeMode === "nw") {
    count = nw.length;
    const rawMax = Math.max(4000, ...nw.map(Math.abs), ...xp.map(Math.abs));
    const stepK = rawMax <= 10000 ? 5000 : rawMax <= 25000 ? 10000 : 15000;
    const maxVal = Math.ceil(rawMax / stepK) * stepK;
    const midY = padT + plotH / 2;
    const toX = (i) => padL + (i / Math.max(1, count - 1)) * plotW;
    const toY = (v) => midY - (v / maxVal) * (plotH / 2);

    const gridVals = [maxVal, maxVal / 2, 0, -maxVal / 2, -maxVal];
    const gridSvg = gridVals.map((gv) => {
      const y = toY(gv);
      const isZero = gv === 0;
      const lbl = gv === 0 ? "0" : `${gv > 0 ? "+" : "−"}${Math.round(Math.abs(gv) / 1000)}k`;
      return `
        <line x1="${padL}" y1="${y.toFixed(1)}" x2="${w - padR}" y2="${y.toFixed(1)}" stroke="${isZero ? "#475569" : "#1e293b"}" stroke-width="${isZero ? 1.3 : 1}" ${isZero ? 'stroke-dasharray="4 4"' : ""} />
        <text x="${padL - 7}" y="${(y + 3.5).toFixed(1)}" text-anchor="end" fill="#7c8ea6" font-size="10">${lbl}</text>`;
    }).join("");

    const xStep = count > 45 ? 10 : 5;
    let xTicks = "";
    for (let m = 0; m < count; m += xStep) {
      const x = toX(m);
      xTicks += `<line x1="${x.toFixed(1)}" y1="${padT}" x2="${x.toFixed(1)}" y2="${padT + plotH}" stroke="#17202d" stroke-width="1" />
        <text x="${x.toFixed(1)}" y="${h - 8}" text-anchor="middle" fill="#7c8ea6" font-size="10">${m}м</text>`;
    }

    const nwPts = nw.map((v, i) => `${toX(i).toFixed(1)},${toY(v).toFixed(1)}`).join(" ");
    const areaPts = `${toX(0).toFixed(1)},${midY.toFixed(1)} ${nwPts} ${toX(count - 1).toFixed(1)},${midY.toFixed(1)}`;
    const xpPts = xp.length === count ? xp.map((v, i) => `${toX(i).toFixed(1)},${toY(v).toFixed(1)}`).join(" ") : "";

    const peakMin = detail.team_totals?.peak_min ?? 0;
    const peakVal = detail.team_totals?.peak_nw ?? 0;
    const peakDot = peakVal >= 2500 && peakMin < count
      ? `<circle cx="${toX(peakMin).toFixed(1)}" cy="${toY(peakVal).toFixed(1)}" r="4" fill="#56e37a" stroke="#0d131c" stroke-width="1.5" />` : "";

    svgInner = `
      <defs>
        <linearGradient id="${uid}_pos" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="#2ea043" stop-opacity="0.45" />
          <stop offset="100%" stop-color="#2ea043" stop-opacity="0.04" />
        </linearGradient>
        <linearGradient id="${uid}_neg" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="#d9534f" stop-opacity="0.04" />
          <stop offset="100%" stop-color="#d9534f" stop-opacity="0.45" />
        </linearGradient>
        <clipPath id="${uid}_clip_pos"><rect x="${padL}" y="${padT}" width="${plotW}" height="${plotH / 2}" /></clipPath>
        <clipPath id="${uid}_clip_neg"><rect x="${padL}" y="${midY}" width="${plotW}" height="${plotH / 2}" /></clipPath>
      </defs>
      ${gridSvg}${xTicks}
      <polygon points="${areaPts}" fill="url(#${uid}_pos)" clip-path="url(#${uid}_clip_pos)" />
      <polygon points="${areaPts}" fill="url(#${uid}_neg)" clip-path="url(#${uid}_clip_neg)" />
      ${xpPts ? `<polyline fill="none" stroke="#38bdf8" stroke-width="1.6" stroke-dasharray="4 3" stroke-opacity="0.85" points="${xpPts}" />` : ""}
      <polyline fill="none" stroke="#56e37a" stroke-width="2.3" points="${nwPts}" clip-path="url(#${uid}_clip_pos)" />
      <polyline fill="none" stroke="#ff7b7b" stroke-width="2.3" points="${nwPts}" clip-path="url(#${uid}_clip_neg)" />
      ${peakDot}
      <line id="mc-cross" x1="0" y1="${padT}" x2="0" y2="${padT + plotH}" stroke="#94a3b8" stroke-width="1" stroke-dasharray="3 3" opacity="0" />
      <circle id="mc-dot1" cx="0" cy="0" r="4.5" fill="#f0b429" stroke="#0b1018" stroke-width="1.6" opacity="0" />
      <circle id="mc-dot2" cx="0" cy="0" r="3.5" fill="#38bdf8" stroke="#0b1018" stroke-width="1.4" opacity="0" />
    `;
    legendHtml = `
      <span><span class="legend-dot" style="background:#56e37a;"></span>Золото (мы ведём)</span>
      <span><span class="legend-dot" style="background:#ff7b7b;"></span>Золото (враги ведут)</span>
      ${xpPts ? `<span><span class="legend-dot" style="background:#38bdf8;"></span>Опыт (XP)</span>` : ""}
    `;
  } else if (activeMode === "wr") {
    count = wr.length;
    const toX = (i) => padL + (i / Math.max(1, count - 1)) * plotW;
    const toY = (v) => padT + (1 - Math.max(0, Math.min(100, v)) / 100) * plotH;
    const midY = toY(50);

    const gridSvg = [100, 75, 50, 25, 0].map((gv) => {
      const y = toY(gv);
      const isMid = gv === 50;
      return `
        <line x1="${padL}" y1="${y.toFixed(1)}" x2="${w - padR}" y2="${y.toFixed(1)}" stroke="${isMid ? "#475569" : "#1e293b"}" stroke-width="${isMid ? 1.3 : 1}" ${isMid ? 'stroke-dasharray="4 4"' : ""} />
        <text x="${padL - 7}" y="${(y + 3.5).toFixed(1)}" text-anchor="end" fill="#7c8ea6" font-size="10">${gv}%</text>`;
    }).join("");

    const xStep = count > 45 ? 10 : 5;
    let xTicks = "";
    for (let m = 0; m < count; m += xStep) {
      const x = toX(m);
      xTicks += `<line x1="${x.toFixed(1)}" y1="${padT}" x2="${x.toFixed(1)}" y2="${padT + plotH}" stroke="#17202d" stroke-width="1" />
        <text x="${x.toFixed(1)}" y="${h - 8}" text-anchor="middle" fill="#7c8ea6" font-size="10">${m}м</text>`;
    }

    const pts = wr.map((v, i) => `${toX(i).toFixed(1)},${toY(v).toFixed(1)}`).join(" ");
    const areaPts = `${toX(0).toFixed(1)},${midY.toFixed(1)} ${pts} ${toX(count - 1).toFixed(1)},${midY.toFixed(1)}`;
    svgInner = `
      <defs>
        <linearGradient id="${uid}_pos" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="#2ea043" stop-opacity="0.45" />
          <stop offset="100%" stop-color="#2ea043" stop-opacity="0.04" />
        </linearGradient>
        <linearGradient id="${uid}_neg" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="#d9534f" stop-opacity="0.04" />
          <stop offset="100%" stop-color="#d9534f" stop-opacity="0.45" />
        </linearGradient>
        <clipPath id="${uid}_clip_pos"><rect x="${padL}" y="${padT}" width="${plotW}" height="${plotH / 2}" /></clipPath>
        <clipPath id="${uid}_clip_neg"><rect x="${padL}" y="${midY}" width="${plotW}" height="${plotH / 2}" /></clipPath>
      </defs>
      ${gridSvg}${xTicks}
      <polygon points="${areaPts}" fill="url(#${uid}_pos)" clip-path="url(#${uid}_clip_pos)" />
      <polygon points="${areaPts}" fill="url(#${uid}_neg)" clip-path="url(#${uid}_clip_neg)" />
      <polyline fill="none" stroke="#56e37a" stroke-width="2.3" points="${pts}" clip-path="url(#${uid}_clip_pos)" />
      <polyline fill="none" stroke="#ff7b7b" stroke-width="2.3" points="${pts}" clip-path="url(#${uid}_clip_neg)" />
      <line id="mc-cross" x1="0" y1="${padT}" x2="0" y2="${padT + plotH}" stroke="#94a3b8" stroke-width="1" stroke-dasharray="3 3" opacity="0" />
      <circle id="mc-dot1" cx="0" cy="0" r="4.5" fill="#f0b429" stroke="#0b1018" stroke-width="1.6" opacity="0" />
    `;
    legendHtml = `
      <span><span class="legend-dot" style="background:#56e37a;"></span>Шанс победы > 50%</span>
      <span><span class="legend-dot" style="background:#ff7b7b;"></span>Шанс победы < 50%</span>
    `;
  } else {
    count = Math.min(ok.length, ek.length);
    const maxK = Math.max(10, ...ok.slice(0, count), ...ek.slice(0, count));
    const ceilK = Math.ceil(maxK / 10) * 10;
    const toX = (i) => padL + (i / Math.max(1, count - 1)) * plotW;
    const toY = (v) => padT + (1 - v / ceilK) * plotH;

    const gridSvg = [ceilK, Math.round(ceilK * 0.75), Math.round(ceilK * 0.5), Math.round(ceilK * 0.25), 0].map((gv) => {
      const y = toY(gv);
      return `
        <line x1="${padL}" y1="${y.toFixed(1)}" x2="${w - padR}" y2="${y.toFixed(1)}" stroke="#1e293b" stroke-width="1" />
        <text x="${padL - 7}" y="${(y + 3.5).toFixed(1)}" text-anchor="end" fill="#7c8ea6" font-size="10">${gv}</text>`;
    }).join("");

    const xStep = count > 45 ? 10 : 5;
    let xTicks = "";
    for (let m = 0; m < count; m += xStep) {
      const x = toX(m);
      xTicks += `<line x1="${x.toFixed(1)}" y1="${padT}" x2="${x.toFixed(1)}" y2="${padT + plotH}" stroke="#17202d" stroke-width="1" />
        <text x="${x.toFixed(1)}" y="${h - 8}" text-anchor="middle" fill="#7c8ea6" font-size="10">${m}м</text>`;
    }

    const okPts = ok.slice(0, count).map((v, i) => `${toX(i).toFixed(1)},${toY(v).toFixed(1)}`).join(" ");
    const ekPts = ek.slice(0, count).map((v, i) => `${toX(i).toFixed(1)},${toY(v).toFixed(1)}`).join(" ");
    svgInner = `
      ${gridSvg}${xTicks}
      <polyline fill="none" stroke="#ff7b7b" stroke-width="2" stroke-opacity="0.85" points="${ekPts}" />
      <polyline fill="none" stroke="#56e37a" stroke-width="2.4" points="${okPts}" />
      <line id="mc-cross" x1="0" y1="${padT}" x2="0" y2="${padT + plotH}" stroke="#94a3b8" stroke-width="1" stroke-dasharray="3 3" opacity="0" />
      <circle id="mc-dot1" cx="0" cy="0" r="4.2" fill="#56e37a" stroke="#0b1018" stroke-width="1.5" opacity="0" />
      <circle id="mc-dot2" cx="0" cy="0" r="4.2" fill="#ff7b7b" stroke="#0b1018" stroke-width="1.5" opacity="0" />
    `;
    legendHtml = `
      <span><span class="legend-dot" style="background:#56e37a;"></span>Убийства нашей команды</span>
      <span><span class="legend-dot" style="background:#ff7b7b;"></span>Убийства врагов</span>
    `;
  }

  return `
    <div class="chart-box" id="match-chart-box">
      <div class="page-header" style="gap:8px;">
        <div class="pill-group">
          ${hasNw ? `<button type="button" class="pill-btn ${activeMode === "nw" ? "active" : ""}" data-mchart="nw">Золото и Опыт</button>` : ""}
          ${hasWr ? `<button type="button" class="pill-btn ${activeMode === "wr" ? "active" : ""}" data-mchart="wr">Шанс победы</button>` : ""}
          ${hasKills ? `<button type="button" class="pill-btn ${activeMode === "kills" ? "active" : ""}" data-mchart="kills">Убийства</button>` : ""}
        </div>
        <div class="chart-legend">${legendHtml}</div>
      </div>
      <div class="chart-svg-wrap" id="match-chart-wrap" data-mode="${activeMode}">
        <svg class="chart-svg" viewBox="0 0 ${w} ${h}" preserveAspectRatio="xMidYMid meet">
          ${svgInner}
          <rect id="mc-hit" x="${padL}" y="${padT}" width="${plotW}" height="${plotH}" fill="transparent" style="cursor:crosshair;" />
        </svg>
        <div class="chart-tooltip hidden" id="mc-tooltip"></div>
      </div>
      <div class="muted-label" style="font-size:11px;">Наведите курсор на график, чтобы увидеть точные показатели по минутам</div>
    </div>`;
}

function wireMatchChartHover(root, detail) {
  const wrap = root.querySelector("#match-chart-wrap");
  if (!wrap) return;
  const mode = wrap.dataset.mode || "nw";
  const hit = wrap.querySelector("#mc-hit");
  const cross = wrap.querySelector("#mc-cross");
  const dot1 = wrap.querySelector("#mc-dot1");
  const dot2 = wrap.querySelector("#mc-dot2");
  const tip = wrap.querySelector("#mc-tooltip");
  if (!hit || !cross || !tip) return;

  const nw = detail.nw_leads || [];
  const xp = detail.xp_leads || [];
  const wr = detail.win_rates || [];
  const okRaw = detail.our_kills_by_min || [];
  const ekRaw = detail.enemy_kills_by_min || [];
  const toCum = (arr) => {
    if (!arr.length) return [];
    const isNonDec = arr.every((v, i) => i === 0 || v >= arr[i - 1]);
    if (isNonDec && arr[arr.length - 1] >= 12) return arr;
    let s = 0;
    return arr.map((v) => (s += Number(v || 0)));
  };
  const ok = toCum(okRaw);
  const ek = toCum(ekRaw);
  const count = mode === "nw" ? nw.length : (mode === "wr" ? wr.length : Math.min(ok.length, ek.length));
  if (count < 2) return;

  const w = 680, h = 230, padL = 48, padR = 16, padT = 20, padB = 28;
  const plotW = w - padL - padR;
  const plotH = h - padT - padB;
  const midY = padT + plotH / 2;

  const rawMax = Math.max(4000, ...nw.map(Math.abs), ...xp.map(Math.abs));
  const stepK = rawMax <= 10000 ? 5000 : rawMax <= 25000 ? 10000 : 15000;
  const maxVal = Math.ceil(rawMax / stepK) * stepK;
  const ceilK = Math.ceil(Math.max(10, ...ok.slice(0, count), ...ek.slice(0, count)) / 10) * 10;

  const updateAtClientX = (clientX) => {
    const rect = hit.getBoundingClientRect();
    const rel = Math.max(0, Math.min(1, (clientX - rect.left) / Math.max(1, rect.width)));
    const idx = Math.round(rel * (count - 1));
    const xSvg = padL + (idx / Math.max(1, count - 1)) * plotW;

    cross.setAttribute("x1", xSvg.toFixed(1));
    cross.setAttribute("x2", xSvg.toFixed(1));
    cross.setAttribute("opacity", "1");

    const lines = [`<b>${idx}:00</b>`];
    if (mode === "nw") {
      const y1 = midY - (nw[idx] / maxVal) * (plotH / 2);
      dot1?.setAttribute("cx", xSvg.toFixed(1));
      dot1?.setAttribute("cy", y1.toFixed(1));
      dot1?.setAttribute("opacity", "1");
      lines.push(`Золото: <b style="color:${nw[idx] >= 0 ? "#56e37a" : "#ff7b7b"}">${fmtSignedK(nw[idx])}</b>`);
      if (xp.length === count) {
        const y2 = midY - (xp[idx] / maxVal) * (plotH / 2);
        dot2?.setAttribute("cx", xSvg.toFixed(1));
        dot2?.setAttribute("cy", y2.toFixed(1));
        dot2?.setAttribute("opacity", "1");
        lines.push(`Опыт: <b style="color:#38bdf8">${fmtSignedK(xp[idx])}</b>`);
      }
      if (wr[idx] !== undefined) lines.push(`Шанс победы: <b>${Math.round(wr[idx])}%</b>`);
    } else if (mode === "wr") {
      const y1 = padT + (1 - Math.max(0, Math.min(100, wr[idx])) / 100) * plotH;
      dot1?.setAttribute("cx", xSvg.toFixed(1));
      dot1?.setAttribute("cy", y1.toFixed(1));
      dot1?.setAttribute("opacity", "1");
      lines.push(`Шанс победы: <b style="color:${wr[idx] >= 50 ? "#56e37a" : "#ff7b7b"}">${Math.round(wr[idx])}%</b>`);
      if (nw[idx] !== undefined) lines.push(`Золото: <b>${fmtSignedK(nw[idx])}</b>`);
    } else {
      const y1 = padT + (1 - ok[idx] / ceilK) * plotH;
      const y2 = padT + (1 - ek[idx] / ceilK) * plotH;
      dot1?.setAttribute("cx", xSvg.toFixed(1));
      dot1?.setAttribute("cy", y1.toFixed(1));
      dot1?.setAttribute("opacity", "1");
      dot2?.setAttribute("cx", xSvg.toFixed(1));
      dot2?.setAttribute("cy", y2.toFixed(1));
      dot2?.setAttribute("opacity", "1");
      lines.push(`Мы: <b style="color:#56e37a">${ok[idx]}</b> · Враги: <b style="color:#ff7b7b">${ek[idx]}</b>`);
    }
    tip.innerHTML = lines.join(" &nbsp;·&nbsp; ");
    tip.classList.remove("hidden");
  };

  hit.addEventListener("mousemove", (e) => updateAtClientX(e.clientX));
  hit.addEventListener("touchmove", (e) => { if (e.touches[0]) updateAtClientX(e.touches[0].clientX); }, { passive: true });
  hit.addEventListener("mouseleave", () => {
    cross.setAttribute("opacity", "0");
    dot1?.setAttribute("opacity", "0");
    dot2?.setAttribute("opacity", "0");
    tip.classList.add("hidden");
  });
}

function buildMatchTotalsHtml(detail) {
  const tt = detail.team_totals;
  if (!tt) return "";
  const tug = (label, a, b, fmt = (x) => String(x)) => {
    const sum = Math.max(1, a + b);
    const pA = Math.round((a / sum) * 100);
    return `
      <div class="tug-card">
        <div class="muted-label" style="font-size:11px;">${label}</div>
        <div style="display:flex;justify-content:space-between;font-size:12.5px;font-weight:800;">
          <span class="text-green">${fmt(a)}</span>
          <span class="text-red">${fmt(b)}</span>
        </div>
        <div class="tug-bar">
          <div class="tug-left" style="width:${pA}%;"></div>
          <div class="tug-right" style="width:${100 - pA}%;"></div>
        </div>
      </div>`;
  };
  const fk = (v) => `${(v / 1000).toFixed(1)}k`;
  return `
    <div class="grid-5">
      ${tug("Счёт убийств", tt.our_kills, tt.enemy_kills)}
      ${tug("Общий NetWorth", tt.our_nw, tt.enemy_nw, fk)}
      ${tug("Урон по героям", tt.our_hdmg, tt.enemy_hdmg, fk)}
      ${tug("Урон по вышкам", tt.our_tdmg, tt.enemy_tdmg, fk)}
      <div class="tug-card">
        <div class="muted-label" style="font-size:11px;">Пик / Просадка NW</div>
        <div style="font-size:12px;font-weight:800;">
          <span class="text-green">${fmtSignedK(tt.peak_nw)}</span> <span class="muted-label">(${tt.peak_min}м)</span>
        </div>
        <div style="font-size:11.5px;font-weight:700;">
          <span class="text-red">${fmtSignedK(tt.trough_nw)}</span> <span class="muted-label">(${tt.trough_min}м)</span>
        </div>
      </div>
    </div>`;
}

function buildMatchScoreboardHtml(detail) {
  const allP = [...(detail.allies || []), ...(detail.enemies || [])];
  if (!allP.length) return "";
  const maxHdmg = Math.max(1, ...allP.map((p) => p.hero_damage || 0));
  const maxTdmg = Math.max(1, ...allP.map((p) => p.tower_damage || 0));
  const posShort = { POSITION_1: "Pos 1", POSITION_2: "Pos 2", POSITION_3: "Pos 3", POSITION_4: "Pos 4", POSITION_5: "Pos 5" };

  const sbGetters = {
    hero: (p) => p.alias_name || p.persona_name || p.hero_name,
    kda: (p) => (p.kills + p.assists) / Math.max(1, p.deaths),
    networth: (p) => p.networth || 0,
    gpm: (p) => p.gpm || 0,
    lh: (p) => p.last_hits || 0,
    hdmg: (p) => p.hero_damage || 0,
    tdmg: (p) => p.tower_damage || 0,
    imp: (p) => p.imp || 0,
  };
  const sortedAllies = sortList(detail.allies || [], state.sort.scoreboard, sbGetters);
  const sortedEnemies = sortList(detail.enemies || [], state.sort.scoreboard, sbGetters);

  const renderRows = (list, isAlly) => list.map((p) => {
    const hdPct = Math.round(((p.hero_damage || 0) / maxHdmg) * 100);
    const tdPct = Math.round(((p.tower_damage || 0) / maxTdmg) * 100);
    return `
      <tr class="${p.is_our_stack ? "selected-row" : ""}">
        <td>
          <div class="hero-cell">
            <img class="hero-icon-sm" src="${esc(p.hero_icon)}" alt="${esc(p.hero_name)}" />
            <div style="min-width:0;">
              <div class="fw-700" style="font-size:12px;${p.is_our_stack ? "color:var(--gold);" : ""}">${esc(isAlly ? (p.alias_name || p.persona_name) : (p.persona_name || p.alias_name))}</div>
              <div class="muted-label" style="font-size:10.5px;">${esc(p.hero_name)}${posShort[p.position] ? ` · ${posShort[p.position]}` : ""}</div>
            </div>
          </div>
        </td>
        <td class="fw-700" style="white-space:nowrap;">${p.kills} / <span class="text-red">${p.deaths}</span> / ${p.assists}</td>
        <td class="text-gold fw-700" style="white-space:nowrap;">${((p.networth || 0) / 1000).toFixed(1)}k</td>
        <td style="white-space:nowrap;">${p.gpm || 0} / <span class="muted-label">${p.xpm || 0}</span></td>
        <td style="white-space:nowrap;">${p.last_hits || 0} / <span class="muted-label">${p.denies || 0}</span></td>
        <td class="metric-bar-cell">
          <div style="font-size:11.5px;font-weight:700;">${((p.hero_damage || 0) / 1000).toFixed(1)}k</div>
          <div class="metric-bar-track"><div class="metric-bar-fill" style="width:${hdPct}%;background:#ff8b5c;"></div></div>
        </td>
        <td class="metric-bar-cell">
          <div style="font-size:11.5px;font-weight:700;">${((p.tower_damage || 0) / 1000).toFixed(1)}k</div>
          <div class="metric-bar-track"><div class="metric-bar-fill" style="width:${tdPct}%;background:#f0b429;"></div></div>
        </td>
        <td class="fw-800 ${p.imp >= 0 ? "text-green" : "text-red"}">${p.imp >= 0 ? "+" : ""}${p.imp}</td>
        <td>
          <div style="display:flex;gap:3px;flex-wrap:nowrap;">
            ${(p.items || []).slice(0, 6).map((it) => `<img class="item-icon-sm" src="${esc(it.icon)}" alt="" />`).join("")}
          </div>
        </td>
      </tr>`;
  }).join("");

  return `
    <div id="match-scoreboard-wrap" style="display:flex;flex-direction:column;gap:8px;">
      <div class="page-header">
        <div class="fw-700" style="font-size:13px;">Полная статистика матча (10 игроков)</div>
        <span class="muted-label" style="font-size:11px;">Клик по заголовку колонки — сортировка внутри команд</span>
      </div>
      <div class="data-table-wrap">
        <table class="data-table">
          <thead>
            <tr>
              ${sortTh("scoreboard", "hero", "Игрок / Герой", "asc")}
              ${sortTh("scoreboard", "kda", "K / D / A")}
              ${sortTh("scoreboard", "networth", "NW")}
              ${sortTh("scoreboard", "gpm", "GPM / XPM")}
              ${sortTh("scoreboard", "lh", "LH / DN")}
              ${sortTh("scoreboard", "hdmg", "Урон героям")}
              ${sortTh("scoreboard", "tdmg", "Вышки")}
              ${sortTh("scoreboard", "imp", "IMP")}
              <th>Сборка</th>
            </tr>
          </thead>
          <tbody>
            <tr><td colspan="9" style="background:rgba(46,160,67,0.12);color:#56e37a;font-weight:800;font-size:11.5px;padding:6px 12px;">НАША КОМАНДА (${detail.team_totals?.our_kills ?? 0} убийств · Средний GPM ${detail.team_totals?.our_avg_gpm ?? 0})</td></tr>
            ${renderRows(sortedAllies, true)}
            <tr><td colspan="9" style="background:rgba(217,83,79,0.12);color:#ff7b7b;font-weight:800;font-size:11.5px;padding:6px 12px;">ВРАГИ (${detail.team_totals?.enemy_kills ?? 0} убийств · Средний GPM ${detail.team_totals?.enemy_avg_gpm ?? 0})</td></tr>
            ${renderRows(sortedEnemies, false)}
          </tbody>
        </table>
      </div>
    </div>`;
}

function buildRollingWrChartHtml(charts) {
  const pts = charts?.rolling_wr || [];
  if (pts.length < 3) {
    return `<div class="chart-box"><div class="fw-700">Динамика винрейта команды</div><div class="muted-label" style="padding:20px;text-align:center;">Недостаточно матчей для графика динамики</div></div>`;
  }
  const w = 560, h = 215, padL = 42, padR = 14, padT = 18, padB = 26;
  const plotW = w - padL - padR;
  const plotH = h - padT - padB;
  const toX = (i) => padL + (i / Math.max(1, pts.length - 1)) * plotW;
  const toY = (v) => padT + (1 - Math.max(0, Math.min(100, v)) / 100) * plotH;
  const midY = toY(50);

  const gridSvg = [100, 75, 50, 25, 0].map((gv) => {
    const y = toY(gv);
    const isMid = gv === 50;
    return `
      <line x1="${padL}" y1="${y.toFixed(1)}" x2="${w - padR}" y2="${y.toFixed(1)}" stroke="${isMid ? "#475569" : "#1e293b"}" stroke-width="${isMid ? 1.3 : 1}" ${isMid ? 'stroke-dasharray="4 4"' : ""} />
      <text x="${padL - 6}" y="${(y + 3.5).toFixed(1)}" text-anchor="end" fill="#7c8ea6" font-size="10">${gv}%</text>`;
  }).join("");

  const polyPts = pts.map((p, i) => `${toX(i).toFixed(1)},${toY(p.wr).toFixed(1)}`).join(" ");
  const areaPts = `${toX(0).toFixed(1)},${midY.toFixed(1)} ${polyPts} ${toX(pts.length - 1).toFixed(1)},${midY.toFixed(1)}`;
  const last = pts[pts.length - 1];

  return `
    <div class="chart-box">
      <div class="page-header">
        <div>
          <div class="fw-700" style="font-size:14px;">Динамика винрейта (скользящее окно ${charts.window_size} игр)</div>
          <div class="muted-label">Хронологически от старых матчей к последним · Текущее окно: <b style="color:${wrColor(last.wr).txt}">${last.wr.toFixed(0)}%</b></div>
        </div>
      </div>
      <div class="chart-svg-wrap" id="rolling-wr-wrap">
        <svg class="chart-svg" viewBox="0 0 ${w} ${h}" preserveAspectRatio="xMidYMid meet">
          <defs>
            <linearGradient id="rwr_pos" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stop-color="#2ea043" stop-opacity="0.45" />
              <stop offset="100%" stop-color="#2ea043" stop-opacity="0.04" />
            </linearGradient>
            <linearGradient id="rwr_neg" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stop-color="#d9534f" stop-opacity="0.04" />
              <stop offset="100%" stop-color="#d9534f" stop-opacity="0.45" />
            </linearGradient>
            <clipPath id="rwr_clip_pos"><rect x="${padL}" y="${padT}" width="${plotW}" height="${plotH / 2}" /></clipPath>
            <clipPath id="rwr_clip_neg"><rect x="${padL}" y="${midY}" width="${plotW}" height="${plotH / 2}" /></clipPath>
          </defs>
          ${gridSvg}
          <text x="${padL}" y="${h - 7}" fill="#7c8ea6" font-size="10">Матч #${pts[0].idx}</text>
          <text x="${padL + plotW / 2}" y="${h - 7}" text-anchor="middle" fill="#7c8ea6" font-size="10">Матч #${pts[Math.floor(pts.length / 2)].idx}</text>
          <text x="${w - padR}" y="${h - 7}" text-anchor="end" fill="#7c8ea6" font-size="10">Матч #${last.idx} (свежий)</text>
          <polygon points="${areaPts}" fill="url(#rwr_pos)" clip-path="url(#rwr_clip_pos)" />
          <polygon points="${areaPts}" fill="url(#rwr_neg)" clip-path="url(#rwr_clip_neg)" />
          <polyline fill="none" stroke="#56e37a" stroke-width="2.2" points="${polyPts}" clip-path="url(#rwr_clip_pos)" />
          <polyline fill="none" stroke="#ff7b7b" stroke-width="2.2" points="${polyPts}" clip-path="url(#rwr_clip_neg)" />
          <line id="rwr-cross" x1="0" y1="${padT}" x2="0" y2="${padT + plotH}" stroke="#94a3b8" stroke-width="1" stroke-dasharray="3 3" opacity="0" />
          <circle id="rwr-dot" cx="0" cy="0" r="4.5" fill="#f0b429" stroke="#0b1018" stroke-width="1.6" opacity="0" />
          <rect id="rwr-hit" x="${padL}" y="${padT}" width="${plotW}" height="${plotH}" fill="transparent" style="cursor:crosshair;" />
        </svg>
        <div class="chart-tooltip hidden" id="rwr-tooltip"></div>
      </div>
    </div>`;
}

function wireRollingWrHover(root, charts) {
  const wrap = root.querySelector("#rolling-wr-wrap");
  const pts = charts?.rolling_wr || [];
  if (!wrap || pts.length < 3) return;
  const hit = wrap.querySelector("#rwr-hit");
  const cross = wrap.querySelector("#rwr-cross");
  const dot = wrap.querySelector("#rwr-dot");
  const tip = wrap.querySelector("#rwr-tooltip");

  const w = 560, h = 215, padL = 42, padR = 14, padT = 18, padB = 26;
  const plotW = w - padL - padR;
  const plotH = h - padT - padB;

  const update = (clientX) => {
    const rect = hit.getBoundingClientRect();
    const rel = Math.max(0, Math.min(1, (clientX - rect.left) / Math.max(1, rect.width)));
    const i = Math.round(rel * (pts.length - 1));
    const p = pts[i];
    const xSvg = padL + (i / Math.max(1, pts.length - 1)) * plotW;
    const ySvg = padT + (1 - Math.max(0, Math.min(100, p.wr)) / 100) * plotH;
    cross.setAttribute("x1", xSvg.toFixed(1));
    cross.setAttribute("x2", xSvg.toFixed(1));
    cross.setAttribute("opacity", "1");
    dot.setAttribute("cx", xSvg.toFixed(1));
    dot.setAttribute("cy", ySvg.toFixed(1));
    dot.setAttribute("opacity", "1");
    tip.innerHTML = `<b>Матч #${p.idx}</b> (${p.is_victory ? '<span style="color:#56e37a">WIN</span>' : '<span style="color:#ff7b7b">LOSS</span>'}) · WR за ${p.window} игр: <b style="color:${wrColor(p.wr).txt}">${p.wr.toFixed(0)}%</b>`;
    tip.classList.remove("hidden");
  };

  hit.addEventListener("mousemove", (e) => update(e.clientX));
  hit.addEventListener("touchmove", (e) => { if (e.touches[0]) update(e.touches[0].clientX); }, { passive: true });
  hit.addEventListener("mouseleave", () => {
    cross.setAttribute("opacity", "0");
    dot.setAttribute("opacity", "0");
    tip.classList.add("hidden");
  });
}

function buildDurationBarChartHtml(buckets) {
  if (!buckets?.length) return "";
  const w = 500, h = 215, padL = 38, padR = 12, padT = 24, padB = 42;
  const plotW = w - padL - padR;
  const plotH = h - padT - padB;
  const toY = (v) => padT + (1 - Math.max(0, Math.min(100, v)) / 100) * plotH;
  const colW = plotW / buckets.length;
  const barW = Math.min(54, colW * 0.56);

  const gridSvg = [100, 75, 50, 25, 0].map((gv) => {
    const y = toY(gv);
    const isMid = gv === 50;
    return `
      <line x1="${padL}" y1="${y.toFixed(1)}" x2="${w - padR}" y2="${y.toFixed(1)}" stroke="${isMid ? "#64748b" : "#1e293b"}" stroke-width="${isMid ? 1.3 : 1}" ${isMid ? 'stroke-dasharray="4 4"' : ""} />
      <text x="${padL - 6}" y="${(y + 3.5).toFixed(1)}" text-anchor="end" fill="#7c8ea6" font-size="10">${gv}%</text>`;
  }).join("");

  const barsSvg = buckets.map((b, i) => {
    const cx = padL + i * colW + colW / 2;
    const x = cx - barW / 2;
    const y = b.games ? toY(b.wr) : padT + plotH;
    const bh = Math.max(b.games ? 4 : 0, (padT + plotH) - y);
    const col = !b.games ? "#334155" : b.wr >= 53 ? "#2ea043" : b.wr < 47 ? "#d9534f" : "#38bdf8";
    const txtCol = !b.games ? "#64748b" : b.wr >= 53 ? "#56e37a" : b.wr < 47 ? "#ff7b7b" : "#7dd3fc";
    return `
      <rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${barW.toFixed(1)}" height="${bh.toFixed(1)}" rx="5" fill="${col}" fill-opacity="0.88" />
      <text x="${cx.toFixed(1)}" y="${(y - 6).toFixed(1)}" text-anchor="middle" fill="${txtCol}" font-size="11.5" font-weight="800">${b.games ? Math.round(b.wr) + "%" : "—"}</text>
      <text x="${cx.toFixed(1)}" y="${(h - 22).toFixed(1)}" text-anchor="middle" fill="#cbd5e1" font-size="11" font-weight="700">${esc(b.label)}</text>
      <text x="${cx.toFixed(1)}" y="${(h - 8).toFixed(1)}" text-anchor="middle" fill="#7c8ea6" font-size="10">${b.games} игр</text>
    `;
  }).join("");

  return `
    <div class="chart-box">
      <div>
        <div class="fw-700" style="font-size:14px;">Винрейт по длительности матчей (темп команды)</div>
        <div class="muted-label">На какой стадии игры команда побеждает чаще всего</div>
      </div>
      <div class="chart-svg-wrap">
        <svg class="chart-svg" viewBox="0 0 ${w} ${h}" preserveAspectRatio="xMidYMid meet">
          ${gridSvg}${barsSvg}
        </svg>
      </div>
    </div>`;
}

async function renderMatches(view) {
  const qs = `scope=${encodeURIComponent(state.matchesScope)}&steam_id=${state.matchesSteamId}&game_mode=${encodeURIComponent(state.matchesMode)}&limit=${state.matchesLimit}`;
  const listData = await api(`/api/matches?${qs}`);

  const roster = state.bootstrap.roster || [];
  const scopeVal = state.matchesScope === "PLAYER" ? `PLAYER:${state.matchesSteamId}` : state.matchesScope;
  const shownTxt = listData.shown < listData.total_in_db
    ? `Показано: ${listData.shown} (в БД: ${listData.total_in_db})`
    : `Матчей в БД: ${listData.shown}`;

  let detail = null;
  let analyticsCharts = null;
  let bodyHtml = "";
  if (state.matchesSubview === "list") {
    const sortedMatches = sortList(listData.matches || [], state.sort.matchesList, {
      date: (m) => m.start_timestamp || m.match_id,
      result: (m) => (m.is_victory ? 1 : 0),
      stack: (m) => m.stack_size || 0,
      verdict: (m) => m.verdict_tag || "",
      duration: (m) => m.duration_seconds || 0,
    });
    if (!state.matchesSelectedId || !sortedMatches.some((m) => m.match_id === state.matchesSelectedId)) {
      state.matchesSelectedId = sortedMatches[0]?.match_id || 0;
    }
    detail = state.matchesSelectedId ? await api(`/api/matches/${state.matchesSelectedId}`) : null;
    bodyHtml = `
      <div class="matches-split">
        <div class="data-table-wrap" style="max-height:76vh;overflow-y:auto;">
          <table class="data-table">
            <thead>
              <tr>
                ${sortTh("matchesList", "result", "Итог")}
                ${sortTh("matchesList", "stack", "Кто играл")}
                ${sortTh("matchesList", "verdict", "Вердикт", "asc")}
                <th>Линии</th>
                ${sortTh("matchesList", "duration", "Длит.")}
              </tr>
            </thead>
            <tbody>
              ${sortedMatches.map((m) => `
                <tr class="${m.match_id === state.matchesSelectedId ? "selected-row" : ""}" data-match-id="${m.match_id}">
                  <td class="fw-800 ${m.is_victory ? "text-green" : "text-red"}">${m.is_victory ? "WIN" : "LOSS"}</td>
                  <td style="max-width:110px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;" title="${esc(m.who_played)}">${m.stack_size >= 2 ? `(${m.stack_size}) ` : ""}${esc(m.who_played)}</td>
                  <td style="font-size:11.5px;">${esc(m.verdict_tag)}</td>
                  <td style="white-space:nowrap;">
                    <span class="lane-pill lp-${m.lanes.easy}" title="Easy: ${LANE_RU[m.lanes.easy]}">${LANE_SHORT[m.lanes.easy]}</span>
                    <span class="lane-pill lp-${m.lanes.mid}" title="Mid: ${LANE_RU[m.lanes.mid]}">${LANE_SHORT[m.lanes.mid]}</span>
                    <span class="lane-pill lp-${m.lanes.hard}" title="Hard: ${LANE_RU[m.lanes.hard]}">${LANE_SHORT[m.lanes.hard]}</span>
                  </td>
                  <td class="text-muted">${fmtDur(m.duration_seconds)}</td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>

        <div class="card" style="display:flex;flex-direction:column;gap:13px;">
          ${detail ? `
            <div class="page-header">
              <div>
                <div class="section-title" style="color:${detail.is_victory ? "#56e37a" : "#ff7b7b"};">
                  ${detail.is_victory ? "ПОБЕДА" : "ПОРАЖЕНИЕ"} · ${esc(detail.report.verdict_tag)}
                </div>
                <div class="muted-label">Матч #${detail.match_id} · ${detail.team_is_radiant ? "Свет (Radiant)" : "Тьма (Dire)"} · ${fmtDur(detail.duration_seconds)} · ${esc(detail.actual_rank)} · ${esc(detail.report.verdict_reason)}</div>
              </div>
              <div style="display:flex;gap:8px;align-items:center;">
                ${detail.team_totals ? `<div class="chip" style="text-align:center;padding:5px 11px;"><div class="muted-label" style="font-size:10.5px;">Счёт</div><div class="fw-800"><span class="text-green">${detail.team_totals.our_kills}</span> : <span class="text-red">${detail.team_totals.enemy_kills}</span></div></div>` : ""}
                ${detail.draft_wr_pct ? `<div class="chip" style="text-align:center;padding:5px 11px;"><div class="muted-label" style="font-size:10.5px;">Драфт</div><div class="fw-800" style="color:${wrColor(detail.draft_wr_pct).txt}">${detail.draft_wr_pct.toFixed(0)}%</div></div>` : ""}
              </div>
            </div>

            <div class="match-teams-wrap">
              <div class="match-team-row">
                ${detail.allies.map((p) => `
                  <div class="match-p-col ${p.is_our_stack ? "our-stack" : ""}">
                    <img class="match-p-hero" src="${esc(p.hero_icon)}" alt="${esc(p.hero_name)}" />
                    <div class="p-nick" title="${esc(p.alias_name)}">${esc(p.alias_name)}</div>
                    <div>${p.kills}/${p.deaths}/${p.assists}</div>
                    <div class="${p.imp >= 0 ? "text-green" : "text-red"} fw-700">IMP ${p.imp >= 0 ? "+" : ""}${p.imp}</div>
                    ${p.award === "MVP" ? `<span class="mvp-tag">MVP</span>` : ""}
                    <div style="display:flex;flex-wrap:wrap;gap:2px;justify-content:center;margin-top:2px;">
                      ${p.items.slice(0, 6).map((it) => `<img class="item-icon-sm" src="${esc(it.icon)}" alt="" />`).join("")}
                    </div>
                  </div>
                `).join("")}
              </div>
              <div class="match-vs-sep">VS</div>
              <div class="match-team-row">
                ${detail.enemies.map((p) => `
                  <div class="match-p-col">
                    <img class="match-p-hero" src="${esc(p.hero_icon)}" alt="${esc(p.hero_name)}" />
                    <div class="p-nick" title="${esc(p.persona_name || p.alias_name)}">${esc(p.persona_name || p.alias_name)}</div>
                    <div>${p.kills}/${p.deaths}/${p.assists}</div>
                    <div class="${p.imp >= 0 ? "text-green" : "text-red"}">IMP ${p.imp >= 0 ? "+" : ""}${p.imp}</div>
                  </div>
                `).join("")}
              </div>
            </div>

            ${buildMatchTotalsHtml(detail)}

            <div class="grid-3">
              <div class="chip"><span class="muted-label">Easy Lane (Pos 1+5):</span> <span class="fw-700">${LANE_RU[detail.lanes.easy]}</span></div>
              <div class="chip"><span class="muted-label">Mid Lane (Pos 2):</span> <span class="fw-700">${LANE_RU[detail.lanes.mid]}</span></div>
              <div class="chip"><span class="muted-label">Hard Lane (Pos 3+4):</span> <span class="fw-700">${LANE_RU[detail.lanes.hard]}</span></div>
            </div>

            ${buildMatchChartHtml(detail, state.matchChartMode)}

            <div class="grid-4">
              ${detail.report.stages.map((st) => `
                <div class="chip" style="border-left:3px solid ${st.status === "good" ? "#2ea043" : st.status === "bad" ? "#dc3545" : "#475569"};">
                  <div class="muted-label">${esc(st.name)}</div>
                  <div class="fw-800">${esc(st.summary)}</div>
                </div>
              `).join("")}
            </div>

            ${detail.report.mistakes?.length ? `
              <div style="display:flex;flex-direction:column;gap:5px;">
                <div class="fw-700" style="font-size:12.5px;">Ключевые моменты, дуэли 10 игроков и ошибки матча</div>
                ${detail.report.mistakes.map((mk) => {
                  const bg = mk.severity === "high" ? "#3b171b" : mk.severity === "good" ? "#133624" : mk.severity === "info" ? "#162736" : "#2d2412";
                  const col = mk.severity === "high" ? "#ff7b7b" : mk.severity === "good" ? "#56e37a" : mk.severity === "info" ? "#7dd3fc" : "#f0b429";
                  return `
                  <div class="chip" style="padding:7px 10px;font-size:12px;">
                    <span class="badge" style="background:${bg};color:${col};margin-right:8px;">${esc(mk.category)}</span>
                    <span>${esc(mk.text)}</span>
                  </div>`;
                }).join("")}
              </div>` : ""}

            ${buildMatchScoreboardHtml(detail)}
          ` : `<div class="muted-label">Выберите матч слева.</div>`}
        </div>
      </div>`;
  } else {
    const anData = await api(`/api/matches/analytics/team?${qs}`);
    const an = anData.analytics;
    const hyp = anData.factors;
    analyticsCharts = anData.charts || {};
    const side = analyticsCharts.side_split || {};
    const extra = analyticsCharts.summary_extra || {};
    const topHeroesRaw = analyticsCharts.top_heroes || [];
    const topHeroes = sortList(topHeroesRaw, state.sort.topHeroes, {
      games: (h) => h.games,
      wr: (h) => h.wr,
      imp: (h) => h.avg_imp,
      kda: (h) => h.kda,
    });
    const roleOverrides = anData.role_overrides || {};
    const profiles = sortList(an.player_profiles || [], state.sort.playerProfiles, {
      player_name: (p) => p.player_name,
      role: (p) => p.main_position || p.main_role_label,
      matches: (p) => p.matches,
      win_rate: (p) => p.win_rate,
      avg_imp: (p) => p.avg_imp,
      avg_kda: (p) => p.avg_kda || 0,
      avg_dpm: (p) => p.avg_dpm || 0,
      gpm_diff: (p) => (p.avg_gpm_diff_vs_opp !== null && p.avg_gpm_diff_vs_opp !== undefined ? p.avg_gpm_diff_vs_opp : -9999),
      avg_deaths: (p) => p.avg_deaths,
      avg_kp_pct: (p) => p.avg_kp_pct,
    });
    const sortedFactors = sortList(hyp.rows || [], state.sort.factors, {
      factor_name: (r) => r.factor_name,
      effect: (r) => Math.abs(r.effect_value || 0),
      confidence: (r) => r.confidence_pct || 0,
      verdict: (r) => (r.status === "significant" ? 3 : r.status === "nominal" ? 2 : 1),
    });
    if (!state.matchesSelectedPlayerSid || !profiles.some((p) => p.steam_account_id === state.matchesSelectedPlayerSid)) {
      state.matchesSelectedPlayerSid = profiles[0]?.steam_account_id || 0;
    }
    const selProf = profiles.find((p) => p.steam_account_id === state.matchesSelectedPlayerSid) || profiles[0];
    const throwPct = an.losses ? Math.round((an.throw_count / an.losses) * 100) : 0;

    const ROLE_CHOICES = [
      ["POSITION_1", "Carry (Pos 1)"],
      ["POSITION_2", "Mid (Pos 2)"],
      ["POSITION_3", "Offlane (Pos 3)"],
      ["POSITION_4", "Soft Support (Pos 4)"],
      ["POSITION_5", "Hard Support (Pos 5)"],
      ["AUTO", "Авто (по матчам)"],
    ];
    const roleSelectHtml = (sid, fallbackPos) => {
      const cur = roleOverrides[String(sid)] || fallbackPos || "AUTO";
      return `<select class="role-select" data-role-player="${sid}" aria-label="Роль игрока">
        ${ROLE_CHOICES.map(([val, lbl]) => `<option value="${val}" ${cur === val ? "selected" : ""}>${lbl}</option>`).join("")}
      </select>`;
    };

    bodyHtml = `
      <div class="grid-4">
        <div class="card"><div class="kpi-title">Винрейт выборки</div><div class="kpi-value" style="color:${wrColor(an.win_rate).txt}">${an.win_rate.toFixed(1)}%</div><div class="kpi-sub">${an.wins}В – ${an.losses}П (${an.total_matches} игр)</div></div>
        <div class="card"><div class="kpi-title">Винрейт 5-стака</div><div class="kpi-value text-cyan">${an.five_stack_matches ? an.five_stack_wr.toFixed(1) + "%" : "—"}</div><div class="kpi-sub">5-стак: ${an.five_stack_matches} · Пати 2–4: ${an.party_small_matches} (${an.party_small_wr.toFixed(0)}%)</div></div>
        <div class="card"><div class="kpi-title">Сливы перевеса (Throw)</div><div class="kpi-value text-red">${an.throw_count} (${throwPct}%)</div><div class="kpi-sub">Из ${an.losses} поражений · Камбэков: ${an.comeback_count}</div></div>
        <div class="card"><div class="kpi-title">Реализация перевеса (+4k NW)</div><div class="kpi-value" style="color:${!an.lead_4k_games ? "var(--text-muted)" : an.lead_4k_conversion_pct >= 80 ? "#56e37a" : an.lead_4k_conversion_pct < 65 ? "#ff7b7b" : "#f0b429"}">${an.lead_4k_games ? an.lead_4k_conversion_pct.toFixed(0) + "%" : "—"}</div><div class="kpi-sub">Довели ${an.lead_4k_wins} из ${an.lead_4k_games} · 10–25м: ${fmtSignedK(an.avg_midgame_nw_wins)} / ${fmtSignedK(an.avg_midgame_nw_losses)}</div></div>
      </div>

      <!-- Extended Team Statistics Strip -->
      <div class="grid-4">
        <div class="card">
          <div class="kpi-title">Сторона: Свет vs Тьма</div>
          <div class="kpi-value" style="font-size:18px;">
            <span class="text-green">${side.radiant_games ? side.radiant_wr.toFixed(0) + "%" : "—"}</span>
            <span class="muted-label" style="font-size:14px;"> vs </span>
            <span class="text-red">${side.dire_games ? side.dire_wr.toFixed(0) + "%" : "—"}</span>
          </div>
          <div class="kpi-sub">Свет: ${side.radiant_games || 0} игр · Тьма: ${side.dire_games || 0} игр</div>
        </div>
        <div class="card">
          <div class="kpi-title">Средняя длительность</div>
          <div class="kpi-value" style="font-size:18px;">${extra.avg_dur_sec ? fmtDur(extra.avg_dur_sec) : "—"}</div>
          <div class="kpi-sub">Поб: ${fmtDur(extra.avg_dur_win_sec)} · Пор: ${fmtDur(extra.avg_dur_loss_sec)}</div>
        </div>
        <div class="card">
          <div class="kpi-title">Перевес NW к 10-й минуте</div>
          <div class="kpi-value" style="font-size:18px;">
            <span class="text-green">${extra.avg_nw10_win !== null && extra.avg_nw10_win !== undefined ? fmtSignedK(extra.avg_nw10_win) : "—"}</span>
            <span class="muted-label" style="font-size:14px;"> / </span>
            <span class="text-red">${extra.avg_nw10_loss !== null && extra.avg_nw10_loss !== undefined ? fmtSignedK(extra.avg_nw10_loss) : "—"}</span>
          </div>
          <div class="kpi-sub">Средний NW@10м в победах / поражениях</div>
        </div>
        <div class="card">
          <div class="kpi-title">Средний счёт и IMP команды</div>
          <div class="kpi-value" style="font-size:18px;">${extra.avg_our_kills ?? 0} – ${extra.avg_enemy_kills ?? 0}</div>
          <div class="kpi-sub">Средний IMP: <b class="${(extra.avg_imp || 0) >= 0 ? "text-green" : "text-red"}">${(extra.avg_imp || 0) >= 0 ? "+" : ""}${extra.avg_imp ?? 0}</b> · Макс: ${fmtDur(extra.longest_sec)}</div>
        </div>
      </div>

      <!-- Visual Team Charts (Rolling WR Trend + Winrate by Duration) -->
      <div class="grid-2">
        ${buildRollingWrChartHtml(analyticsCharts)}
        ${buildDurationBarChartHtml(analyticsCharts.duration_buckets)}
      </div>

      ${topHeroes.length ? `
        <div class="card" style="display:flex;flex-direction:column;gap:10px;">
          <div class="page-header">
            <div>
              <div class="section-title">Топ героев команды в выборке</div>
              <span class="muted-label">Чаще всего пикались нашими игроками за выбранный период</span>
            </div>
            <div class="filter-field">
              <label class="muted-label" for="m-tophero-sort">Сортировка:</label>
              <select id="m-tophero-sort" class="select-input">
                <option value="games" ${state.sort.topHeroes.key === "games" ? "selected" : ""}>По играм ↓</option>
                <option value="wr" ${state.sort.topHeroes.key === "wr" ? "selected" : ""}>По винрейту ↓</option>
                <option value="imp" ${state.sort.topHeroes.key === "imp" ? "selected" : ""}>По IMP ↓</option>
                <option value="kda" ${state.sort.topHeroes.key === "kda" ? "selected" : ""}>По KDA ↓</option>
              </select>
            </div>
          </div>
          <div class="grid-4">
            ${topHeroes.map((h) => `
              <div class="top-hero-card">
                <img class="hero-icon-lg" src="${esc(h.icon)}" alt="${esc(h.hero_name)}" />
                <div style="min-width:0;flex:1;">
                  <div class="fw-700" style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${esc(h.hero_name)}</div>
                  <div style="font-size:12px;font-weight:800;color:${wrColor(h.wr).txt};">${h.wr.toFixed(0)}% WR <span class="muted-label" style="font-weight:600;">(${h.wins}В–${h.games - h.wins}П)</span></div>
                  <div class="muted-label" style="font-size:11px;">KDA ${h.kda} · IMP ${h.avg_imp >= 0 ? "+" : ""}${h.avg_imp}</div>
                </div>
              </div>
            `).join("")}
          </div>
        </div>` : ""}

      <div class="grid-2-asym">
        <div class="card" style="display:flex;flex-direction:column;gap:8px;">
          <div class="section-title">Куда уходят поражения (${an.losses})</div>
          ${an.loss_reasons.map(([tag, cnt, pct]) => `
            <div>
              <div style="display:flex;justify-content:space-between;font-size:12px;margin-bottom:3px;">
                <span>${esc(tag)}</span><span class="muted-label">${cnt} игр (${pct.toFixed(0)}%)</span>
              </div>
              <div class="bar-track"><div class="bar-fill" style="width:${Math.min(100, pct * 1.4)}%;background:#ff6b6b;"></div></div>
            </div>
          `).join("")}
          ${an.duo_stats?.length ? `
            <div style="border-top:1px solid var(--border-soft);padding-top:8px;margin-top:4px;">
              <div class="fw-700 text-cyan" style="font-size:12px;margin-bottom:5px;">Связки игроков (Дуо WR)</div>
              ${an.duo_stats.map(([pair, mc, pwr]) => `
                <div style="display:flex;justify-content:space-between;font-size:12px;padding:2px 0;">
                  <span>${esc(pair)}</span>
                  <span class="fw-700" style="color:${pwr >= 55 ? "#56e37a" : pwr < 45 ? "#ff7b7b" : "#f0b429"}">${pwr.toFixed(0)}% (${mc} игр)</span>
                </div>
              `).join("")}
            </div>` : ""}
        </div>

        <div class="card" style="display:flex;flex-direction:column;gap:8px;">
          <div class="page-header">
            <div class="section-title">Точки роста каждого игрока команды</div>
            <span class="muted-label">Роль можно сменить прямо в таблице · клик по строке → тир-лист ошибок</span>
          </div>
          <div class="data-table-wrap">
            <table class="data-table">
              <thead>
                <tr>
                  ${sortTh("playerProfiles", "player_name", "Игрок", "asc")}
                  ${sortTh("playerProfiles", "role", "Роль (нормы)", "asc")}
                  ${sortTh("playerProfiles", "matches", "Игры")}
                  ${sortTh("playerProfiles", "win_rate", "WR %")}
                  ${sortTh("playerProfiles", "avg_imp", "IMP")}
                  ${sortTh("playerProfiles", "avg_kda", "KDA")}
                  ${sortTh("playerProfiles", "avg_dpm", "DPM (доля)")}
                  ${sortTh("playerProfiles", "gpm_diff", "GPM vs виз.")}
                  ${sortTh("playerProfiles", "avg_kp_pct", "KP %")}
                  <th>Главная точка роста</th>
                </tr>
              </thead>
              <tbody>
                ${profiles.map((p) => {
                  const gd = p.avg_gpm_diff_vs_opp;
                  const xd = p.avg_xpm_diff_vs_opp;
                  const gdTxt = gd !== null && gd !== undefined ? `${gd > 0 ? "+" : ""}${gd}` : "—";
                  const gdCls = gd !== null && gd !== undefined ? (gd >= 15 ? "text-green" : gd <= -15 ? "text-red" : "") : "text-muted";
                  const xdTitle = xd !== null && xd !== undefined ? `XPM vs визави: ${xd > 0 ? "+" : ""}${xd}` : "";
                  return `
                  <tr class="${p.steam_account_id === selProf?.steam_account_id ? "selected-row" : ""}" data-an-player="${p.steam_account_id}">
                    <td class="fw-700">${esc(p.player_name)}</td>
                    <td>${roleSelectHtml(p.steam_account_id, p.main_position)}</td>
                    <td>${p.matches}</td>
                    <td class="fw-700" style="color:${wrColor(p.win_rate).txt}">${p.win_rate.toFixed(0)}%</td>
                    <td class="fw-700 ${p.avg_imp >= 0 ? "text-green" : "text-red"}">${p.avg_imp >= 0 ? "+" : ""}${p.avg_imp.toFixed(1)}</td>
                    <td title="Смертей/игру: ${p.avg_deaths.toFixed(1)} (${p.avg_deaths_per_min?.toFixed(2) ?? "0.00"}/м)">${(p.avg_kda || 0).toFixed(2)}</td>
                    <td>${p.avg_dpm || 0} <span class="muted-label">(${(p.avg_dmg_share_pct || 0).toFixed(0)}%)</span></td>
                    <td class="fw-700 ${gdCls}" title="${esc(xdTitle)}">${gdTxt}</td>
                    <td>${p.avg_kp_pct.toFixed(0)}%</td>
                    <td class="fw-700 ${p.top_mistake.startsWith("[S]") ? "text-red" : p.top_mistake === "Стабильная игра" ? "text-green" : "text-gold"}">${esc(p.top_mistake)}</td>
                  </tr>`;
                }).join("")}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      ${selProf ? `
        <div class="card" style="display:flex;flex-direction:column;gap:10px;">
          <div class="page-header">
            <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;">
              <div class="section-title">Разбор игрока: ${esc(selProf.player_name)}</div>
              ${roleSelectHtml(selProf.steam_account_id, selProf.main_position)}
            </div>
            <span class="muted-label">${selProf.matches} игр (${selProf.wins}В – ${selProf.matches - selProf.wins}П · WR ${selProf.win_rate.toFixed(1)}%) · Ориентиры откалиброваны под выбранную роль</span>
          </div>
          <div class="grid-5">
            ${selProf.metric_comparisons.map((mc) => `
              <div class="chip">
                <div class="muted-label">${esc(mc.label)}</div>
                <div class="fw-800" style="font-size:16px;color:${mc.status === "good" ? "#56e37a" : mc.status === "bad" ? "#ff7b7b" : "var(--text-strong)"};">${esc(mc.player_value)}</div>
                <div class="muted-label" style="font-size:11px;">${esc(mc.benchmark_text)}</div>
              </div>
            `).join("")}
          </div>
          <div class="fw-700" style="font-size:12.5px;margin-top:2px;">Тир-лист самых частых ошибок и точек роста</div>
          <div style="display:flex;flex-direction:column;gap:7px;">
            ${selProf.error_tier_list.length ? selProf.error_tier_list.map((ti) => `
              <div class="err-row t-${esc(ti.tier)}">
                <span class="badge err-tier-${esc(ti.tier)}">${esc(ti.tier)}</span>
                <div style="flex:1;">
                  <div style="display:flex;gap:10px;align-items:center;flex-wrap:wrap;">
                    <span class="fw-700">${esc(ti.category)}</span>
                    <span class="muted-label">${ti.rate_pct.toFixed(0)}% игр (${ti.count} из ${ti.eligible_matches})</span>
                    ${ti.delta_wr !== null ? `<span class="fw-700" style="color:${ti.delta_wr <= -15 ? "#ff7b7b" : "#f0b429"};font-size:11.5px;">Винрейт: ${ti.wr_without_error?.toFixed(0)}% → ${ti.wr_with_error?.toFixed(0)}% (${ti.delta_wr >= 0 ? "+" : ""}${ti.delta_wr.toFixed(0)}%)</span>` : ""}
                  </div>
                  <div class="muted-label" style="margin-top:2px;">${esc(ti.evidence_text)}</div>
                </div>
              </div>
            `).join("") : `<div class="text-green fw-700">Системных провалов для роли ${esc(selProf.main_role_label)} не выявлено!</div>`}
          </div>
        </div>` : ""}

      ${hyp.lane_summary?.length ? `
        <div class="card">
          <div class="page-header" style="margin-bottom:10px;">
            <div class="section-title">Статистика линий команды (с учётом стороны Radiant / Dire)</div>
            <span class="muted-label">Easy Lane = Pos 1 + 5 · Mid Lane = Pos 2 · Hard Lane = Pos 3 + 4</span>
          </div>
          <div class="grid-3">
            ${hyp.lane_summary.map((ls) => `
              <div class="chip">
                <div style="display:flex;justify-content:space-between;margin-bottom:4px;">
                  <span class="fw-700">${esc(ls.lane_label)}</span>
                  <span class="fw-800" style="color:${ls.lane_win_pct >= 50 ? "#56e37a" : ls.lane_win_pct < 35 ? "#ff7b7b" : "#f0b429"}">${ls.lane_win_pct.toFixed(0)}% побед линии</span>
                </div>
                <div class="muted-label">Линия: ${ls.lane_won}В – ${ls.lane_tied}Н – ${ls.lane_lost}П (всего ${ls.games} игр)</div>
                <div style="font-size:11.5px;margin-top:4px;font-weight:600;">Выиграли линию → WR матча ${ls.match_wr_when_won?.toFixed(0) ?? "—"}% · Проиграли → ${ls.match_wr_when_lost?.toFixed(0) ?? "—"}%</div>
              </div>
            `).join("")}
          </div>
        </div>` : ""}

      <div class="card" style="display:flex;flex-direction:column;gap:10px;">
        <div class="page-header">
          <div class="section-title">Что реально влияет на победы и поражения</div>
          <span class="muted-label">Выборка: ${hyp.sample_matches} игр (${hyp.wins}В – ${hyp.losses}П)</span>
        </div>
        <div class="fw-700 text-green">${esc(hyp.headline)}</div>
        ${hyp.takeaways?.length ? `
          <div class="grid-3">
            ${hyp.takeaways.map(([lvl, head, body]) => `
              <div class="takeaway-${esc(lvl)}">
                <div class="fw-800" style="font-size:12.5px;margin-bottom:4px;color:${lvl === "danger" ? "#ff7b7b" : lvl === "good" ? "#56e37a" : lvl === "warn" ? "#f0b429" : "#94a3b8"}">${esc(head)}</div>
                <div style="font-size:11.5px;">${esc(body)}</div>
              </div>
            `).join("")}
          </div>` : ""}
        <div class="data-table-wrap">
          <table class="data-table">
            <thead>
              <tr>
                ${sortTh("factors", "factor_name", "Что проверяем", "asc")}
                <th>Когда фактор есть / Поб.</th>
                <th>Без фактора / Пор.</th>
                ${sortTh("factors", "effect", "Влияние")}
                ${sortTh("factors", "confidence", "Уверенность (p / q)")}
                ${sortTh("factors", "verdict", "Вердикт")}
              </tr>
            </thead>
            <tbody>
              ${sortedFactors.map((r) => `
                <tr title="${esc(r.plain_explanation)}">
                  <td style="color:${r.status === "significant" ? "var(--text-strong)" : r.status === "nominal" ? "#fde68a" : "var(--muted)"}">${esc(r.factor_name)}</td>
                  <td>${esc(r.group_a_label)}</td>
                  <td>${esc(r.group_b_label)}</td>
                  <td class="fw-700" style="color:${r.effect_value <= -20 ? "#ff7b7b" : r.effect_value >= 0.35 || r.effect_value >= 20 ? "#56e37a" : "var(--text)"}">${esc(r.effect_label)}</td>
                  <td style="color:${r.status === "significant" ? "#56e37a" : r.status === "nominal" ? "#f0b429" : "#64748b"}">${r.confidence_pct}% (p=${r.p_value.toFixed(3)}, q=${r.q_value.toFixed(3)})</td>
                  <td class="fw-700" style="color:${r.status === "significant" ? "#56e37a" : r.status === "nominal" ? "#f0b429" : "#64748b"}">${esc(r.verdict_text)}</td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      </div>`;
  }

  const presetParts = state.matchesImportPreset.split(":").map(Number);
  view.innerHTML = `
    <div class="page-header">
      <div>
        <div class="section-title">Матчи и разбор игр команды</div>
        <div class="muted-label">${shownTxt} · Побед: ${listData.wins} (${listData.win_rate.toFixed(1)}%) · Пати: ${listData.party_count} · Обновлено: ${esc(listData.last_sync)}</div>
      </div>
      <div class="toolbar-row">
        <div class="pill-group">
          <button class="pill-btn ${state.matchesSubview === "list" ? "active" : ""}" data-msub="list">Разбор матчей</button>
          <button class="pill-btn ${state.matchesSubview === "analytics" ? "active" : ""}" data-msub="analytics">Ошибки команды</button>
        </div>
        <select id="m-import-preset" class="select-input">
          <option value="500:1:2" ${state.matchesImportPreset === "500:1:2" ? "selected" : ""}>500 матчей · команда</option>
          <option value="100:1:2" ${state.matchesImportPreset === "100:1:2" ? "selected" : ""}>100 матчей · команда</option>
          <option value="250:1:2" ${state.matchesImportPreset === "250:1:2" ? "selected" : ""}>250 матчей · команда</option>
          <option value="1000:1:2" ${state.matchesImportPreset === "1000:1:2" ? "selected" : ""}>1000 матчей · команда</option>
          <option value="200:1:5" ${state.matchesImportPreset === "200:1:5" ? "selected" : ""}>200 матчей · 5-стак</option>
          <option value="30:0:1" ${state.matchesImportPreset === "30:0:1" ? "selected" : ""}>30 свежих · все игры</option>
        </select>
        <button id="m-sync-btn" class="btn btn-primary">Загрузить ${presetParts[0]} матчей</button>
      </div>
    </div>

    <div class="card toolbar-row">
      <div class="filter-field">
        <label class="muted-label" for="m-scope-sel">Игрок:</label>
        <select id="m-scope-sel" class="select-input">
          <option value="ALL" ${scopeVal === "ALL" ? "selected" : ""}>Вся команда</option>
          <option value="PARTY" ${scopeVal === "PARTY" ? "selected" : ""}>Только пати (2+ своих)</option>
          <option value="STACK5" ${scopeVal === "STACK5" ? "selected" : ""}>Строго 5-стак (5 своих)</option>
          ${roster.map((r) => `<option value="PLAYER:${r.steam_account_id}" ${scopeVal === `PLAYER:${r.steam_account_id}` ? "selected" : ""}>${r.slot ? `POS ${r.slot} · ` : ""}${esc(r.custom_name)}</option>`).join("")}
        </select>
      </div>
      <div class="filter-field">
        <label class="muted-label" for="m-mode-sel">Режим:</label>
        <select id="m-mode-sel" class="select-input">
          ${state.bootstrap.game_modes.map((g) => `<option value="${esc(g.code)}" ${state.matchesMode === g.code ? "selected" : ""}>${esc(g.label)}</option>`).join("")}
          <option value="ALL" ${state.matchesMode === "ALL" ? "selected" : ""}>Все режимы</option>
        </select>
      </div>
      <div class="filter-field">
        <label class="muted-label" for="m-limit-sel">Выборка:</label>
        <select id="m-limit-sel" class="select-input">
          ${[[2000, "Все в БД"], [10, "Последние 10"], [30, "Последние 30"], [50, "Последние 50"], [100, "Последние 100"], [200, "Последние 200"], [250, "Последние 250"], [500, "Последние 500"]].map(([v, l]) => `<option value="${v}" ${state.matchesLimit === v ? "selected" : ""}>${l}</option>`).join("")}
        </select>
      </div>
    </div>

    ${bodyHtml}
  `;

  view.querySelectorAll("[data-msub]").forEach((b) => b.addEventListener("click", () => { state.matchesSubview = b.dataset.msub; renderMatches(view); }));
  view.querySelector("#m-scope-sel").addEventListener("change", (e) => {
    const v = e.target.value;
    if (v.startsWith("PLAYER:")) { state.matchesScope = "PLAYER"; state.matchesSteamId = Number(v.split(":")[1]); }
    else { state.matchesScope = v; state.matchesSteamId = 0; }
    renderMatches(view);
  });
  view.querySelector("#m-mode-sel").addEventListener("change", (e) => { state.matchesMode = e.target.value; renderMatches(view); });
  view.querySelector("#m-limit-sel").addEventListener("change", (e) => { state.matchesLimit = Number(e.target.value); renderMatches(view); });
  view.querySelector("#m-import-preset").addEventListener("change", (e) => {
    state.matchesImportPreset = e.target.value;
    const n = Number(e.target.value.split(":")[0]);
    view.querySelector("#m-sync-btn").textContent = `Загрузить ${n} матчей`;
  });
  view.querySelector("#m-sync-btn").addEventListener("click", async (e) => {
    const [target, teamOnly, minPl] = state.matchesImportPreset.split(":").map(Number);
    state.matchesLimit = target;
    if (teamOnly && minPl >= 5) state.matchesScope = "STACK5";
    e.target.disabled = true;
    e.target.textContent = "Загрузка...";
    try {
      const rep = await api("/api/sync/matches", {
        method: "POST",
        body: JSON.stringify({ target_matches: target, team_only: !!teamOnly, min_team_players: minPl }),
      });
      toast(rep.message, rep.ok ? "ok" : "err");
      await renderMatches(view);
    } catch (err) { toast(err.message, "err"); }
  });
  view.querySelectorAll("[data-match-id]").forEach((tr) => {
    tr.addEventListener("click", () => { state.matchesSelectedId = Number(tr.dataset.matchId); renderMatches(view); });
  });
  const bindMatchChart = () => {
    if (!detail) return;
    wireMatchChartHover(view, detail);
    view.querySelectorAll("[data-mchart]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.matchChartMode = btn.dataset.mchart;
        const box = view.querySelector("#match-chart-box");
        if (box) {
          box.outerHTML = buildMatchChartHtml(detail, state.matchChartMode);
          bindMatchChart();
        }
      });
    });
  };
  bindMatchChart();
  if (analyticsCharts) wireRollingWrHover(view, analyticsCharts);
  wireSortHeaders(view, "matchesList", () => renderMatches(view));
  wireSortHeaders(view, "playerProfiles", () => renderMatches(view));
  wireSortHeaders(view, "factors", () => renderMatches(view));
  const bindScoreboardSort = () => {
    wireSortHeaders(view, "scoreboard", () => {
      const sb = view.querySelector("#match-scoreboard-wrap");
      if (sb && detail) {
        sb.outerHTML = buildMatchScoreboardHtml(detail);
        bindScoreboardSort();
      }
    });
  };
  bindScoreboardSort();
  view.querySelector("#m-tophero-sort")?.addEventListener("change", (e) => {
    state.sort.topHeroes = { key: e.target.value, dir: "desc" };
    renderMatches(view);
  });
  view.querySelectorAll("[data-an-player]").forEach((tr) => {
    tr.addEventListener("click", (e) => {
      if (e.target.closest("select")) return;
      state.matchesSelectedPlayerSid = Number(tr.dataset.anPlayer);
      renderMatches(view);
    });
  });
  view.querySelectorAll("[data-role-player]").forEach((sel) => {
    sel.addEventListener("click", (e) => e.stopPropagation());
    sel.addEventListener("change", async (e) => {
      e.stopPropagation();
      const sid = Number(sel.dataset.rolePlayer);
      const position = sel.value;
      try {
        await api("/api/matches/analytics/role", {
          method: "PATCH",
          body: JSON.stringify({ steam_account_id: sid, position }),
        });
        state.matchesSelectedPlayerSid = sid;
        toast("Роль и ориентиры игрока пересчитаны!");
        await renderMatches(view);
      } catch (err) {
        toast(err.message, "err");
      }
    });
  });
}

// ------------------------------------------------------------------
// 5. DRAFT SIMULATOR 9000
// ------------------------------------------------------------------
async function renderDraft(view) {
  const roster = state.bootstrap.roster || [];
  const bySlot = new Map(roster.filter((m) => m.slot >= 1 && m.slot <= 5).map((m) => [m.slot, m]));

  // Auto-seed from team picks if completely empty
  const hasAny = Object.values(state.draftAllies).some((v) => v > 0);
  if (!hasAny) {
    for (let s = 1; s <= 5; s++) {
      const m = bySlot.get(s);
      if (m?.selected_hero_id) state.draftAllies[s] = m.selected_hero_id;
    }
  }

  const enemySlotsPayload = {};
  for (let i = 0; i < 5; i++) {
    if (Number(state.draftEnemies[i] || 0) > 0) enemySlotsPayload[i + 1] = Number(state.draftEnemies[i]);
  }
  const evalRes = await api("/api/draft/evaluate", {
    method: "POST",
    body: JSON.stringify({
      game_mode: state.gameMode,
      ally_slots: state.draftAllies,
      enemy_slots: enemySlotsPayload,
      enemy_hero_ids: state.draftEnemies.filter((x) => x > 0),
    }),
  });
  const ev = evalRes.empty ? null : evalRes.evaluation;
  const pred = evalRes.prediction;
  const perHeroBySlot = new Map((ev?.pick_reports || []).map((x) => [x.slot, x]));
  const enemyBySlot = new Map((ev?.enemy_comparison?.enemy_picks || []).map((x) => [x.slot, x]));

  const playerOpts = (slot) => {
    const curSid = bySlot.get(slot)?.steam_account_id || 0;
    return roster.map((m) => {
      const tag = m.slot === slot ? m.custom_name : (m.slot ? `${m.custom_name} (${ROLE_META[m.slot].name})` : `${m.custom_name} (Запас)`);
      return `<option value="${m.steam_account_id}" ${m.steam_account_id === curSid ? "selected" : ""}>${esc(tag)}</option>`;
    }).join("") + `<option value="0" ${curSid === 0 ? "selected" : ""}>— Свободный слот —</option>`;
  };

  view.innerHTML = `
    <div class="page-header">
      <div class="section-title" style="color:#fb7185;">Draft Simulator 9000</div>
      <button id="d-sync-matchups" class="btn btn-primary">Загрузить синергии (1 запрос)</button>
    </div>

    <div class="toolbar-row">
      <span class="muted-label">Критерий рандома:</span>
      <select id="d-rand-mode" class="select-input">
        ${state.bootstrap.random_modes.map((rm) => `<option value="${esc(rm.code)}" ${rm.code === state.draftRandomMode ? "selected" : ""}>${esc(rm.label)}</option>`).join("")}
      </select>
      <button type="button" id="d-rand-allies" class="btn btn-cyan">Рандом драфт</button>
      <button type="button" id="d-recommend-btn" class="btn btn-gold">Подобрать пик</button>
      <div style="margin-left:auto;display:flex;gap:8px;flex-wrap:wrap;">
        <button type="button" id="d-open-roster" class="btn">Состав команды</button>
        <button type="button" id="d-clear" class="btn btn-ghost">Очистить</button>
      </div>
    </div>

    <!-- Quick Hero Search (like Team tab, for all 5 Ally + 5 Enemy slots) -->
    <div class="card draft-search-card">
      <div class="toolbar-row">
        <span class="fw-700" style="font-size:12.5px;">Поиск героя:</span>
        <input id="d-hero-search" class="text-input" placeholder="Введите имя (Void, Пудж, AM, Dazzle...) и Enter..." value="${esc(state.draftSearch)}" style="flex:1;min-width:200px;" autocomplete="off" />
        <select id="d-search-target" class="select-input" title="Куда поставить героя при клике или Enter">
          <option value="" ${!state.draftSearchTarget ? "selected" : ""}>Куда: Авто (свободный слот)</option>
          ${[1, 2, 3, 4, 5].map((s) => `<option value="ally:${s}" ${state.draftSearchTarget === `ally:${s}` ? "selected" : ""}>Наш POS ${s} · ${ROLE_META[s].name}</option>`).join("")}
          ${[0, 1, 2, 3, 4].map((i) => `<option value="enemy:${i}" ${state.draftSearchTarget === `enemy:${i}` ? "selected" : ""}>Враг POS ${i + 1} · ${ROLE_META[i + 1].name}</option>`).join("")}
        </select>
        <button type="button" id="d-search-clear" class="btn btn-sm btn-ghost ${state.draftSearch ? "" : "hidden"}">✕</button>
      </div>
      <div id="d-hero-search-results" class="draft-search-results ${state.draftSearch ? "" : "hidden"}"></div>
    </div>

    <!-- 5 Ally Cards (Honest 16:9 Esports Portraits — ZERO Cropping) -->
    <div class="grid-5">
      ${[1, 2, 3, 4, 5].map((slot) => {
        const r = ROLE_META[slot];
        const hid = Number(state.draftAllies[slot] || 0);
        const h = state.heroesById.get(hid);
        const sp = perHeroBySlot.get(slot);
        const isRecActive = !!(state.draftRecData && state.draftRecSlot === slot);
        return `
          <div class="draft-slot" style="--role-accent:${r.accent};${isRecActive ? "border-color:#f0b429;box-shadow:0 0 0 1px rgba(240,180,41,0.55);" : ""}">
            <div style="display:flex;align-items:center;justify-content:space-between;gap:6px;">
              <div style="min-width:0;flex:1;">
                <div style="font-size:11px;font-weight:800;color:${r.accent};letter-spacing:0.3px;">POS ${slot} · ${r.name}</div>
                <select class="select-input" data-draft-player="${slot}" style="width:100%;padding:4px 7px;margin-top:3px;font-weight:700;">
                  ${playerOpts(slot)}
                </select>
              </div>
              <button type="button" class="btn btn-sm btn-cyan" data-rec-slot="${slot}" title="Подобрать 5 лучших героев на эту позицию">Топ-5</button>
            </div>
            <div class="draft-portrait-wrap ${sp?.role_fit_status === "terrible" ? "terrible" : ""} ${state.draftSearchTarget === `ally:${slot}` ? "pick-target" : ""}" data-pick-target="ally:${slot}" title="Клик → быстро найти героя для POS ${slot}">
              ${h ? `
                <img class="draft-portrait-img" src="${esc(h.icon)}" alt="${esc(h.label)}" />
                <div class="draft-portrait-scrim"></div>
                <div class="draft-portrait-caption">
                  <span class="draft-portrait-name">${esc(h.label)}</span>
                  ${sp?.meta_tier ? `<span class="badge tier-${esc(sp.meta_tier)}">${esc(sp.meta_tier)}</span>` : ""}
                </div>
              ` : `<div class="draft-portrait-empty">Выберите героя</div>`}
            </div>
            <select class="select-input" data-ally-slot="${slot}" style="width:100%;">
              ${heroOptionsHtml(hid)}
            </select>
            <div class="muted-label" style="font-size:11.5px;display:flex;flex-direction:column;gap:2px;">
              ${sp ? `
                <div style="display:flex;justify-content:space-between;align-items:center;">
                  <b style="color:${sp.personal_matches >= 35 ? "#56e37a" : "#ff7b7b"}">${sp.personal_matches > 0 ? `${Math.round(sp.personal_wr)}% · ${sp.personal_matches} игр` : "0 игр"}</b>
                  <span>Мета ${sp.meta_wr ? sp.meta_wr.toFixed(1) + "%" : "—"}</span>
                </div>
                ${sp.role_fit_status === "terrible" ? `<div class="text-red fw-700">Непрофильный на ${r.name}</div>` : ""}
              ` : "<span>Пик не выбран</span>"}
            </div>
          </div>`;
      }).join("")}
    </div>

    <!-- Enemy 5-Card Positional Board (Honest 16:9 Portraits + Roles & Threat) -->
    <div class="enemy-panel">
      <div class="page-header">
        <div>
          <span class="fw-800 text-red" style="font-size:13.5px;">Пик врага по позициям (Pos 1–5)</span>
          ${ev?.enemy_comparison ? `<span class="badge" style="margin-left:8px;background:#1c2533;color:${ev.enemy_comparison.enemy_draft_score >= 68 ? "#ff7b7b" : ev.enemy_comparison.enemy_draft_score < 50 ? "#56e37a" : "#f0b429"};border:1px solid var(--border);">Сила драфта врага: ${ev.enemy_comparison.enemy_draft_score}/100 · ${esc(ev.enemy_comparison.enemy_draft_label)}</span>` : ""}
        </div>
        <div class="toolbar-row">
          <button type="button" id="d-rand-enemies" class="btn btn-sm btn-rose">Рандом врагов</button>
          <button type="button" id="d-clear-enemies" class="btn btn-sm btn-ghost">Сброс врагов</button>
        </div>
      </div>
      <div class="enemy-grid">
        ${[0, 1, 2, 3, 4].map((idx) => {
          const slot = idx + 1;
          const r = ROLE_META[slot];
          const ehid = Number(state.draftEnemies[idx] || 0);
          const eh = state.heroesById.get(ehid);
          const ep = enemyBySlot.get(slot);
          return `
            <div class="enemy-card" style="border-top:2px solid ${r.accent};">
              <div style="display:flex;justify-content:space-between;align-items:center;font-size:10.5px;font-weight:800;color:${r.accent};">
                <span>POS ${slot} · ${r.name}</span>
                ${ep?.meta_tier ? `<span class="badge tier-${esc(ep.meta_tier)}" style="padding:1px 6px;font-size:10px;">${esc(ep.meta_tier)}</span>` : ""}
              </div>
              <div class="enemy-portrait-wrap ${ep?.role_fit_status === "terrible" ? "terrible" : ""} ${state.draftSearchTarget === `enemy:${idx}` ? "pick-target" : ""}" data-pick-target="enemy:${idx}" title="Клик → быстро найти врага для POS ${slot}">
                ${eh ? `
                  <img class="draft-portrait-img" src="${esc(eh.icon)}" alt="${esc(eh.label)}" />
                  <div class="draft-portrait-scrim"></div>
                  <div class="draft-portrait-caption">
                    <span class="draft-portrait-name" style="font-size:11.5px;">${esc(eh.label)}</span>
                  </div>
                ` : `<div class="draft-portrait-empty" style="font-size:11px;">${r.name}</div>`}
              </div>
              <select class="select-input" data-enemy-idx="${idx}" style="width:100%;padding:5px 7px;font-size:12px;">
                ${heroOptionsHtml(ehid, `— ${r.name} —`)}
              </select>
              <div class="muted-label" style="font-size:11px;display:flex;flex-direction:column;gap:2px;">
                ${ep ? `
                  <div style="display:flex;justify-content:space-between;align-items:center;">
                    <span>Мета ${ep.meta_wr ? ep.meta_wr.toFixed(1) + "%" : "—"}</span>
                    ${ep.vs_our_avg !== null ? `<b style="color:${ep.vs_our_avg >= 1.0 ? "#ff7b7b" : ep.vs_our_avg <= -1.0 ? "#56e37a" : "#94a3b8"}">${ep.vs_our_avg >= 1.0 ? `Опасен +${ep.vs_our_avg.toFixed(1)}%` : ep.vs_our_avg <= -1.0 ? `Контрим ${Math.abs(ep.vs_our_avg).toFixed(1)}%` : "Ровно"}</b>` : ""}
                  </div>
                  ${ep.role_fit_status === "terrible" ? `<div class="text-green fw-700">Непрофильный (мейн ${esc(ep.main_role_name)})</div>` : ""}
                ` : `<span>Слот врага свободен</span>`}
              </div>
            </div>`;
        }).join("")}
      </div>
    </div>

    <!-- Recommendations Panel -->
    ${state.draftRecData ? (() => {
      const wiz = !!state.draftRecWizard;
      const curSlot = Number(state.draftRecSlot || 1);
      const nextSlot = curSlot < 5 ? curSlot + 1 : 0;
      const curHeroInSlot = Number(state.draftAllies[curSlot] || 0);
      return `
      <div id="d-rec-panel" class="card" style="display:flex;flex-direction:column;gap:10px;${wiz ? "border-color:rgba(240,180,41,0.55);" : ""}">
        <div class="page-header" style="gap:8px;flex-wrap:wrap;">
          <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;">
            ${wiz ? `<span class="badge" style="background:#332810;color:#f0b429;border:1px solid rgba(240,180,41,0.45);padding:3px 9px;font-weight:800;">Шаг ${curSlot} из 5</span>` : ""}
            <span class="section-title">Рекомендации на ${esc(state.draftRecData.target_role_name)} (${esc(state.draftRecData.player_name)})</span>
            <div class="pill-group">
              ${[1, 2, 3, 4, 5].map((s) => `<button type="button" class="pill-btn ${curSlot === s ? "active" : ""}" data-rec-tab="${s}">${ROLE_META[s].name}</button>`).join("")}
            </div>
          </div>
          <div class="toolbar-row" style="gap:6px;">
            ${wiz && nextSlot ? `<button type="button" id="d-skip-rec" class="btn btn-sm">Пропустить → ${ROLE_META[nextSlot].name}</button>` : ""}
            <button type="button" id="d-close-rec" class="btn btn-ghost btn-sm">Скрыть</button>
          </div>
        </div>
        <div class="grid-5">
          ${(state.draftRecData.recommendations || []).map((rec) => {
            const isCurrent = curHeroInSlot === Number(rec.hero_id);
            const btnLabel = wiz
              ? (nextSlot ? `Выбрать → ${ROLE_META[nextSlot].name}` : "Выбрать и завершить")
              : `Выбрать на ${state.draftRecData.target_role_name}`;
            return `
            <div class="chip" style="display:flex;flex-direction:column;gap:6px;${isCurrent ? "border-color:rgba(88,196,220,0.65);" : ""}">
              <div class="hero-cell">
                <img class="hero-icon" src="${esc(rec.hero_icon)}" alt="" />
                <div style="min-width:0;flex:1;">
                  <div style="display:flex;align-items:center;gap:5px;flex-wrap:wrap;">
                    <span class="fw-700">${esc(rec.hero_name)}</span>
                    ${isCurrent ? `<span class="badge" style="background:#142d3b;color:#58c4dc;font-size:9.5px;padding:1px 5px;">Сейчас</span>` : ""}
                  </div>
                  <div class="text-green fw-700" style="font-size:11px;">Рейтинг ${rec.total_score}/100</div>
                </div>
              </div>
              <div class="muted-label" style="font-size:11px;">${rec.reasons?.slice(0, 2).map(esc).join(" · ") || "Подходит команде"}</div>
              <button type="button" class="btn btn-sm ${wiz ? "btn-gold" : "btn-cyan"}" data-apply-rec="${curSlot}:${rec.hero_id}" style="margin-top:auto;">${esc(btnLabel)}</button>
            </div>`;
          }).join("")}
        </div>
      </div>`;
    })() : ""}

    <!-- Vs Matchup Card (Positional Lanes + Enemy Synergies/Antisynergies + Good vs Bad) -->
    ${ev?.enemy_comparison ? (() => {
      const ec = ev.enemy_comparison;
      return `
      <div class="card" style="display:flex;flex-direction:column;gap:12px;">
        <div class="page-header">
          <div>
            <div class="section-title">Противостояние драфтов (Мы vs Враги)</div>
            ${ec.tactical_summary ? `<div class="muted-label">${esc(ec.tactical_summary)}</div>` : ""}
          </div>
          <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
            <span class="badge" style="background:#182433;color:#e6edf3;border:1px solid var(--border);padding:4px 10px;">
              Мы ${ev.pure_draft_score}/100 vs Враг ${ec.enemy_draft_score}/100
            </span>
            <span class="badge" style="background:${ec.matchup_score >= 58 ? "#133624" : ec.matchup_score < 46 ? "#3b171b" : "#332810"};color:${ec.matchup_score >= 58 ? "#56e37a" : ec.matchup_score < 46 ? "#ff7b7b" : "#f0b429"};padding:4px 10px;">
              Матчап ${ec.matchup_score}/100 · ${esc(ec.verdict_label)}
            </span>
          </div>
        </div>

        ${ec.lane_matchups?.length ? `
          <div>
            <div class="fw-700" style="font-size:12px;margin-bottom:6px;">Полейновый матчап (с учётом позиций 1–5 и офф-ролов)</div>
            <div class="grid-3">
              ${ec.lane_matchups.map((lm) => {
                const lDeltaStr = lm.laning_delta > 0 ? `+${lm.laning_delta}` : `${lm.laning_delta}`;
                const badgeBg = lm.score >= 70 ? "#0f3d23" : lm.verdict_level === "good" ? "#133624" : lm.score <= 30 ? "#4a1219" : lm.verdict_level === "bad" ? "#3b171b" : "#212a36";
                const badgeCol = lm.verdict_level === "good" ? "#56e37a" : lm.verdict_level === "bad" ? "#ff7b7b" : "#cbd5e1";
                return `
                <div class="chip" style="border-left:3px solid ${lm.verdict_level === "good" ? "#2ea043" : lm.verdict_level === "bad" ? "#dc3545" : "#475569"};display:flex;flex-direction:column;gap:4px;">
                  <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;">
                    <span class="fw-700" style="font-size:12px;">${esc(lm.lane_label.split(" (")[0])}</span>
                    <span class="badge" style="background:${badgeBg};color:${badgeCol};">${esc(lm.verdict_label)} · ${lm.score}%</span>
                  </div>
                  <div style="font-size:11.5px;">
                    <span class="text-green fw-700">${esc(lm.our_heroes.join(" + "))}</span>
                    <span class="muted-label"> vs </span>
                    <span class="text-red fw-700">${esc(lm.enemy_heroes.join(" + "))}</span>
                  </div>
                  <div class="muted-label" style="font-size:11px;">
                    ${lm.avg_vs_pct !== null ? `Матчап vs: ${lm.avg_vs_pct > 0 ? "+" : ""}${lm.avg_vs_pct.toFixed(1)}% · ` : ""}Лейнинг: ${lDeltaStr}
                  </div>
                  ${lm.note ? `<div style="font-size:11px;font-weight:700;color:${lm.verdict_level === "good" ? "#56e37a" : lm.verdict_level === "bad" ? "#ff7b7b" : "#f0b429"};">${esc(lm.note)}</div>` : ""}
                </div>`;
              }).join("")}
            </div>
          </div>` : ""}

        ${ec.stage_deltas?.length ? `
          <div class="grid-5">
            ${ec.stage_deltas.map(([stageLabel, ourScore, enemyScore, diff]) => `
              <div class="chip" style="padding:7px 10px;">
                <div class="muted-label">${esc(stageLabel)}</div>
                <div class="fw-800" style="color:${diff >= 4 ? "#56e37a" : diff <= -4 ? "#ff7b7b" : "var(--text-strong)"}">${ourScore} vs ${enemyScore} (${diff >= 0 ? "+" : ""}${diff})</div>
              </div>
            `).join("")}
          </div>` : ""}

        <div class="grid-2">
          <div class="takeaway-good" style="display:flex;flex-direction:column;gap:5px;">
            <div class="fw-800 text-green" style="font-size:12.5px;">Против чего наш драфт ХОРОШ</div>
            ${ec.good_against_enemy?.length
              ? ec.good_against_enemy.map((x) => `<div style="font-size:12px;">+ ${esc(x)}</div>`).join("")
              : `<div class="muted-label">Выраженного перевеса не найдено — игра решается исполнением.</div>`}
          </div>
          <div class="takeaway-danger" style="display:flex;flex-direction:column;gap:5px;">
            <div class="fw-800 text-red" style="font-size:12.5px;">Чем опасен драфт врага (наши риски)</div>
            ${ec.bad_against_enemy?.length
              ? ec.bad_against_enemy.map((x) => `<div style="font-size:12px;">− ${esc(x)}</div>`).join("")
              : `<div class="muted-label">Критических контрпиков и угроз со стороны врага не выявлено.</div>`}
          </div>
        </div>

        <div class="chip" style="display:flex;flex-direction:column;gap:8px;">
          <div class="page-header">
            <span class="fw-700" style="font-size:12.5px;">Профиль драфта врага</span>
            <span class="muted-label">Роли ${ec.enemy_role_fit_score}/100 · Синергия ${ec.enemy_synergy_score}/100 · Мета ${ec.enemy_meta_score}/100 · Рошан: ${esc(ec.enemy_roshan_label)} (${ec.enemy_roshan_score}/100)</span>
          </div>
          <div style="display:flex;flex-wrap:wrap;gap:6px;font-size:11.5px;">
            ${(ec.enemy_synergies || []).map((s) => `<span class="badge" style="background:#3b171b;color:#ff7b7b;padding:3px 8px;">Синергия врага: ${esc(s)}</span>`).join("")}
            ${(ec.enemy_antisynergies || []).map((s) => `<span class="badge" style="background:#133624;color:#56e37a;padding:3px 8px;">Антисинергия врага: ${esc(s)}</span>`).join("")}
            ${(ec.best_matchups || []).map((m) => `<span class="badge" style="background:#12291c;color:#56e37a;border:1px solid #24663c;padding:3px 8px;">${esc(m)}</span>`).join("")}
            ${(ec.worst_matchups || []).map((m) => `<span class="badge" style="background:#2a1419;color:#ff7b7b;border:1px solid #7d2833;padding:3px 8px;">${esc(m)}</span>`).join("")}
          </div>
        </div>
      </div>`;
    })() : ""}

    <!-- Main Evaluation Card -->
    ${ev ? `
      <div class="card grid-2">
        <div style="display:flex;flex-direction:column;gap:9px;">
          <div style="display:flex;align-items:center;gap:12px;">
            <span style="font-size:32px;font-weight:900;color:${ev.score >= 70 ? "#56e37a" : ev.score >= 52 ? "#f0b429" : "#ff7b7b"}">${ev.score}/100</span>
            <span class="badge" style="background:#1c2736;color:#f0f4f8;border:1px solid var(--border);padding:5px 12px;font-size:12px;">${esc(ev.verdict_label)}</span>
          </div>
          <div class="muted-label">${esc(ev.summary)}</div>
          ${[
            ["Личный опыт игроков (32%)", ev.players_score, "#56e37a"],
            ["Сила в текущей мете (28%)", ev.meta_score, "#c084fc"],
            ["Синергия и баланс 5 героев (28%)", ev.synergy_score, "#58c4dc"],
            ["Соответствие позициям (12% · штраф за офф-рол)", ev.role_fit_score, "#fb7185"],
          ].map(([lbl, val, col]) => `
            <div>
              <div style="display:flex;justify-content:space-between;font-size:12px;margin-bottom:3px;"><span>${lbl}</span><span class="fw-700" style="color:${col}">${val}/100</span></div>
              <div class="bar-track"><div class="bar-fill" style="width:${val}%;background:${col}"></div></div>
            </div>
          `).join("")}

          ${ev.stage_stats?.length ? `
            <div style="margin-top:6px;">
              <div class="fw-700" style="font-size:12px;margin-bottom:5px;">Стадии игры · <span class="text-gold">${esc(ev.stage_summary)}</span></div>
              ${ev.stage_stats.map((st) => `
                <div style="display:grid;grid-template-columns:128px 1fr 34px;gap:8px;align-items:center;margin-bottom:4px;font-size:11.5px;">
                  <span>${esc(st.label)} <span class="text-muted">${esc(st.time_range)}</span></span>
                  <div class="bar-track"><div class="bar-fill" style="width:${st.score}%;background:${st.score >= 74 ? "#56e37a" : st.score < 62 ? "#ff7b7b" : "#58c4dc"}"></div></div>
                  <span class="fw-700">${st.score}</span>
                </div>
              `).join("")}
            </div>` : ""}

          ${ev.roshan_label ? `
            <div class="chip" style="display:flex;justify-content:space-between;align-items:center;">
              <span class="fw-700">Рошан: ${esc(ev.roshan_label)} (${ev.roshan_score}/100)</span>
              <span class="muted-label">${ev.roshan_heroes?.join(", ") || ""}</span>
            </div>` : ""}
        </div>

        <div style="display:flex;flex-direction:column;gap:8px;">
          <div style="display:flex;justify-content:space-between;align-items:center;">
            <span class="section-title">Почему драфт оценён именно так</span>
            <span class="badge" style="background:#1c2736;color:#9fb0c7;border:1px solid var(--border);">Без учёта пула: ${ev.pure_draft_score}/100</span>
          </div>
          ${ev.pros?.length ? `<div><div class="fw-700 text-green" style="font-size:12px;margin-bottom:4px;">Сильные стороны</div>${ev.pros.map((x) => `<div style="font-size:12px;margin-bottom:3px;">+ ${esc(x)}</div>`).join("")}</div>` : ""}
          ${(ev.our_synergies?.length || ev.our_antisynergies?.length) ? `
            <div style="display:flex;flex-wrap:wrap;gap:6px;margin-top:2px;">
              ${(ev.our_synergies || []).map((s) => `<span class="badge" style="background:#133624;color:#56e37a;padding:3px 8px;">Синергия: ${esc(s)}</span>`).join("")}
              ${(ev.our_antisynergies || []).map((s) => `<span class="badge" style="background:#3b171b;color:#ff7b7b;padding:3px 8px;">Антисинергия: ${esc(s)}</span>`).join("")}
            </div>` : ""}
          ${ev.warnings?.length ? `<div><div class="fw-700 text-gold" style="font-size:12px;margin-bottom:4px;">Обратить внимание</div>${ev.warnings.map((x) => `<div style="font-size:12px;color:#fde68a;margin-bottom:3px;">! ${esc(x)}</div>`).join("")}</div>` : ""}
          ${ev.cons?.length ? `<div><div class="fw-700 text-red" style="font-size:12px;margin-bottom:4px;">Риски и слабые места</div>${ev.cons.map((x) => `<div style="font-size:12px;color:#fca5a5;margin-bottom:3px;">− ${esc(x)}</div>`).join("")}</div>` : ""}
        </div>
      </div>` : `<div class="card muted-label">Выберите героев выше или нажмите «Рандом драфт», чтобы получить оценку.</div>`}

    <!-- P(Win) Waterfall -->
    ${pred ? `
      <div class="card" style="display:flex;flex-direction:column;gap:8px;">
        <div class="page-header">
          <div style="display:flex;align-items:center;gap:10px;">
            <span class="section-title">Прогноз победы P(Win) и вклад факторов</span>
            <span class="badge" style="background:${pred.verdict_level === "good" ? "#133624" : pred.verdict_level === "normal" ? "#332810" : "#3b171b"};color:${pred.verdict_level === "good" ? "#56e37a" : pred.verdict_level === "normal" ? "#f0b429" : "#ff7b7b"};padding:4px 10px;font-size:12.5px;">
              P(Win): ${pred.win_prob_pct.toFixed(1)}% · ${esc(pred.verdict_label)}
            </span>
          </div>
          <span class="muted-label">Обучено на ${pred.real_matches_used} матчах команды + ${pred.total_train_rows - pred.real_matches_used} Immortal · AUC ${pred.cv_roc_auc.toFixed(2)}</span>
        </div>
        ${(() => {
          const top = pred.contributions.slice(0, 7);
          const maxAbs = Math.max(6, ...top.map((c) => Math.abs(c.shap_pct))) * 1.12;
          return top.map((c) => {
            const pctW = Math.min(48, (Math.abs(c.shap_pct) / maxAbs) * 50);
            const pos = c.shap_pct >= 0;
            return `
              <div class="waterfall-row">
                <span class="fw-700">${esc(c.feature_label)}</span>
                <span class="muted-label">${esc(c.raw_value_str)}</span>
                <div class="wf-track">
                  <div class="wf-bar ${pos ? "pos" : "neg"}" style="width:${Math.max(2, pctW)}%"></div>
                  <div class="wf-zero"></div>
                </div>
                <span class="fw-800 ${pos ? "text-green" : "text-red"}" style="text-align:right;">${c.shap_pct >= 0 ? "+" : ""}${c.shap_pct.toFixed(1)}%</span>
              </div>`;
          }).join("");
        })()}
        <div class="muted-label" style="text-align:right;">
          База модели ${pred.base_prob_pct.toFixed(1)}% + Σ вклад (${(pred.win_prob_pct - pred.base_prob_pct >= 0 ? "+" : "")}${(pred.win_prob_pct - pred.base_prob_pct).toFixed(1)}%) = Итог P(Win) ${pred.win_prob_pct.toFixed(1)}%
        </div>
      </div>` : ""}
  `;

  view.querySelector("#d-rand-mode").addEventListener("change", (e) => { state.draftRandomMode = e.target.value; });
  view.querySelector("#d-open-roster").addEventListener("click", () => openRosterModal());

  // Quick Hero Search wiring (in-place instant filter — zero page flicker / zero focus loss)
  const HERO_ALIASES = {
    am: "anti-mage", pa: "phantom assassin", pl: "phantom lancer", sf: "shadow fiend",
    dk: "dragon knight", ds: "dark seer", dw: "dark willow", cm: "crystal maiden",
    wd: "witch doctor", wk: "wraith king", ta: "templar assassin", tb: "terrorblade",
    mk: "monkey king", lc: "legion commander", ck: "chaos knight", sk: "sand king",
    np: "nature's prophet", od: "outworld destroyer", qop: "queen of pain", es: "earthshaker",
    bb: "bristleback", dp: "death prophet", ss: "shadow shaman", ww: "winter wyvern",
    et: "elder titan", ls: "lifestealer", na: "nyx assassin", sb: "spirit breaker",
    pb: "primal beast", db: "dawnbreaker", wr: "windranger", bh: "bounty hunter",
  };
  const dSearchInp = view.querySelector("#d-hero-search");
  const dSearchTarget = view.querySelector("#d-search-target");
  const dSearchClear = view.querySelector("#d-search-clear");
  const dSearchRes = view.querySelector("#d-hero-search-results");

  const assignHeroToTarget = (heroId, explicitTarget = "") => {
    const tgt = explicitTarget || state.draftSearchTarget;
    if (tgt.startsWith("ally:")) {
      state.draftAllies[Number(tgt.split(":")[1])] = heroId;
    } else if (tgt.startsWith("enemy:")) {
      state.draftEnemies[Number(tgt.split(":")[1])] = heroId;
    } else {
      const emptyAlly = [1, 2, 3, 4, 5].find((s) => !state.draftAllies[s]);
      if (emptyAlly) state.draftAllies[emptyAlly] = heroId;
      else {
        const emptyEn = [0, 1, 2, 3, 4].find((i) => !state.draftEnemies[i]);
        if (emptyEn !== undefined) state.draftEnemies[emptyEn] = heroId;
        else state.draftAllies[1] = heroId;
      }
    }
    state.draftSearch = "";
    renderDraft(view);
  };

  const matchDraftHeroes = (rawQ) => {
    const q = rawQ.trim().toLowerCase();
    if (!q) return [];
    const alias = HERO_ALIASES[q] || "";
    const all = state.bootstrap?.heroes || [];
    const scored = [];
    for (const h of all) {
      const lbl = (h.label || "").toLowerCase();
      const ru = (h.ru_name || "").toLowerCase();
      const nm = (h.name || "").toLowerCase();
      let rank = 99;
      if (alias && lbl === alias) rank = 0;
      else if (lbl.startsWith(q) || ru.startsWith(q)) rank = 1;
      else if (lbl.includes(q) || ru.includes(q) || nm.includes(q)) rank = 2;
      else continue;
      scored.push([rank, h]);
    }
    scored.sort((a, b) => a[0] - b[0] || a[1].label.localeCompare(b[1].label));
    return scored.slice(0, 8).map((x) => x[1]);
  };

  const updateDraftSearchResults = () => {
    const q = state.draftSearch.trim();
    dSearchClear.classList.toggle("hidden", !q);
    if (!q) {
      dSearchRes.classList.add("hidden");
      dSearchRes.innerHTML = "";
      return;
    }
    const found = matchDraftHeroes(q);
    dSearchRes.classList.remove("hidden");
    if (!found.length) {
      dSearchRes.innerHTML = `<div class="muted-label" style="grid-column:1/-1;padding:4px 2px;">Герой «${esc(q)}» не найден</div>`;
      return;
    }
    dSearchRes.innerHTML = found.map((h) => `
      <div class="draft-search-chip">
        <div class="draft-search-head" data-quick-pick="${h.hero_id}" title="Клик → поставить в выбранный слот">
          <img class="hero-icon" src="${esc(h.icon)}" alt="${esc(h.label)}" />
          <div style="min-width:0;flex:1;">
            <div class="fw-700" style="font-size:12.5px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${esc(h.label)}</div>
            ${h.ru_name && h.ru_name !== h.label ? `<div class="muted-label" style="font-size:10.5px;">${esc(h.ru_name)}</div>` : ""}
          </div>
        </div>
        <div class="draft-slot-btns">
          <span class="muted-label" style="font-size:10px;margin-right:2px;">Мы:</span>
          ${[1, 2, 3, 4, 5].map((s) => `<button type="button" class="d-slot-btn ally" data-pick-hero="${h.hero_id}" data-pick-tgt="ally:${s}" title="Наш POS ${s} (${ROLE_META[s].name})">${s}</button>`).join("")}
          <span class="muted-label" style="font-size:10px;margin:0 2px 0 5px;">Враг:</span>
          ${[0, 1, 2, 3, 4].map((i) => `<button type="button" class="d-slot-btn enemy" data-pick-hero="${h.hero_id}" data-pick-tgt="enemy:${i}" title="Враг POS ${i + 1} (${ROLE_META[i + 1].name})">${i + 1}</button>`).join("")}
        </div>
      </div>
    `).join("");

    dSearchRes.querySelectorAll("[data-quick-pick]").forEach((el) => {
      el.addEventListener("click", () => assignHeroToTarget(Number(el.dataset.quickPick)));
    });
    dSearchRes.querySelectorAll("[data-pick-hero]").forEach((btn) => {
      btn.addEventListener("click", () => assignHeroToTarget(Number(btn.dataset.pickHero), btn.dataset.pickTgt));
    });
  };

  dSearchInp?.addEventListener("input", (e) => {
    state.draftSearch = e.target.value;
    updateDraftSearchResults();
  });
  dSearchInp?.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      const found = matchDraftHeroes(state.draftSearch);
      if (found.length) {
        e.preventDefault();
        assignHeroToTarget(found[0].hero_id);
      }
    } else if (e.key === "Escape") {
      state.draftSearch = "";
      dSearchInp.value = "";
      updateDraftSearchResults();
    }
  });
  dSearchTarget?.addEventListener("change", (e) => {
    state.draftSearchTarget = e.target.value;
    view.querySelectorAll("[data-pick-target]").forEach((el) => {
      el.classList.toggle("pick-target", el.dataset.pickTarget === state.draftSearchTarget);
    });
  });
  dSearchClear?.addEventListener("click", () => {
    state.draftSearch = "";
    dSearchInp.value = "";
    updateDraftSearchResults();
    dSearchInp.focus();
  });
  view.querySelectorAll("[data-pick-target]").forEach((el) => {
    el.addEventListener("click", () => {
      state.draftSearchTarget = el.dataset.pickTarget;
      if (dSearchTarget) dSearchTarget.value = state.draftSearchTarget;
      view.querySelectorAll("[data-pick-target]").forEach((x) => {
        x.classList.toggle("pick-target", x.dataset.pickTarget === state.draftSearchTarget);
      });
      dSearchInp?.focus();
      dSearchInp?.select();
    });
  });
  updateDraftSearchResults();
  view.querySelector("#d-clear").addEventListener("click", () => {
    state.draftAllies = { 1: 0, 2: 0, 3: 0, 4: 0, 5: 0 };
    state.draftRecData = null;
    state.draftRecWizard = false;
    renderDraft(view);
  });
  view.querySelector("#d-clear-enemies").addEventListener("click", () => { state.draftEnemies = [0, 0, 0, 0, 0]; renderDraft(view); });
  view.querySelector("#d-rand-allies").addEventListener("click", async () => {
    const r = await api("/api/draft/random", {
      method: "POST",
      body: JSON.stringify({ game_mode: state.gameMode, mode: state.draftRandomMode, previous_hero_ids: state.draftAllies, exclude_hero_ids: state.draftEnemies }),
    });
    for (let s = 1; s <= 5; s++) state.draftAllies[s] = Number(r.picked[String(s)] || 0);
    renderDraft(view);
  });
  view.querySelector("#d-rand-enemies").addEventListener("click", async () => {
    const r = await api("/api/draft/random", {
      method: "POST",
      body: JSON.stringify({ game_mode: state.gameMode, for_enemies: true, exclude_hero_ids: Object.values(state.draftAllies) }),
    });
    state.draftEnemies = [1, 2, 3, 4, 5].map((s) => Number(r.picked[String(s)] || 0));
    renderDraft(view);
  });
  view.querySelectorAll("[data-ally-slot]").forEach((sel) => {
    sel.addEventListener("change", () => { state.draftAllies[Number(sel.dataset.allySlot)] = Number(sel.value); renderDraft(view); });
  });
  view.querySelectorAll("[data-enemy-idx]").forEach((sel) => {
    sel.addEventListener("change", () => { state.draftEnemies[Number(sel.dataset.enemyIdx)] = Number(sel.value); renderDraft(view); });
  });
  view.querySelectorAll("[data-draft-player]").forEach((sel) => {
    sel.addEventListener("change", async () => {
      const slot = Number(sel.dataset.draftPlayer);
      const sid = Number(sel.value);
      try {
        if (sid > 0) await api(`/api/team/member/${sid}/slot`, { method: "PATCH", body: JSON.stringify({ slot, swap: true }) });
        else if (bySlot.get(slot)) await api(`/api/team/member/${bySlot.get(slot).steam_account_id}/slot`, { method: "PATCH", body: JSON.stringify({ slot: 0, swap: false }) });
        await refreshBootstrap();
        renderDraft(view);
      } catch (err) {
        toast(err.message, "err");
        renderDraft(view);
      }
    });
  });

  const loadRec = async (slot, scrollToPanel = false) => {
    state.draftRecSlot = slot;
    state.draftRecData = await api("/api/draft/recommend", {
      method: "POST",
      body: JSON.stringify({ game_mode: state.gameMode, target_slot: slot, ally_slots: state.draftAllies, enemy_hero_ids: state.draftEnemies }),
    });
    await renderDraft(view);
    if (scrollToPanel) {
      view.querySelector("#d-rec-panel")?.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
  };
  view.querySelector("#d-recommend-btn").addEventListener("click", () => {
    state.draftRecWizard = true;
    const startSlot = [1, 2, 3, 4, 5].find((s) => !state.draftAllies[s]) || 1;
    loadRec(startSlot, true);
  });
  view.querySelectorAll("[data-rec-slot]").forEach((b) => {
    b.addEventListener("click", () => {
      state.draftRecWizard = false;
      loadRec(Number(b.dataset.recSlot), true);
    });
  });
  view.querySelectorAll("[data-rec-tab]").forEach((b) => {
    b.addEventListener("click", () => loadRec(Number(b.dataset.recTab), false));
  });
  view.querySelector("#d-skip-rec")?.addEventListener("click", () => {
    if (state.draftRecSlot < 5) loadRec(state.draftRecSlot + 1, false);
  });
  view.querySelector("#d-close-rec")?.addEventListener("click", () => {
    state.draftRecWizard = false;
    state.draftRecData = null;
    renderDraft(view);
  });
  view.querySelectorAll("[data-apply-rec]").forEach((b) => {
    b.addEventListener("click", async () => {
      const [sl, hid] = b.dataset.applyRec.split(":").map(Number);
      state.draftAllies[sl] = hid;
      if (state.draftRecWizard) {
        if (sl < 5) {
          await loadRec(sl + 1, false);
        } else {
          state.draftRecWizard = false;
          state.draftRecData = null;
          toast("Пошаговый подбор завершён (Carry → Hard Support)!");
          await renderDraft(view);
        }
      } else {
        state.draftRecData = null;
        await renderDraft(view);
      }
    });
  });
  view.querySelector("#d-sync-matchups").addEventListener("click", async (e) => {
    const ids = [...new Set([...Object.values(state.draftAllies), ...state.draftEnemies].filter((x) => x > 0))];
    if (!ids.length) return toast("Выберите хотя бы одного героя!", "err");
    e.target.disabled = true;
    try {
      const rep = await api("/api/sync/matchups", { method: "POST", body: JSON.stringify({ hero_ids: ids }) });
      toast(rep.message, rep.ok ? "ok" : "err");
      renderDraft(view);
    } catch (err) { toast(err.message, "err"); }
  });
}

// ------------------------------------------------------------------
// 5.5. INDIVIDUAL PLAYER PROFILE & PROGRESS (STEAMID64)
// ------------------------------------------------------------------
function saveProfileHistoryEntry(entry) {
  try {
    const clean = (state.profileHistory || []).filter((x) => String(x.steam64) !== String(entry.steam64));
    clean.unshift(entry);
    state.profileHistory = clean.slice(0, 8);
    localStorage.setItem("dota_profile_history", JSON.stringify(state.profileHistory));
    localStorage.setItem("dota_profile_sid", String(entry.steam64));
  } catch {}
}

function buildProfileProgressChartSvg(points, metric) {
  if (!points || points.length < 2) {
    return `<div class="muted-label" style="padding:18px;text-align:center;">Недостаточно недавних матчей для графика прогресса (нужно минимум 2).</div>`;
  }
  const W = 720, H = 190, padL = 42, padR = 16, padT = 16, padB = 26;
  const plotW = W - padL - padR, plotH = H - padT - padB;
  const vals = points.map((p) => Number(p[metric] ?? 0));
  let minV, maxV, refVal, unit, lineCol;
  if (metric === "rolling_wr") {
    minV = 0; maxV = 100; refVal = 50; unit = "%"; lineCol = "#a78bfa";
  } else if (metric === "imp") {
    const lo = Math.min(-15, ...vals), hi = Math.max(15, ...vals);
    minV = Math.floor(lo / 5) * 5; maxV = Math.ceil(hi / 5) * 5; refVal = 0; unit = ""; lineCol = "#58c4dc";
  } else {
    const lo = Math.min(250, ...vals), hi = Math.max(650, ...vals);
    minV = Math.floor(lo / 50) * 50; maxV = Math.ceil(hi / 50) * 50;
    refVal = Math.round(vals.reduce((a, b) => a + b, 0) / vals.length); unit = ""; lineCol = "#f0b429";
  }
  const span = Math.max(1, maxV - minV);
  const xOf = (i) => padL + (i / Math.max(1, points.length - 1)) * plotW;
  const yOf = (v) => padT + (1 - (v - minV) / span) * plotH;
  const refY = yOf(refVal);

  const linePts = points.map((p, i) => `${xOf(i).toFixed(1)},${yOf(Number(p[metric] ?? 0)).toFixed(1)}`).join(" ");
  const areaPts = `${xOf(0).toFixed(1)},${(padT + plotH).toFixed(1)} ${linePts} ${xOf(points.length - 1).toFixed(1)},${(padT + plotH).toFixed(1)}`;
  const midV = Math.round((minV + maxV) / 2);

  return `
    <div style="position:relative;width:100%;overflow-x:auto;">
      <svg viewBox="0 0 ${W} ${H}" style="width:100%;height:auto;max-height:210px;display:block;">
        <defs>
          <linearGradient id="profGrad" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="${lineCol}" stop-opacity="0.32" />
            <stop offset="100%" stop-color="${lineCol}" stop-opacity="0.02" />
          </linearGradient>
        </defs>
        ${[minV, midV, maxV].map((gv) => `
          <line x1="${padL}" y1="${yOf(gv).toFixed(1)}" x2="${W - padR}" y2="${yOf(gv).toFixed(1)}" stroke="rgba(148,163,184,0.14)" stroke-width="1" />
          <text x="${padL - 6}" y="${(yOf(gv) + 3.5).toFixed(1)}" text-anchor="end" fill="#94a3b8" font-size="10">${gv}${unit}</text>
        `).join("")}
        <line x1="${padL}" y1="${refY.toFixed(1)}" x2="${W - padR}" y2="${refY.toFixed(1)}" stroke="rgba(240,180,41,0.45)" stroke-dasharray="4 4" stroke-width="1.2" />
        <polygon points="${areaPts}" fill="url(#profGrad)" />
        <polyline points="${linePts}" fill="none" stroke="${lineCol}" stroke-width="2.4" stroke-linejoin="round" stroke-linecap="round" />
        ${points.map((p, i) => {
          const cx = xOf(i).toFixed(1);
          const cy = yOf(Number(p[metric] ?? 0)).toFixed(1);
          const col = p.is_victory ? "#56e37a" : "#ff7b7b";
          const tip = `#${p.idx} ${p.hero_name} (${p.is_victory ? "Победа" : "Поражение"}) · WR5: ${p.rolling_wr}% · IMP: ${p.imp >= 0 ? "+" : ""}${p.imp} · GPM: ${p.gpm}`;
          return `<circle cx="${cx}" cy="${cy}" r="3.6" fill="${col}" stroke="#0d141e" stroke-width="1.2"><title>${esc(tip)}</title></circle>`;
        }).join("")}
        <text x="${padL}" y="${H - 6}" fill="#94a3b8" font-size="10">Раньше (#1)</text>
        <text x="${W - padR}" y="${H - 6}" text-anchor="end" fill="#94a3b8" font-size="10">Последний матч (#${points.length})</text>
      </svg>
    </div>`;
}

async function renderProfile(view, forceRefresh = false) {
  const roster = state.bootstrap?.roster || [];
  const activeSid = (state.profileSteamId || "").trim();
  let data = null;
  let loadError = "";

  if (activeSid) {
    if (!forceRefresh && state.profileData && state.profileData._querySid === activeSid && state.profileData.game_mode === state.gameMode) {
      data = state.profileData;
    } else {
      try {
        data = await api(
          `/api/profile?steam_id=${encodeURIComponent(activeSid)}&game_mode=${encodeURIComponent(state.gameMode)}&refresh=${forceRefresh ? "true" : "false"}`
        );
        data._querySid = activeSid;
        state.profileData = data;
        saveProfileHistoryEntry({
          steam64: data.player.steam_id64,
          name: data.player.persona_name,
          rank: data.player.rank,
        });
      } catch (err) {
        loadError = err.message || "Не удалось загрузить профиль.";
        state.profileData = null;
      }
    }
  }

  const historyList = state.profileHistory || [];
  const p = data?.player;
  const pr = data?.progress;
  const ci = data?.cache_info;

  const heroGetters = {
    hero_name: (r) => r.hero_name,
    match_count: (r) => r.match_count,
    win_rate: (r) => r.win_rate,
    kda: (r) => r.kda,
    imp: (r) => r.imp,
    gpm: (r) => r.gpm,
  };
  const sortedHeroes = data ? sortList(data.top_heroes || [], state.sort.profileHeroes, heroGetters) : [];
  const posShort = { POSITION_1: "POS 1 · Carry", POSITION_2: "POS 2 · Mid", POSITION_3: "POS 3 · Offlane", POSITION_4: "POS 4 · Soft Sup", POSITION_5: "POS 5 · Hard Sup" };

  view.innerHTML = `
    <div class="page-header">
      <div class="section-title" style="color:#a78bfa;">Профиль и индивидуальный прогресс</div>
      ${p ? `
        <div class="toolbar-row">
          <button type="button" id="prof-refresh-btn" class="btn btn-cyan">Обновить профиль</button>
          <button type="button" id="prof-switch-btn" class="btn">Сменить игрока</button>
        </div>` : ""}
    </div>

    <!-- Поиск / смена игрока по SteamID64 -->
    <div class="card" style="display:flex;flex-direction:column;gap:10px;">
      <form id="prof-search-form" class="toolbar-row" style="gap:8px;">
        <input id="prof-steam-input" class="text-input" value="${esc(activeSid)}" placeholder="Введите SteamID64 (7656119...), Steam32 или ссылку STRATZ / Steam..." style="flex:1;min-width:240px;" autocomplete="off" />
        <button type="submit" class="btn btn-primary">Загрузить профиль</button>
      </form>

      ${historyList.length ? `
        <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
          <span class="muted-label" style="font-size:11px;">Недавние:</span>
          ${historyList.map((h) => `
            <span class="badge" style="display:inline-flex;align-items:center;gap:6px;background:${String(h.steam64) === String(p?.steam_id64 || "") ? "#2c1e4a" : "#182230"};color:${String(h.steam64) === String(p?.steam_id64 || "") ? "#d8b4fe" : "#cbd5e1"};border:1px solid ${String(h.steam64) === String(p?.steam_id64 || "") ? "#a78bfa" : "var(--border)"};padding:4px 8px;cursor:pointer;" data-prof-pick="${esc(h.steam64)}">
              <span>${esc(h.name)}</span>
              <span class="muted-label" style="font-size:10px;">${esc(h.rank || "")}</span>
              <button type="button" data-prof-del-hist="${esc(h.steam64)}" style="background:none;border:none;color:#94a3b8;cursor:pointer;padding:0 2px;font-size:11px;" title="Убрать из недавних">✕</button>
            </span>
          `).join("")}
        </div>` : ""}

      ${roster.length ? `
        <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
          <span class="muted-label" style="font-size:11px;">Игроки команды:</span>
          ${roster.map((m) => `
            <button type="button" class="btn btn-sm ${String(m.steam_id64) === String(p?.steam_id64 || "") ? "btn-cyan" : "btn-ghost"}" data-prof-pick="${esc(m.steam_id64)}">
              ${m.slot >= 1 && m.slot <= 5 ? `POS ${m.slot} · ` : ""}${esc(m.custom_name)}
            </button>
          `).join("")}
        </div>` : ""}
    </div>

    ${loadError ? `<div class="card text-red">Ошибка: ${esc(loadError)}</div>` : ""}

    ${!p && !loadError ? `
      <div class="card" style="padding:26px;text-align:center;display:flex;flex-direction:column;gap:8px;align-items:center;">
        <div class="fw-800" style="font-size:16px;">Введите SteamID64 игрока выше</div>
        <div class="muted-label" style="max-width:520px;">
          Поддерживаются 17-значный <b>SteamID64</b> (например, <code>76561198258001353</code>), Dota Friend ID (Steam32) или ссылка на профиль Steam / STRATZ / Dotabuff.
          Или выберите любого игрока команды в один клик выше.
        </div>
      </div>` : ""}

    ${p ? `
      <!-- Шапка игрока -->
      <div class="card" style="display:flex;align-items:center;justify-content:space-between;gap:16px;flex-wrap:wrap;border-left:3px solid #a78bfa;">
        <div style="display:flex;align-items:center;gap:14px;flex-wrap:wrap;">
          ${p.avatar ? `<img class="avatar-img" style="width:62px;height:62px;" src="${esc(p.avatar)}" alt="" />` : `<div class="avatar-img" style="width:62px;height:62px;"></div>`}
          <div>
            <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
              <span class="fw-800" style="font-size:20px;">${esc(p.persona_name)}</span>
              ${p.pro_name ? `<span class="badge" style="background:#3b2a08;color:#facc15;border:1px solid #a16207;">PRO · ${esc(p.pro_name)}</span>` : ""}
              <span class="badge" style="background:#1c2736;color:#7dd3fc;border:1px solid var(--border);padding:3px 9px;">${esc(p.rank)}${p.mmr_est ? ` · ~${fmtNum(p.mmr_est)} MMR` : ""}</span>
              ${p.is_anonymous ? `<span class="badge" style="background:#3b171b;color:#ff7b7b;">Скрытая история Dota 2</span>` : ""}
            </div>
            <div class="muted-label" style="margin-top:4px;font-size:12px;">
              Steam64: <b>${esc(p.steam_id64)}</b> · Friend ID: <b>${p.steam_account_id}</b> ·
              Всего матчей: <b>${fmtNum(p.total_matches)}</b> (<span style="color:${wrColor(p.total_wr).txt};font-weight:700;">${p.total_wr.toFixed(1)}% WR</span>) ·
              В выбранном режиме: <b>${fmtNum(p.mode_matches)}</b> (<span style="color:${wrColor(p.mode_wr).txt};font-weight:700;">${p.mode_wr.toFixed(1)}% WR</span>)
            </div>
          </div>
        </div>
        <div style="display:flex;align-items:center;gap:6px;">
          <a href="${esc(p.stratz_url)}" target="_blank" rel="noopener" class="btn btn-sm btn-ghost" style="text-decoration:none;">Открыть на STRATZ ↗</a>
        </div>
      </div>

      <!-- 6 KPI-карточек прогресса -->
      <div class="grid-3">
        <div class="card">
          <div class="kpi-title">Прогресс (последние 10 / ${pr.recent_matches} игр)</div>
          <div style="display:flex;align-items:baseline;gap:8px;">
            <span class="kpi-value" style="color:${pr.recent_matches ? wrColor(pr.last10_wr).txt : "var(--text-muted)"}">${pr.recent_matches ? `${pr.last10_wr.toFixed(0)}% WR` : "—"}</span>
            ${pr.recent_matches >= 5 ? `<span class="badge" style="background:${pr.wr_trend >= 0 ? "#133624" : "#3b171b"};color:${pr.wr_trend >= 0 ? "#56e37a" : "#ff7b7b"};">${pr.wr_trend >= 0 ? "+" : ""}${pr.wr_trend.toFixed(1)}% тренд</span>` : ""}
          </div>
          <div class="kpi-sub">
            За ${pr.recent_matches} игр: ${pr.recent_wins}В–${pr.recent_losses}П (${pr.recent_wr.toFixed(1)}%) ·
            ${pr.streak.map((x) => `<span style="color:${x === "W" ? "#56e37a" : "#ff7b7b"};font-weight:800;margin-right:2px;">${x}</span>`).join("")}
          </div>
        </div>
        <div class="card">
          <div class="kpi-title">Средний IMP и импакт</div>
          <div class="kpi-value" style="color:${pr.avg_imp >= 2 ? "#56e37a" : pr.avg_imp <= -2 ? "#ff7b7b" : "#58c4dc"}">${pr.avg_imp >= 0 ? "+" : ""}${pr.avg_imp.toFixed(1)}</div>
          <div class="kpi-sub">Урон по героям: ${(pr.avg_hero_damage / 1000).toFixed(1)}k · По вышкам: ${(pr.avg_tower_damage / 1000).toFixed(1)}k</div>
        </div>
        <div class="card">
          <div class="kpi-title">Средний KDA и фарм</div>
          <div class="kpi-value text-cyan">${pr.avg_kda.toFixed(2)} KDA</div>
          <div class="kpi-sub">${pr.avg_kills}/${pr.avg_deaths}/${pr.avg_assists} · GPM ${pr.avg_gpm} / XPM ${pr.avg_xpm} · LH ${pr.avg_lh}</div>
        </div>
      </div>

      <!-- График прогресса + Разбивка по 5 позициям -->
      <div class="grid-2">
        <div class="card" style="display:flex;flex-direction:column;gap:10px;">
          <div class="page-header" style="gap:8px;flex-wrap:wrap;">
            <span class="section-title" style="font-size:14px;">Динамика прогресса (${pr.recent_matches} игр)</span>
            <div class="pill-group">
              <button type="button" class="pill-btn ${state.profileChartMetric === "rolling_wr" ? "active" : ""}" data-prof-metric="rolling_wr" style="font-size:11px;padding:3px 8px;">WR (5 игр)</button>
              <button type="button" class="pill-btn ${state.profileChartMetric === "imp" ? "active" : ""}" data-prof-metric="imp" style="font-size:11px;padding:3px 8px;">IMP</button>
              <button type="button" class="pill-btn ${state.profileChartMetric === "gpm" ? "active" : ""}" data-prof-metric="gpm" style="font-size:11px;padding:3px 8px;">GPM</button>
            </div>
          </div>
          ${buildProfileProgressChartSvg(data.chart_points, state.profileChartMetric)}
        </div>

        <div class="card" style="display:flex;flex-direction:column;gap:10px;">
          <div class="page-header">
            <span class="section-title" style="font-size:14px;">Результаты по позициям (последние ${pr.recent_matches} игр)</span>
            ${pr.best_role_matches ? `<span class="badge" style="background:#1c2736;color:#56e37a;">Основная: ${esc(pr.best_role)} (${pr.best_role_wr.toFixed(0)}%)</span>` : ""}
          </div>
          <div style="display:flex;flex-direction:column;gap:8px;">
            ${(data.positions || []).map((pos) => {
              const r = ROLE_META[pos.slot];
              const share = pr.recent_matches ? Math.round((pos.matches / pr.recent_matches) * 100) : 0;
              return `
                <div style="display:flex;flex-direction:column;gap:3px;">
                  <div style="display:flex;justify-content:space-between;font-size:12px;">
                    <span class="fw-700" style="color:${r.accent};">POS ${pos.slot} · ${r.name}</span>
                    <span>
                      ${pos.matches > 0
                        ? `<b style="color:${wrColor(pos.win_rate).txt}">${pos.win_rate.toFixed(0)}% WR</b> · ${pos.matches} игр (${share}%) · IMP ${pos.avg_imp >= 0 ? "+" : ""}${pos.avg_imp} · GPM ${pos.avg_gpm}`
                        : `<span class="text-muted">0 игр</span>`}
                    </span>
                  </div>
                  <div class="bar-track"><div class="bar-fill" style="width:${pos.matches ? Math.max(4, share) : 0}%;background:${r.accent};"></div></div>
                </div>`;
            }).join("")}
          </div>
        </div>
      </div>

      <!-- Топ герои игрока -->
      <div class="card" style="display:flex;flex-direction:column;gap:10px;">
        <div class="page-header">
          <span class="section-title" style="font-size:15px;">Лучшие герои игрока (${sortedHeroes.length})</span>
          <span class="muted-label">Клик по герою → гайд и сборки на ранге ${esc(p.rank_bracket)}</span>
        </div>
        <div class="data-table-wrap">
          <table class="data-table">
            <thead>
              <tr>
                ${sortTh("profileHeroes", "hero_name", "Герой", "asc")}
                ${sortTh("profileHeroes", "match_count", "Матчи")}
                ${sortTh("profileHeroes", "win_rate", "Винрейт")}
                ${sortTh("profileHeroes", "kda", "KDA")}
                ${sortTh("profileHeroes", "imp", "Ср. IMP")}
                ${sortTh("profileHeroes", "gpm", "GPM / XPM")}
              </tr>
            </thead>
            <tbody>
              ${sortedHeroes.length ? sortedHeroes.map((h) => `
                <tr style="cursor:pointer;" data-prof-open-hero="${h.hero_id}">
                  <td><div class="hero-cell"><img class="hero-icon" src="${esc(h.icon)}" alt="" /><span>${esc(h.hero_name)}</span></div></td>
                  <td class="fw-700">${h.match_count} <span class="muted-label">(${h.win_count}В)</span></td>
                  <td>${renderWrBar(h.win_rate, false)}</td>
                  <td class="fw-700">${h.kda.toFixed(2)} <span class="muted-label" style="font-size:11px;">(${h.avg_kills}/${h.avg_deaths}/${h.avg_assists})</span></td>
                  <td class="fw-700" style="color:${h.imp >= 1 ? "#56e37a" : h.imp <= -1 ? "#ff7b7b" : "#94a3b8"}">${h.imp >= 0 ? "+" : ""}${h.imp.toFixed(1)}</td>
                  <td class="text-muted">${h.gpm} / ${h.xpm}</td>
                </tr>
              `).join("") : `<tr><td colspan="6" class="muted-label">Нет открытой статистики героев в этом режиме.</td></tr>`}
            </tbody>
          </table>
        </div>
      </div>

      <!-- Последние матчи игрока -->
      <div class="card" style="display:flex;flex-direction:column;gap:10px;">
        <div class="page-header">
          <span class="section-title" style="font-size:15px;">Последние матчи (${(data.recent_matches || []).length})</span>
          <span class="muted-label">Режим: ${esc(state.gameMode)}</span>
        </div>
        <div class="data-table-wrap">
          <table class="data-table">
            <thead>
              <tr>
                <th>Герой</th>
                <th>Исход</th>
                <th>Роль</th>
                <th>K / D / A</th>
                <th>GPM / XPM</th>
                <th>IMP</th>
                <th>Предметы</th>
                <th>Длит. / Дата</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              ${(data.recent_matches || []).length ? data.recent_matches.map((m) => `
                <tr>
                  <td><div class="hero-cell" style="cursor:pointer;" data-prof-open-hero="${m.hero_id}" data-prof-open-pos="${esc(m.position || "AUTO")}"><img class="hero-icon" src="${esc(m.hero_icon)}" alt="" /><span>${esc(m.hero_name)}</span></div></td>
                  <td><span class="badge" style="background:${m.is_victory ? "#133624" : "#3b171b"};color:${m.is_victory ? "#56e37a" : "#ff7b7b"};">${m.is_victory ? "Победа" : "Поражение"}</span></td>
                  <td class="muted-label" style="font-size:11.5px;">${esc(posShort[m.position] || "—")}</td>
                  <td class="fw-700">${m.kills}/${m.deaths}/${m.assists}</td>
                  <td class="text-muted">${m.gpm} / ${m.xpm}</td>
                  <td class="fw-700" style="color:${m.imp >= 0 ? "#56e37a" : "#ff7b7b"}">${m.imp >= 0 ? "+" : ""}${m.imp}</td>
                  <td>
                    <div style="display:flex;gap:3px;flex-wrap:nowrap;">
                      ${(m.items || []).map((it) => `<img class="item-icon" src="${esc(it.icon)}" title="${esc(it.item_name)}" alt="" />`).join("")}
                    </div>
                  </td>
                  <td class="muted-label" style="font-size:11.5px;">${fmtDur(m.duration_seconds)} · ${fmtDate(m.start_timestamp)}</td>
                  <td><a href="${esc(m.stratz_url)}" target="_blank" rel="noopener" class="btn btn-sm btn-ghost" style="text-decoration:none;">↗</a></td>
                </tr>
              `).join("") : `<tr><td colspan="9" class="muted-label">Матчи не найдены (возможно, история матчей скрыта в настройках Dota 2).</td></tr>`}
            </tbody>
          </table>
        </div>
      </div>
    ` : ""}
  `;

  view.querySelector("#prof-search-form")?.addEventListener("submit", (e) => {
    e.preventDefault();
    const val = (view.querySelector("#prof-steam-input")?.value || "").trim();
    if (!val) return toast("Введите SteamID64 или ссылку профиля!", "err");
    state.profileSteamId = val;
    state.profileData = null;
    renderProfile(view, false);
  });
  view.querySelector("#prof-refresh-btn")?.addEventListener("click", () => {
    renderProfile(view, true);
  });
  view.querySelector("#prof-switch-btn")?.addEventListener("click", () => {
    const inp = view.querySelector("#prof-steam-input");
    if (inp) { inp.value = ""; inp.focus(); }
  });
  view.querySelectorAll("[data-prof-pick]").forEach((el) => {
    el.addEventListener("click", (e) => {
      if (e.target.closest("[data-prof-del-hist]")) return;
      state.profileSteamId = el.dataset.profPick;
      state.profileData = null;
      renderProfile(view, false);
    });
  });
  view.querySelectorAll("[data-prof-del-hist]").forEach((btn) => {
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      const target = btn.dataset.profDelHist;
      state.profileHistory = (state.profileHistory || []).filter((x) => String(x.steam64) !== String(target));
      try { localStorage.setItem("dota_profile_history", JSON.stringify(state.profileHistory)); } catch {}
      renderProfile(view, false);
    });
  });
  view.querySelectorAll("[data-prof-metric]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.profileChartMetric = btn.dataset.profMetric;
      renderProfile(view, false);
    });
  });
  wireSortHeaders(view, "profileHeroes", () => renderProfile(view, false));
  view.querySelectorAll("[data-prof-open-hero]").forEach((el) => {
    el.addEventListener("click", () => {
      openHeroBuildsModal(
        Number(el.dataset.profOpenHero),
        el.dataset.profOpenPos || "AUTO",
        p?.rank_bracket || state.overviewRankTier || "IMMORTAL"
      );
    });
  });
}

// ------------------------------------------------------------------
// 5.8. INTERACTIVE LANDING NAVIGATOR HUB (ALL TABS EXCEPT SETTINGS)
// ------------------------------------------------------------------
function renderNavigator(view) {
  const heroPortrait = (slug) => `https://cdn.fastly.steamstatic.com/apps/dota2/images/dota_react/heroes/${slug}.png`;
  const heroRenderWebm = (slug) => `https://cdn.fastly.steamstatic.com/apps/dota2/videos/dota_react/heroes/renders/${slug}.webm`;
  const itemImg = (slug) => `https://cdn.fastly.steamstatic.com/apps/dota2/images/dota_react/items/${slug}.png`;

  const boot = state.bootstrap || {};
  const roster = boot.roster || [];
  const activeRoster = roster.filter((m) => m.slot >= 1 && m.slot <= 5).sort((a, b) => a.slot - b.slot);
  const heroesCnt = boot.heroes?.length || 127;

  const sections = [
    {
      tab: "overview",
      title: "Обзор",
      accent: "#f0b429",
      glow: "rgba(240,180,41,0.18)",
      badge: "Стартовый экран",
      heroSlug: "sven",
      heroId: 18,
      why: "Быстрая сводка по команде и актуальная 5-колоночная мета патча перед поиском игры.",
      how: [
        "5 главных KPI: патч, винрейт 5-стака, исход последнего матча, средний рейтинг и форма за 10 игр (Ranked / Другие / Все).",
        "Витрина меты по всем 5 позициям с переключателем рангов Immortal / Divine / Все остальные и сортировкой.",
        "Клик по любому герою открывает его гайд и винрейт именно для выбранного ранга.",
      ],
      renderDemo: () => `
        <div class="nav-demo-box">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
            <span class="fw-700" style="font-size:12px;color:#f0b429;">Интерактивное превью · Выберите ранг и нажмите на героя</span>
            <div class="pill-group" style="padding:1px;">
              ${[["IMMORTAL", "Immortal"], ["DIVINE", "Divine"], ["OTHER", "Все остальные"]].map(([code, lbl]) => `
                <button type="button" class="pill-btn ${(state.overviewRankTier || "IMMORTAL") === code ? "active" : ""}" data-nav-ov-rank="${code}" style="padding:2px 7px;font-size:10px;">${lbl}</button>
              `).join("")}
            </div>
          </div>
          <div class="grid-3">
            ${[
              { id: 18, pos: "POSITION_1", role: "Carry", name: "Sven", slug: "sven", wr: "54.5%", items: ["power_treads", "echo_sabre", "blink", "black_king_bar"] },
              { id: 32, pos: "POSITION_2", role: "Mid", name: "Riki", slug: "riki", wr: "55.9%", items: ["power_treads", "diffusal_blade", "manta", "disperser"] },
              { id: 50, pos: "POSITION_5", role: "Hard Sup", name: "Dazzle", slug: "dazzle", wr: "55.6%", items: ["arcane_boots", "solar_crest", "glimmer_cape", "aghanims_shard"] },
            ].map((c) => `
              <div class="nav-hero-chip" data-nav-preview-hero="${c.id}" data-nav-preview-pos="${c.pos}">
                <div style="display:flex;justify-content:space-between;align-items:center;">
                  <div class="hero-cell" style="font-size:12px;"><img class="hero-icon" src="${heroPortrait(c.slug)}" alt="" /><span>${c.name}</span></div>
                  <span class="badge tier-S">${c.wr}</span>
                </div>
                <div style="display:flex;gap:4px;">
                  ${c.items.map((it) => `<img class="item-icon" src="${itemImg(it)}" alt="" />`).join("")}
                </div>
              </div>
            `).join("")}
          </div>
        </div>`,
    },
    {
      tab: "meta",
      title: "Мета и билды",
      accent: "#58c4dc",
      glow: "rgba(88,196,220,0.18)",
      badge: "Анализ патча",
      heroSlug: "invoker",
      heroId: 74,
      why: "Полный тир-лист всех 127 героев по позициям и рангам с чистыми сборками предметов и талантами.",
      how: [
        "Тирлист (S/A/B/C/D) и сортируемая таблица (WR, тренд за 3 дня, пикрейт, матчи) под любой ранг от Herald до Immortal.",
        "Строгий отбор предметов по ценности (без капель и стартовой мелочи в кор-слотах) + стартовый закуп отдельно.",
        "Раскачка 1–10, дерево талантов (25 → 10), контрпики и примеры реальных игр 7k+ / Pro.",
      ],
      renderDemo: () => `
        <div class="nav-demo-box">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
            <span class="fw-700" style="font-size:12px;color:#58c4dc;">Живой пример карточки Invoker · Таланты 25 → 10 и ключевые предметы</span>
            <button type="button" class="btn btn-sm btn-ghost" data-nav-preview-hero="74" data-nav-preview-pos="POSITION_2">Открыть гайд Invoker ↗</button>
          </div>
          <div class="grid-2" style="gap:10px;">
            <div class="chip" style="padding:8px 10px;display:flex;flex-direction:column;gap:5px;">
              <div class="muted-label" style="font-size:10.5px;font-weight:700;">ДЕРЕВО ТАЛАНТОВ INVOKER (25 → 10)</div>
              ${[
                [25, "+2 метеорита Chaos Meteor", "71%", "Deafening Blast вокруг", "29%", true],
                [20, "Доп. минус броня Forge Spirit", "0%", "Эффекты сфер ×2", "100%", false],
                [15, "-6с кд Cold Snap", "85%", "+25 урон/АС Alacrity", "15%", true],
                [10, "-5с кд Tornado", "11%", "+40 урона/с Ice Wall", "89%", false],
              ].map(([lvl, lTxt, lPct, rTxt, rPct, lWin]) => `
                <div class="nav-talent-row">
                  <span style="text-align:right;color:${lWin ? "#f0b429" : "#94a3b8"};">${lTxt} (${lPct})</span>
                  <span class="badge" style="background:#233042;color:#f0b429;font-size:10px;padding:1px 4px;">${lvl}</span>
                  <span style="color:${!lWin ? "#f0b429" : "#94a3b8"};">${rTxt} (${rPct})</span>
                </div>
              `).join("")}
            </div>
            <div class="chip" style="padding:8px 10px;display:flex;flex-direction:column;gap:6px;">
              <div class="muted-label" style="font-size:10.5px;font-weight:700;">КЛЮЧЕВЫЕ ПРЕДМЕТЫ INVOKER (БЕЗ КАПЕЛЬ И МЕЛОЧИ)</div>
              <div style="display:flex;flex-wrap:wrap;gap:5px;">
                ${[
                  ["kaya", "Kaya", "~10м · 51%"],
                  ["meteor_hammer", "Meteor Hammer", "~11м · 51%"],
                  ["travel_boots", "Travel Boots", "~19м · 54%"],
                  ["blink", "Blink Dagger", "~24м · 61%"],
                  ["octarine_core", "Octarine Core", "~28м · 63%"],
                ].map(([slug, nm, meta]) => `
                  <div class="nav-item-pill">
                    <img class="item-icon" src="${itemImg(slug)}" alt="" style="width:24px;height:18px;" />
                    <div style="line-height:1.15;">
                      <div style="font-size:10.5px;font-weight:700;">${nm}</div>
                      <div class="muted-label" style="font-size:9.5px;">${meta}</div>
                    </div>
                  </div>
                `).join("")}
              </div>
            </div>
          </div>
        </div>`,
    },
    {
      tab: "team",
      title: "Команда",
      accent: "#56e37a",
      glow: "rgba(86,227,122,0.18)",
      badge: "Состав 5-стака",
      heroSlug: "earthshaker",
      heroId: 7,
      why: "Подбор лучшего героя под каждого игрока с учётом личного пула, позиции и синергии со стаком.",
      how: [
        "Управляйте 5 активными позициями (POS 1–5) и запасом через SteamID64 — меняйте игроков в один клик.",
        "Персональный рейтинг героев игрока: личный WR, опыт, актуальность в мете именно на его позиции и связка с тиммейтами.",
        "Кнопка «Гайд и билд» открывает сборку героя сразу под позицию и ранг выбранного игрока.",
      ],
      renderDemo: () => `
        <div class="nav-demo-box">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
            <span class="fw-700" style="font-size:12px;color:#56e37a;">Ваш текущий состав команды (${activeRoster.length}/5 активных)</span>
            <span class="muted-label" style="font-size:11px;">Нажмите на игрока, чтобы сразу открыть его пул</span>
          </div>
          <div class="grid-5" style="gap:8px;">
            ${[1, 2, 3, 4, 5].map((slot) => {
              const m = activeRoster.find((x) => x.slot === slot);
              const r = ROLE_META[slot];
              return `
                <button type="button" class="nav-player-card" style="--p-accent:${r.accent};" data-nav-team-sid="${m?.steam_account_id || 0}" title="Открыть пул героев: ${esc(m?.custom_name || r.name)}">
                  <span style="position:relative;z-index:1;font-size:10px;font-weight:800;color:${r.accent};">POS ${slot} · ${r.name.split(" ")[0]}</span>
                  ${m?.avatar ? `<img class="avatar-img" style="width:38px;height:38px;" src="${esc(m.avatar)}" alt="" />` : `<div class="avatar-img" style="width:38px;height:38px;"></div>`}
                  <span class="fw-700" style="position:relative;z-index:1;font-size:12px;color:var(--text-strong);overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:100%;">${esc(m?.custom_name || r.name)}</span>
                  <span class="nav-player-cta">Открыть пул →</span>
                </button>`;
            }).join("")}
          </div>
        </div>`,
    },
    {
      tab: "matches",
      title: "Матчи",
      accent: "#ff8b5c",
      glow: "rgba(255,139,92,0.18)",
      badge: "Разбор и ошибки",
      heroSlug: "phantom_assassin",
      heroId: 44,
      why: "Пост-матч разбор игр стака: графики перевеса, дуэли 10 игроков и поиск системных ошибок команды.",
      how: [
        "Графики перевеса по золоту, вероятности победы и киллам + таймлайн ключевых событий и драк.",
        "Сравнение всех 10 игроков по позициям (KDA, DPM, GPM vs визави) и ключевые ошибки матча.",
        "Вкладка «Ошибки команды»: сливы перевеса (Throw), реализация +4k NW, статистика линий Radiant / Dire и точки роста каждого игрока.",
      ],
      renderDemo: () => `
        <div class="nav-demo-box">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
            <span class="fw-700" style="font-size:12px;color:#ff8b5c;">Живая анимация графика перевеса (Networth / Камбэк)</span>
            <div style="display:flex;gap:5px;">
              <span class="badge" style="background:#133624;color:#56e37a;">Камбэк +12.4k</span>
              <span class="badge" style="background:#332810;color:#f0b429;">IMP +24.8</span>
            </div>
          </div>
          <svg viewBox="0 0 460 110" style="width:100%;height:105px;display:block;">
            <line x1="10" y1="58" x2="450" y2="58" stroke="rgba(148,163,184,0.28)" stroke-dasharray="4 4" />
            <text x="12" y="52" fill="#94a3b8" font-size="9">0k NW</text>
            <text x="12" y="18" fill="#56e37a" font-size="9">+14k</text>
            <text x="12" y="102" fill="#ff7b7b" font-size="9">-6k</text>
            <polyline class="nav-demo-line" points="14,58 55,66 95,78 140,86 185,74 225,52 270,38 315,44 360,24 405,16 446,12" fill="none" stroke="#56e37a" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" />
            <circle cx="140" cy="86" r="4" fill="#ff7b7b" />
            <circle cx="270" cy="38" r="4" fill="#f0b429" />
            <circle cx="446" cy="12" r="4.5" fill="#56e37a" />
          </svg>
        </div>`,
    },
    {
      tab: "draft",
      title: "Draft Simulator 9000",
      accent: "#fb7185",
      glow: "rgba(251,113,133,0.18)",
      badge: "Драфт 5 на 5 и P(Win)",
      heroSlug: "primal_beast",
      heroId: 137,
      why: "Сборка и проверка драфта до старта матча: линии, синергии, тактические выводы и прогноз победы P(Win).",
      how: [
        "Пошаговый мастер «Подобрать пик» проведёт от Carry до Hard Support, пересчитывая рекомендации на каждом шаге.",
        "Быстрый поиск героев (EN/RU и сокращения AM, PA, DS) для наших 5 слотов и 5 слотов врага.",
        "Глубокие выводы: контроль сквозь BKB, баланс физ/маг урона, пуш вышек (включая Viper с Shard), Рошан и вклад факторов в P(Win).",
      ],
      renderDemo: () => `
        <div class="nav-demo-box">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
            <span class="fw-700" style="font-size:12px;color:#fb7185;">Пошаговый подбор POS 1 → POS 5 и оценка P(Win)</span>
            <span class="badge" style="background:#133624;color:#56e37a;font-weight:800;">P(Win): 74.2% · Фаворит</span>
          </div>
          <div class="grid-5" style="gap:6px;">
            ${[
              ["s1", "POS 1", "troll_warlord", "Troll"],
              ["s2", "POS 2", "primal_beast", "Primal"],
              ["s3", "POS 3", "dark_seer", "Dark Seer"],
              ["s4", "POS 4", "grimstroke", "Grimstroke"],
              ["s5", "POS 5", "dazzle", "Dazzle"],
            ].map(([cls, pos, slug, nm]) => `
              <div class="nav-demo-slot ${cls}" data-nav-go="draft" title="Открыть Draft Simulator 9000">
                <span style="font-size:9.5px;font-weight:800;color:#94a3b8;">${pos}</span>
                <img src="${heroPortrait(slug)}" alt="${nm}" style="width:100%;aspect-ratio:16/9;object-fit:cover;border-radius:5px;" />
                <span style="font-size:10.5px;font-weight:700;">${nm}</span>
              </div>
            `).join("")}
          </div>
          <div style="display:flex;flex-direction:column;gap:4px;">
            <div style="display:flex;justify-content:space-between;font-size:11px;"><span>Шанс победы драфта</span><b class="text-green">74.2%</b></div>
            <div class="bar-track"><div class="bar-fill nav-demo-bar" style="width:74%;background:linear-gradient(90deg,#2ea043,#56e37a);"></div></div>
          </div>
        </div>`,
    },
    {
      tab: "profile",
      title: "Профиль",
      accent: "#a78bfa",
      glow: "rgba(167,139,250,0.18)",
      badge: "Личный прогресс",
      heroSlug: "dazzle",
      heroId: 50,
      why: "Индивидуальная статистика и график прогресса любого игрока по SteamID64 с мгновенной сменой профиля.",
      how: [
        "Загружайте профиль по SteamID64, Steam32 или ссылке — недавние профили сохраняются для переключения в 1 клик.",
        "KPI формы: тренд винрейта за последние 10/30 игр, IMP, KDA, GPM/XPM, график прогресса (WR / IMP / GPM) и разбивка по ролям.",
        "Таблица лучших героев и 30 последних матчей с предметами; клик по герою открывает гайд под ранг этого игрока.",
      ],
      renderDemo: () => `
        <div class="nav-demo-box">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
            <span class="fw-700" style="font-size:12px;color:#a78bfa;">Попробуйте прямо сейчас — введите SteamID64</span>
            <span class="badge" style="background:#133624;color:#56e37a;">Тренд +10.0% WR</span>
          </div>
          <form id="nav-demo-prof-form" class="toolbar-row" style="gap:7px;">
            <input id="nav-demo-prof-in" class="text-input" placeholder="SteamID64 (7656119...) или ссылка STRATZ/Steam..." value="${esc(state.profileSteamId || "")}" style="flex:1;min-width:190px;padding:6px 10px;font-size:12px;" />
            <button type="submit" class="btn btn-sm btn-primary">Открыть профиль →</button>
          </form>
          <svg viewBox="0 0 460 72" style="width:100%;height:68px;display:block;">
            <line x1="10" y1="38" x2="450" y2="38" stroke="rgba(240,180,41,0.35)" stroke-dasharray="4 4" />
            <polyline class="nav-demo-line" points="14,52 68,46 122,56 176,42 230,34 284,38 338,24 392,18 446,12" fill="none" stroke="#a78bfa" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round" />
            <circle cx="338" cy="24" r="3.5" fill="#56e37a" />
            <circle cx="446" cy="12" r="4" fill="#56e37a" />
          </svg>
        </div>`,
    },
  ];

  const activeIdx = Math.max(0, Math.min(sections.length - 1, Number(state.navigatorActiveIdx || 0)));
  const cur = sections[activeIdx];

  view.innerHTML = `
    <!-- Esports Hero Welcome Banner with Live 3D Hero Render -->
    <section class="nav-hero" style="--stage-accent:${cur.glow};">
      <div style="display:flex;flex-direction:column;gap:14px;position:relative;z-index:2;">
        <div style="display:flex;gap:8px;flex-wrap:wrap;">
          <span class="nav-hero-stat-pill"><span style="color:#f0b429;">●</span> Dota 2 Meta &amp; Team Tracker</span>
          <span class="nav-hero-stat-pill">${heroesCnt} героев</span>
          <span class="nav-hero-stat-pill">${activeRoster.length}/5 в команде</span>
        </div>
        <h1 class="nav-hero-title" style="margin:0;">Твой командный центр аналитики и драфта в Dota 2</h1>
        <div style="font-size:13.5px;color:#cbd5e1;line-height:1.5;max-width:580px;">
          Выбирай раздел ниже, чтобы посмотреть, как он работает вживую, или сразу переходи к мете, драфту, разбору матчей и личному профилю.
        </div>
        <div class="toolbar-row" style="gap:8px;margin-top:2px;">
          <button type="button" class="btn btn-primary" data-nav-go="draft">Открыть Draft Simulator 9000</button>
          <button type="button" class="btn btn-cyan" data-nav-go="overview">К обзору меты</button>
          <button type="button" class="btn btn-gold" data-nav-go="profile">Мой профиль (Steam64)</button>
        </div>
      </div>

      <div class="nav-hero-visual">
        <div class="nav-hero-aura" style="background:radial-gradient(circle, ${cur.glow} 0%, transparent 70%);"></div>
        <video
          class="nav-hero-video"
          autoplay
          loop
          muted
          playsinline
          poster="${heroPortrait(cur.heroSlug)}"
          src="${heroRenderWebm(cur.heroSlug)}"
        ></video>
      </div>
    </section>

    <!-- Interactive Showcase Tour -->
    <section style="display:flex;flex-direction:column;gap:10px;">
      <div class="page-header" style="gap:8px;flex-wrap:wrap;">
        <div class="section-title" style="font-size:16px;">Интерактивный тур по разделам (${activeIdx + 1}/${sections.length})</div>
        <div class="toolbar-row" style="gap:6px;">
          <button type="button" id="nav-tour-prev" class="btn btn-sm">← Назад</button>
          <button type="button" id="nav-tour-next" class="btn btn-sm btn-cyan">Дальше →</button>
        </div>
      </div>

      <div class="nav-tour">
        <div class="nav-tour-rail">
          ${sections.map((s, idx) => `
            <button type="button" class="nav-tour-tab ${idx === activeIdx ? "active" : ""}" style="--tab-accent:${s.accent};" data-nav-tour-idx="${idx}">
              <img class="nav-tour-thumb" src="${heroPortrait(s.heroSlug)}" alt="" />
              <div style="min-width:0;flex:1;">
                <div class="fw-800" style="font-size:13px;color:${idx === activeIdx ? s.accent : "var(--text-strong)"};">${esc(s.title)}</div>
                <div class="muted-label" style="font-size:11px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${esc(s.badge)}</div>
              </div>
              <span class="nav-tour-arrow" style="font-size:12px;color:${idx === activeIdx ? s.accent : "#64748b"};font-weight:800;">→</span>
            </button>
          `).join("")}
        </div>

        <div class="nav-stage" style="--stage-glow:${cur.glow};border-color:${cur.accent}44;">
          <div class="nav-stage-top">
            <div style="display:flex;flex-direction:column;gap:8px;">
              <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
                <span class="fw-800" style="font-size:20px;color:${cur.accent};">${esc(cur.title)}</span>
                <span class="badge" style="background:#182230;color:#cbd5e1;border:1px solid var(--border);">${esc(cur.badge)}</span>
              </div>
              <div style="font-size:13.5px;font-weight:600;color:var(--text-strong);line-height:1.45;">
                ${esc(cur.why)}
              </div>
              <div style="display:flex;flex-direction:column;gap:5px;margin-top:2px;">
                ${cur.how.map((line) => `
                  <div style="font-size:12.5px;color:#cbd5e1;line-height:1.42;display:flex;gap:7px;">
                    <span style="color:${cur.accent};font-weight:800;">▸</span>
                    <span>${esc(line)}</span>
                  </div>
                `).join("")}
              </div>
            </div>
            <div class="nav-stage-video-wrap">
              <video
                class="nav-stage-video"
                autoplay
                loop
                muted
                playsinline
                poster="${heroPortrait(cur.heroSlug)}"
                src="${heroRenderWebm(cur.heroSlug)}"
              ></video>
            </div>
          </div>

          ${cur.renderDemo()}

          <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;margin-top:auto;">
            <span class="muted-label" style="font-size:11.5px;">Шаг ${activeIdx + 1} из ${sections.length} · Нажимайте на разделы слева для переключения</span>
            <button type="button" class="btn nav-cta-btn" style="background:${cur.glow};color:${cur.accent};border:1px solid ${cur.accent}70;font-weight:700;" data-nav-go="${cur.tab}">Перейти в «${esc(cur.title)}» →</button>
          </div>
        </div>
      </div>
    </section>

    <!-- Visual Quick-Launch Grid for All 6 Sections -->
    <section style="display:flex;flex-direction:column;gap:10px;">
      <div class="section-title" style="font-size:16px;">Все разделы сайта</div>
      <div class="grid-3">
        ${sections.map((s) => `
          <div class="nav-tile" style="--tile-accent:${s.accent};" data-nav-go="${s.tab}">
            <div class="nav-tile-banner">
              <img src="${heroPortrait(s.heroSlug)}" alt="${esc(s.title)}" />
              <div class="nav-tile-scrim"></div>
              <div class="nav-tile-head">
                <span class="fw-800" style="font-size:15px;color:${s.accent};">${esc(s.title)}</span>
                <span class="badge" style="background:rgba(13,20,30,0.82);color:#e2e8f0;border:1px solid rgba(255,255,255,0.12);">${esc(s.badge)}</span>
              </div>
            </div>
            <div class="nav-tile-body">
              <div style="font-size:12.5px;color:#cbd5e1;line-height:1.45;">${esc(s.why)}</div>
              <div style="margin-top:auto;display:flex;justify-content:flex-end;">
                <span class="nav-tile-arrow" style="font-size:12px;font-weight:800;color:${s.accent};">Открыть →</span>
              </div>
            </div>
          </div>
        `).join("")}
      </div>
    </section>
  `;

  view.querySelectorAll("[data-nav-go]").forEach((el) => {
    el.addEventListener("click", () => switchTab(el.dataset.navGo));
  });
  view.querySelectorAll("[data-nav-tour-idx]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.navigatorActiveIdx = Number(btn.dataset.navTourIdx);
      renderNavigator(view);
    });
  });
  view.querySelector("#nav-tour-prev")?.addEventListener("click", () => {
    state.navigatorActiveIdx = (activeIdx - 1 + sections.length) % sections.length;
    renderNavigator(view);
  });
  view.querySelector("#nav-tour-next")?.addEventListener("click", () => {
    state.navigatorActiveIdx = (activeIdx + 1) % sections.length;
    renderNavigator(view);
  });
  view.querySelectorAll("[data-nav-team-sid]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const sid = Number(btn.dataset.navTeamSid || 0);
      if (sid > 0) state.teamSelectedSid = sid;
      switchTab("team");
    });
  });
  view.querySelectorAll("[data-nav-ov-rank]").forEach((btn) => {
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      state.overviewRankTier = btn.dataset.navOvRank;
      renderNavigator(view);
    });
  });
  view.querySelectorAll("[data-nav-preview-hero]").forEach((el) => {
    el.addEventListener("click", (e) => {
      e.stopPropagation();
      openHeroBuildsModal(Number(el.dataset.navPreviewHero), el.dataset.navPreviewPos || "AUTO", state.overviewRankTier || "IMMORTAL");
    });
  });
  view.querySelector("#nav-demo-prof-form")?.addEventListener("submit", (e) => {
    e.preventDefault();
    const val = (view.querySelector("#nav-demo-prof-in")?.value || "").trim();
    if (!val) return toast("Введите SteamID64 или ссылку профиля!", "err");
    state.profileSteamId = val;
    state.profileData = null;
    switchTab("profile");
  });
}

// ------------------------------------------------------------------
// 6. SETTINGS
// ------------------------------------------------------------------
async function renderSettings(view) {
  const data = await api("/api/settings");
  const auth = data.auth || { admin_required: false, is_admin: true, token_locked: false };
  const lim = data.limits;
  const hourPct = Math.round((lim.hour_remaining / Math.max(1, lim.hour_limit)) * 100);
  const dayPct = Math.round((lim.day_remaining / Math.max(1, lim.day_limit)) * 100);
  const curTheme = document.documentElement.dataset.theme || data.theme || "dark";
  const curFont = document.documentElement.dataset.font || data.font_preset || "onest";

  view.innerHTML = `
    <div class="section-title">Настройки и диагностика</div>

    ${auth.admin_required ? `
      <div class="card" style="display:flex;flex-direction:column;gap:10px;border-color:${auth.is_admin ? "#24663c" : "var(--border)"};">
        <div class="page-header">
          <div class="fw-700">Режим администратора</div>
          <span class="badge" style="background:${auth.is_admin ? "#133624" : "#212a36"};color:${auth.is_admin ? "#56e37a" : "#9fb0c7"};padding:4px 10px;">
            ${auth.is_admin ? "Вы вошли как администратор" : "Режим просмотра (гость)"}
          </span>
        </div>
        <div class="muted-label">
          ${auth.is_admin
            ? "Доступны редактирование состава команды, смена ролей в аналитике и синхронизация с STRATZ API."
            : "Просмотр всей статистики, графиков, билдов и Draft Simulator 9000 открыт всем. Введите пароль администратора, чтобы редактировать состав или обновлять базу."}
        </div>
        ${auth.is_admin ? `
          <div class="toolbar-row">
            <button type="button" id="s-admin-logout" class="btn btn-ghost">Выйти из режима администратора</button>
          </div>
        ` : `
          <div class="toolbar-row">
            <input id="s-admin-pw" type="password" class="text-input" placeholder="Пароль администратора..." style="flex:1;max-width:320px;" />
            <button type="button" id="s-admin-login" class="btn btn-gold">Войти</button>
          </div>
        `}
      </div>` : ""}

    <div class="card" style="display:flex;flex-direction:column;gap:12px;">
      <div class="fw-700">Оформление интерфейса ${auth.admin_required && !auth.is_admin ? `<span class="muted-label" style="font-weight:500;">(сохраняется локально в вашем браузере)</span>` : ""}</div>
      <div class="toolbar-row">
        <label class="muted-label">Тема:</label>
        <select id="s-theme" class="select-input">
          <option value="dark" ${curTheme === "dark" ? "selected" : ""}>Тёмная (STRATZ Dark)</option>
          <option value="oled" ${curTheme === "oled" ? "selected" : ""}>OLED Black</option>
          <option value="light" ${curTheme === "light" ? "selected" : ""}>Светлая (Daylight)</option>
        </select>
        <label class="muted-label">Шрифт:</label>
        <select id="s-font" class="select-input">
          <option value="onest" ${curFont === "onest" ? "selected" : ""}>Onest (по умолчанию)</option>
          <option value="inter" ${curFont === "inter" ? "selected" : ""}>Inter (эталон дашбордов)</option>
          <option value="golos" ${curFont === "golos" ? "selected" : ""}>Golos Text (чёткий русский)</option>
          <option value="ibm_plex" ${curFont === "ibm_plex" ? "selected" : ""}>IBM Plex Sans (строгий)</option>
          <option value="rubik" ${curFont === "rubik" ? "selected" : ""}>Rubik (игровой UI)</option>
          <option value="manrope_exo" ${curFont === "manrope_exo" ? "selected" : ""}>Manrope + Exo 2</option>
        </select>
      </div>
    </div>

    <div class="card" style="display:flex;flex-direction:column;gap:10px;">
      <div class="page-header">
        <div class="fw-700">STRATZ GraphQL API токен</div>
        <span class="badge" style="background:${data.has_token ? "#133624" : "#3b171b"};color:${data.has_token ? "#56e37a" : "#ff7b7b"};padding:3px 9px;">
          ${data.has_token ? "Активен" : "Не задан"}
        </span>
      </div>
      ${auth.token_locked ? `
        <div class="chip" style="font-size:12.5px;color:#9fb0c7;">
          Токен хранится в зашифрованных переменных сервера — просмотр и изменение через веб-интерфейс отключены в целях безопасности.
        </div>
        ${auth.is_admin ? `<div class="toolbar-row"><button type="button" id="s-check-conn" class="btn">Проверить связь</button><span id="s-conn-out" class="muted-label"></span></div>` : ""}
      ` : `
        <div class="muted-label">Получите бесплатный ключ на <a href="https://stratz.com/api" target="_blank" style="color:#7dd3fc;">https://stratz.com/api</a> (15 000 запросов/день). Сохраняется локально в <code>.env</code>.</div>
        <div class="toolbar-row">
          <input id="s-token-in" type="password" class="text-input" placeholder="${data.has_token ? "Токен задан (введите новый для замены)..." : "Вставьте JWT-токен STRATZ..."}" style="flex:1;" />
          <button type="button" id="s-save-token" class="btn btn-primary">Сохранить ключ</button>
          <button type="button" id="s-check-conn" class="btn">Проверить связь</button>
        </div>
        <div id="s-conn-out" class="muted-label">Статус токена: ${data.has_token ? "активен" : "не задан"}</div>
      `}
    </div>

    <div class="card" style="display:flex;flex-direction:column;gap:10px;">
      <div class="fw-700">Монитор лимитов STRATZ API</div>
      <div>
        <div class="muted-label" style="margin-bottom:4px;">Часовой лимит: осталось ${lim.hour_remaining} из ${lim.hour_limit} (потрачено: ${lim.hour_used})</div>
        <div class="bar-track" style="height:10px;"><div class="bar-fill" style="width:${hourPct}%;background:#2ea043;"></div></div>
      </div>
      <div>
        <div class="muted-label" style="margin-bottom:4px;">Суточный лимит: осталось ${lim.day_remaining} из ${lim.day_limit} (потрачено сегодня: ${lim.day_used})</div>
        <div class="bar-track" style="height:10px;"><div class="bar-fill" style="width:${dayPct}%;background:#2ea043;"></div></div>
      </div>
      <div class="muted-label">Иконки в локальном кэше: героев ${data.icons.heroes}, предметов ${data.icons.items}</div>
      <div class="data-table-wrap">
        <table class="data-table">
          <thead><tr><th>Время (UTC)</th><th>Провайдер</th><th>Операция</th><th>Статус</th><th>мс</th></tr></thead>
          <tbody>
            ${(data.recent_logs || []).map((lg) => `
              <tr>
                <td class="text-muted">${esc(lg.created_at)}</td>
                <td>${esc(lg.provider)}</td>
                <td>${esc(lg.operation)}</td>
                <td>${lg.status_code || "ERR"}</td>
                <td class="text-muted">${lg.duration_ms || 0}</td>
              </tr>
            `).join("")}
          </tbody>
        </table>
      </div>
    </div>
  `;

  const saveAppearance = async () => {
    const theme = view.querySelector("#s-theme").value;
    const font_preset = view.querySelector("#s-font").value;
    document.documentElement.dataset.theme = theme;
    document.documentElement.dataset.font = font_preset;
    try {
      localStorage.setItem("dota_theme", theme);
      localStorage.setItem("dota_font", font_preset);
    } catch {}
    await api("/api/settings/appearance", { method: "POST", body: JSON.stringify({ theme, font_preset }) });
    toast("Оформление сохранено!");
  };
  view.querySelector("#s-theme").addEventListener("change", saveAppearance);
  view.querySelector("#s-font").addEventListener("change", saveAppearance);

  const doAdminLogin = async () => {
    const pw = view.querySelector("#s-admin-pw")?.value || "";
    try {
      const res = await api("/api/auth/login", { method: "POST", body: JSON.stringify({ password: pw }) });
      setAdminToken(res.admin_token || "");
      await refreshBootstrap();
      toast("Режим администратора активирован!");
      renderSettings(view);
    } catch (err) {
      toast(err.message, "err");
    }
  };
  view.querySelector("#s-admin-login")?.addEventListener("click", doAdminLogin);
  view.querySelector("#s-admin-pw")?.addEventListener("keydown", (e) => { if (e.key === "Enter") doAdminLogin(); });
  view.querySelector("#s-admin-logout")?.addEventListener("click", async () => {
    setAdminToken("");
    await refreshBootstrap();
    toast("Вышли из режима администратора.");
    renderSettings(view);
  });

  view.querySelector("#s-save-token")?.addEventListener("click", async () => {
    const tok = view.querySelector("#s-token-in").value.trim();
    try {
      const res = await api("/api/settings/token", { method: "POST", body: JSON.stringify({ token: tok }) });
      await refreshBootstrap();
      toast(res.has_token ? "STRATZ API ключ сохранён!" : "Ключ очищен.");
      renderSettings(view);
    } catch (err) {
      toast(err.message, "err");
    }
  });
  view.querySelector("#s-check-conn")?.addEventListener("click", async () => {
    const out = view.querySelector("#s-conn-out");
    if (out) out.textContent = "Проверка соединения...";
    try {
      const res = await api("/api/settings/check-connection", { method: "POST" });
      if (out) out.textContent = res.summary;
    } catch (err) {
      if (out) out.textContent = err.message;
      toast(err.message, "err");
    }
  });
}

init().catch((err) => {
  document.getElementById("main-view").innerHTML = `<div class="card text-red">Ошибка запуска: ${esc(err.message)}</div>`;
});
