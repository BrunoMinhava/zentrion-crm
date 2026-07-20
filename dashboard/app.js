/**
 * Zentrion CRM — Dashboard Frontend
 * ================================================================================
 * What this is:
 *     One big vanilla JS file that runs the whole dashboard SPA: renders and
 *     manages Orçamentos (quotes), NEF supplier purchase-order documents, a
 *     per-employee Calendar with recurrence, Web Push subscriptions, and
 *     Excel import/export/sync — all talking to the FastAPI backend's JSON API.
 *
 * How data moves:
 *     Backend REST API (app.routers.*) <-> fetch() calls in this file ->
 *     DOM rendering via innerHTML template strings. No virtual DOM, no
 *     framework, just plain DOM updates.
 *
 * What it needs around it:
 *     - dashboard/index.html (the static shell this script attaches to)
 *     - dashboard/sw.js (registered for Web Push)
 *     - Backend endpoints under /api/* (check each function's doc comment
 *       to see which endpoint it hits)
 *
 * Heads up:
 *     There's no build step or bundler — this gets loaded straight up via
 *     <script src="app.js?v=NN">. Cache-busting is manual, so bump the ?v=
 *     query param in index.html whenever you touch this file.
 *
 * Project: Zentrion CRM — portfolio/demo project
 * ================================================================================
 */

// ── DOM references: Orçamentos CRM list & toolbar ──────────────────────────────
const tbody = document.getElementById("orcamentosList");
const tbodyFt = document.getElementById("tbodyFt");

const q = document.getElementById("q");
const estado = document.getElementById("estado");
const syncBtn = document.getElementById("syncBtn");
const refreshBtn = document.getElementById("refreshBtn");
const importExcelBtn = document.getElementById("importExcelBtn");
const syncStatus = document.getElementById("syncStatus");
const saveAllBtn = document.getElementById("saveAllBtn");
const saveAllInfo = document.getElementById("saveAllInfo");
const exportCsvBtn = document.getElementById("exportCsvBtn");
const prioridadeFiltro = document.getElementById("prioridadeFiltro");
const tagFiltro = document.getElementById("tagFiltro");
const notificationsBox = document.getElementById("notificationsBox");
const alertsSummary = document.getElementById("alertsSummary");
const alertDetailBox = document.getElementById("alertDetailBox");
const quickFilterBtns = Array.from(document.querySelectorAll(".quick-filter-btn"));
const modeBtns = Array.from(document.querySelectorAll(".mode-btn"));

const tabCrmBtn = document.getElementById("tabCrmBtn");
const tabAlertsBtn = document.getElementById("tabAlertsBtn");
const tabNefsBtn = document.getElementById("tabNefsBtn");
const tabCalBtn = document.getElementById("tabCalBtn");
const crmView = document.getElementById("crmView");
const alertsView = document.getElementById("alertsView");
const nefsView = document.getElementById("nefsView");
const calendarView = document.getElementById("calendarView");
const crmFiltersCard = document.getElementById("crmFiltersCard");
const nefActionsCard = document.getElementById("nefActionsCard");

// ── Calendar state ──────────────────────────────────────────────────────────
const CAL_EMPLOYEES = [
  { key: "rui_almeida",   label: "Rui Almeida"    },
  { key: "tiago_ramos",   label: "Tiago Ramos"    },
  { key: "marta_ferreira",label: "Marta Ferreira" },
  { key: "geral",         label: "Geral"          },
];
const CAL_UNIT_PT = {
  seconds: ["segundo","segundos"], minutes: ["minuto","minutos"],
  hours: ["hora","horas"], days: ["dia","dias"],
  weeks: ["semana","semanas"], months: ["mês","meses"], years: ["ano","anos"],
};
let _calOwner = "rui_almeida";
let _calAllEvents = [];
let _calEditId = null;
let _calNotifGranted = false;
let _calShownNotifIds = new Set(); // track already-shown notifications this session

const nefPdfInput = document.getElementById("nefPdfInput");
const uploadNefBtn = document.getElementById("uploadNefBtn");
const syncNefBtn = document.getElementById("syncNefBtn");
const nefStatus = document.getElementById("nefStatus");
const nefSuppliersList = document.getElementById("nefSuppliersList");
const nefDocsList = document.getElementById("nefDocsList");
const nefDetailTitle = document.getElementById("nefDetailTitle");
const nefPdfFrame = document.getElementById("nefPdfFrame");
const nefMeta = document.getElementById("nefMeta");
const nefItemsTbody = document.getElementById("nefItemsTbody");
const nefRawText = document.getElementById("nefRawText");
const nefSupplierSearch = document.getElementById("nefSupplierSearch");
const nefDocSearch = document.getElementById("nefDocSearch");
const nefDetailModal = document.getElementById("nefDetailModal");
const closeNefDetailModal = document.getElementById("closeNefDetailModal");
const syncNefBtnInline = document.getElementById("syncNefBtnInline");
const triggerUploadInline = document.getElementById("triggerUploadInline");
const openQuickNefUpload = document.getElementById("openQuickNefUpload");
const nefSelectionTitle = document.getElementById("nefSelectionTitle");
const nefSelectionText = document.getElementById("nefSelectionText");
const nefDocsTitle = document.getElementById("nefDocsTitle");
const nefEstadoFilter = document.getElementById("nefEstadoFilter");
const nefKpiFornecedores = document.getElementById("nefKpiFornecedores");
const nefKpiTotal = document.getElementById("nefKpiTotal");
const nefKpiPendentes = document.getElementById("nefKpiPendentes");
const nefKpiConcluidas = document.getElementById("nefKpiConcluidas");
const nefKpiValor = document.getElementById("nefKpiValor");

const modalNefUpload = document.getElementById("modalNefUpload");
const closeModalNefUpload = document.getElementById("closeModalNefUpload");
const cancelNefSaveBtn = document.getElementById("cancelNefSaveBtn");
const confirmNefSaveBtn = document.getElementById("confirmNefSaveBtn");
const uploadSupplierName = document.getElementById("uploadSupplierName");
const uploadSupplierDocNumber = document.getElementById("uploadSupplierDocNumber");
const uploadSupplierDocDate = document.getElementById("uploadSupplierDocDate");
const uploadSupplierTotal = document.getElementById("uploadSupplierTotal");
const uploadOurNefRef = document.getElementById("uploadOurNefRef");
const uploadNefNotes = document.getElementById("uploadNefNotes");

const kAtivo = document.getElementById("kAtivo");
const kConfirmar = document.getElementById("kConfirmar");
const kConcluido = document.getElementById("kConcluido");
const kNao = document.getElementById("kNao");
const kFollow = document.getElementById("kFollow");
const kNovosMes = document.getElementById("kNovosMes");
const kConversaoMes = document.getElementById("kConversaoMes");

const modal = document.getElementById("modal");
const closeModal = document.getElementById("closeModal");
const modalRef = document.getElementById("modalRef");
const mTo = document.getElementById("mTo");
const mSubj = document.getElementById("mSubj");
const mBody = document.getElementById("mBody");
const copyBtn = document.getElementById("copyBtn");
const openMailBtn = document.getElementById("openMailBtn");

const modalFt = document.getElementById("modalFt");
const closeModalFt = document.getElementById("closeModalFt");
const modalFtRef = document.getElementById("modalFtRef");
const ftOrSelect = document.getElementById("ftOrSelect");
const confirmAssocBtn = document.getElementById("confirmAssocBtn");
const ftRefInput = document.getElementById("ftRefInput");
let currentFtRef = "";

const modalCliente = document.getElementById("modalCliente");
const closeModalCliente = document.getElementById("closeModalCliente");
const cliEmail = document.getElementById("cliEmail");
const cliStats = document.getElementById("cliStats");
const cliHist = document.getElementById("cliHist");
const modalOrcamento = document.getElementById("modalOrcamento");
const closeModalOrcamento = document.getElementById("closeModalOrcamento");
const orcDetailRef = document.getElementById("orcDetailRef");
const orcDetailCliente = document.getElementById("orcDetailCliente");
const orcDetailEmail = document.getElementById("orcDetailEmail");
const orcDetailFt = document.getElementById("orcDetailFt");
const orcDetailEstado = document.getElementById("orcDetailEstado");
const orcDetailPrioridade = document.getElementById("orcDetailPrioridade");
const orcDetailTags = document.getElementById("orcDetailTags");
const orcDetailNotas = document.getElementById("orcDetailNotas");
const orcDetailMotivo = document.getElementById("orcDetailMotivo");
const orcDetailSeen = document.getElementById("orcDetailSeen");
const orcDetailHot = document.getElementById("orcDetailHot");
const orcTimeline = document.getElementById("orcTimeline");
const orcTasks = document.getElementById("orcTasks");
const orcTaskTitle = document.getElementById("orcTaskTitle");
const orcTaskPriority = document.getElementById("orcTaskPriority");
const orcPdfStatus = document.getElementById("orcPdfStatus");
const orcPdfInput = document.getElementById("orcPdfInput");
const orcPdfUploadBtn = document.getElementById("orcPdfUploadBtn");
const addOrcTaskBtn = document.getElementById("addOrcTaskBtn");
const applyOrcDetailBtn = document.getElementById("applyOrcDetailBtn");

let currentSupplierId = null;
let currentDocumentId = null;
let _currentMoradasEntrega = [];
let pendingNefUpload = null;
let allNefSuppliers = [];
let allNefDocuments = [];
let currentOrRows = [];
let currentOrcamentoRef = "";
const rowsByRef = new Map();
const pendingRows = new Map();
let _autoSaveTimer = null;
/**
 * Debounces `saveAllOrcamentos()` after an inline field edit.
 *
 * Fires on every keystroke in an editable Orçamento field. Each keystroke
 * restarts a 1.8s timer, so a burst of edits ends up as one batched save
 * (POST /api/orcamentos/guardar_lote) instead of a request per keystroke.
 *
 * @returns {void}
 */
function scheduleAutoSave() {
  clearTimeout(_autoSaveTimer);
  _autoSaveTimer = setTimeout(() => { if (pendingRows.size > 0) saveAllOrcamentos(); }, 1800);
}
let syncInProgress = false;
let autoSyncMinutes = 30;
let autoSyncTimer = null;
const seenInFlight = new Set();
const seenLocally = new Set();
let activeQuickFilter = "";
let activeViewMode = "operacional";
let selectedAlert = null;

const toastContainer = document.getElementById("toast-container");
/**
 * Pops up a transient toast in the corner toast stack.
 *
 * This is the one and only user-facing feedback mechanism we use across the
 * whole file, for both successes and errors from API calls (see Task 2 in
 * the module history — that's when we wired the silent `catch` blocks to
 * actually call this instead of failing quietly).
 *
 * @param {string} message - Text to display (already user-facing, in Portuguese).
 * @param {string} [type="info"] - Visual/semantic variant: "info" | "success" | "error" | "warning".
 * @param {number} [duration=3500] - Milliseconds before the toast fades out and removes itself.
 * @returns {void}
 */
function showToast(message, type = "info", duration = 3500) {
  if (!toastContainer) return;
  const toast = document.createElement("div");
  toast.className = `toast ${type}`;
  toast.textContent = message;
  toastContainer.appendChild(toast);
  setTimeout(() => {
    toast.classList.add("fade-out");
    toast.addEventListener("animationend", () => toast.remove(), { once: true });
  }, duration);
}

/**
 * Animates a KPI element's text counting up from its current value to `target`.
 *
 * Purely cosmetic — an eased count-up via requestAnimationFrame — so the KPI
 * tiles (Ativo/Confirmar/Concluído/etc.) don't just snap to a new number.
 *
 * @param {HTMLElement} el - Element whose textContent is animated.
 * @param {number} target - Final numeric value to land on.
 * @param {string} [suffix=""] - Text appended after the number (e.g. "%").
 * @param {number} [duration=700] - Animation length in milliseconds.
 * @returns {void}
 */
function countUp(el, target, suffix = "", duration = 700) {
  if (!el) return;
  const from = parseInt(el.textContent) || 0;
  if (from === target) { el.textContent = target + suffix; return; }
  const start = Date.now();
  function tick() {
    const progress = Math.min((Date.now() - start) / duration, 1);
    const ease = 1 - Math.pow(1 - progress, 3);
    el.textContent = Math.round(from + (target - from) * ease) + suffix;
    if (progress < 1) requestAnimationFrame(tick);
    else el.textContent = target + suffix;
  }
  requestAnimationFrame(tick);
}

// Maps an Orçamento/NEF "estado" string to its badge CSS modifier class.
// Nothing fancy — just a lookup so the badge gets the right color.
function badgeClass(est){
  if(est === "Concluído" || est === "Concluída") return "concluido";
  if(est === "Não comprado") return "nao";
  if(est === "A confirmar" || est === "Pendente" || est === "Incompleta") return "confirmar";
  if(est === "Chegou") return "ativo";
  return "ativo";
}

/**
 * HTML-escapes a string before it gets dropped into an innerHTML template
 * literal, so markup/attribute injection can't sneak in through API- or
 * user-sourced values (customer names, notes, filenames, etc.).
 *
 * This is the only escaping helper in the whole file — any template string
 * that embeds untrusted data should route it through here first.
 *
 * @param {string} s - Raw value to encode (falsy values become "").
 * @returns {string} The value with &, <, >, ", ' replaced by HTML entities.
 */
function esc(s){
  return (s || "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

const ESTADOS_ORCAMENTO = ["Ativo", "A confirmar", "Concluído", "Não comprado"];
const PRIORIDADES = ["Alta", "Média", "Baixa"];

// Builds the <option> HTML for the Estado <select>, marking `selected` as chosen.
function buildEstadoOptions(selected){
  return ESTADOS_ORCAMENTO.map((item) => {
    const sel = item === selected ? "selected" : "";
    return `<option value="${esc(item)}" ${sel}>${esc(item)}</option>`;
  }).join("");
}

// Builds the <option> HTML for the Prioridade <select>, marking `selected` as chosen.
function buildPrioridadeOptions(selected){
  return PRIORIDADES.map((item) => {
    const sel = item === selected ? "selected" : "";
    return `<option value="${esc(item)}" ${sel}>${esc(item)}</option>`;
  }).join("");
}

// Maps a "prioridade" string (Alta/Média/Baixa) to its badge CSS modifier class.
// Same idea as badgeClass() above, just for priority instead of estado.
function prioridadeBadgeClass(prioridade){
  const p = String(prioridade || "Média").trim();
  if (p === "Alta") return "prio-alta";
  if (p === "Baixa") return "prio-baixa";
  return "prio-media";
}

/**
 * Normalizes a money value in either pt-PT ("1.234,56") or en-US ("1234.56")
 * notation into a plain decimal string ("1234.56") that `Number()` can parse.
 *
 * We need this because money values show up in inconsistent formats — some
 * come from PDF-extracted NEF data, some from manual typing — so thousands
 * separators and decimal commas end up mixed depending on the source.
 *
 * @param {*} value - Raw value (string/number/null) possibly containing "€".
 * @returns {string} A decimal string usable with `Number(...)`, or "" if empty.
 */
function normalizeMoneyValue(value){
  let s = String(value ?? '').trim();
  if (!s) return '';
  s = s.replace(/€/g, '').replace(/\s+/g, '');
  if (s.includes(',') && s.includes('.')) {
    if (s.lastIndexOf(',') > s.lastIndexOf('.')) s = s.replace(/\./g, '').replace(',', '.');
    else s = s.replace(/,/g, '');
  } else if (s.includes(',')) {
    if (/,[0-9]{2}$/.test(s)) s = s.replace(/\./g, '').replace(',', '.');
    else s = s.replace(/,/g, '');
  }
  return s;
}

/**
 * Formats a raw money value for display as pt-PT currency, e.g. "1.234,56 €".
 *
 * @param {*} value - Raw value; gets normalized internally via `normalizeMoneyValue`.
 * @returns {string} A localized "€" string, or "—" when the value is empty/non-numeric.
 */
function formatMoney(value){
  const normalized = normalizeMoneyValue(value);
  if (!normalized) return '—';
  const num = Number(normalized);
  if (!Number.isFinite(num)) return String(value || '—');
  return new Intl.NumberFormat('pt-PT', { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(num) + ' €';
}

/**
 * Formats a raw money value for use inside an editable text <input>, e.g.
 * "1234.56" — plain decimal, no thousands separator or currency symbol.
 *
 * @param {*} value - Raw value; gets normalized internally via `normalizeMoneyValue`.
 * @returns {string} A plain decimal string suitable for an input's `value`, or "" if empty.
 */
function moneyInputValue(value){
  const normalized = normalizeMoneyValue(value);
  if (!normalized) return '';
  const num = Number(normalized);
  if (!Number.isFinite(num)) return String(value || '');
  return num.toFixed(2);
}

/**
 * Trims an ISO-ish timestamp down to a compact "YYYY-MM-DD HH:MM" form for
 * display in list rows — strips seconds, microseconds, and the "+00:00" offset.
 *
 * @param {*} value - Raw timestamp string from the backend (may be empty/null).
 * @returns {string} The compact display string, or "" if `value` is empty.
 */
function formatDateCompact(value){
  const txt = String(value || "").trim();
  if (!txt) return "";
  const cleaned = txt.replace("T", " ").replace("+00:00", "");
  const parts = cleaned.split(".");
  const base = parts[0] || cleaned;
  if (base.length >= 16) return base.slice(0, 16);
  return base;
}

// ── View/tab switching (CRM / Alerts / NEFs / Calendar) ────────────────────────

/**
 * Switches which top-level tab is visible (CRM list, Alerts, NEFs, Calendar).
 *
 * Toggles `.hidden` on each view container and flips the active state on
 * the matching tab button, then lazy-loads whatever data that tab needs.
 *
 * Gets called from the tab buttons' click handlers further down this file.
 *
 * @param {string} view - One of "crm" | "alerts" | "nefs" | "calendar".
 * @returns {void}
 */
function setActiveView(view){
  const isAlerts = view === "alerts";
  const isNefs = view === "nefs";
  const isCal = view === "calendar";
  crmView.classList.toggle("hidden", isNefs || isAlerts || isCal);
  alertsView.classList.toggle("hidden", !isAlerts);
  nefsView.classList.toggle("hidden", !isNefs);
  if (calendarView) calendarView.classList.toggle("hidden", !isCal);
  crmFiltersCard.classList.toggle("hidden", isNefs || isAlerts || isCal);
  nefActionsCard.classList.toggle("hidden", !isNefs);
  tabCrmBtn.classList.toggle("primary", !isNefs && !isAlerts && !isCal);
  tabCrmBtn.classList.toggle("ghost", isNefs || isAlerts || isCal);
  if (tabAlertsBtn) {
    tabAlertsBtn.classList.toggle("primary", isAlerts);
    tabAlertsBtn.classList.toggle("ghost", !isAlerts);
  }
  tabNefsBtn.classList.toggle("primary", isNefs);
  tabNefsBtn.classList.toggle("ghost", !isNefs);
  if (tabCalBtn) {
    tabCalBtn.classList.toggle("primary", isCal);
    tabCalBtn.classList.toggle("ghost", !isCal);
  }

  if (isNefs) { loadNefSuppliers(); loadNefKpis(); }
  if (isAlerts) loadAlertsTab();
  if (isCal) { _requestCalNotifPermission(); loadCalendarEvents(); }
}

/**
 * Recomputes and animates the CRM KPI tiles (Ativo/A confirmar/Concluído/
 * Não comprado/Follow-up/Pipeline value) from whatever rows are loaded.
 *
 * This is pure client-side aggregation over already-fetched data — no API call.
 *
 * @param {Array<object>} rows - Orçamento rows as returned by GET /api/emails.
 * @returns {void}
 */
function updateKPIs(rows){
  const count = (s) => rows.filter(r => r.estado === s).length;
  if (kAtivo) countUp(kAtivo, count("Ativo"));
  if (kConfirmar) countUp(kConfirmar, count("A confirmar"));
  if (kConcluido) countUp(kConcluido, count("Concluído"));
  if (kNao) countUp(kNao, count("Não comprado"));
  if (kFollow) countUp(kFollow, rows.filter(r => r.follow_up === 1 || (Number(r.days_no_reply||0) >= 7 && r.estado !== "Concluído" && r.estado !== "Não comprado")).length);
  const kPipeline = document.getElementById("kPipeline");
  if (kPipeline) {
    const activeRows = rows.filter(r => r.estado !== "Concluído" && r.estado !== "Não comprado");
    const total = activeRows.reduce((sum, r) => sum + (r.valor || 0), 0);
    const withValor = activeRows.filter(r => r.valor).length;
    kPipeline.textContent = withValor > 0
      ? `€ ${total.toLocaleString("pt-PT", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
      : "—";
  }
}

// ── Orçamento inline editing: pending-change tracking & optimistic UI ──────────
// The fields a card row / detail modal can edit inline before a batched save.
const EDITABLE_FIELDS = [
  "cliente",
  "email",
  "ft_associada",
  "estado",
  "notas",
  "prioridade",
  "tags",
  "motivo_perdido",
  "seen",
  "hot_cliente",
  "valor",
];

/**
 * Coerces a raw editable-field value into its canonical stored form —
 * trimmed, case-normalized, restricted to a known enum, whatever applies —
 * so that dirty-checking against the base row stays stable no matter how
 * the user actually typed it.
 *
 * @param {string} field - One of `EDITABLE_FIELDS`.
 * @param {*} value - Raw value from the input/select element.
 * @returns {string} The normalized value.
 */
function normalizeEditableValue(field, value){
  const raw = value == null ? "" : String(value);
  if (field === "email") return raw.trim().toLowerCase();
  if (field === "ft_associada") return raw.trim().toUpperCase().replace(/\s+/g, "");
  if (field === "estado") return ESTADOS_ORCAMENTO.includes(raw.trim()) ? raw.trim() : "Ativo";
  if (field === "prioridade") return PRIORIDADES.includes(raw.trim()) ? raw.trim() : "Média";
  if (field === "tags") return raw.split(",").map((part) => part.trim()).filter(Boolean).join(", ");
  if (field === "motivo_perdido") return raw.trim();
  if (field === "seen") return ["1", "true", "sim", "yes"].includes(raw.trim().toLowerCase()) ? "1" : "0";
  if (field === "hot_cliente") return ["1", "true", "sim", "yes"].includes(raw.trim().toLowerCase()) ? "1" : "0";
  if (field === "notas") return raw.trim();
  return raw.trim();
}

// Returns the last-loaded-from-server row for `ref` — no pending edits applied.
function getBaseRow(ref){
  return rowsByRef.get(ref) || {};
}

// Returns the row for `ref` with any unsaved (`pendingRows`) edits layered on top.
function getMergedRow(ref){
  const base = getBaseRow(ref);
  const pending = pendingRows.get(ref) || {};
  return { ...base, ...pending };
}

// Whether the Orçamento at `ref` is flagged "new"/unseen (is_new === 1).
function isOrcamentoNovo(ref){
  const row = getMergedRow(ref);
  return Number(row.is_new || 0) === 1;
}

// Finds the rendered `.orc-card` DOM node for a given Orçamento reference.
function getRowElementByRef(ref){
  return Array.from(tbody.querySelectorAll(".orc-card[data-ref]")).find((card) => card.dataset.ref === ref) || null;
}

// Updates an Estado badge's class/text in place, without re-rendering the whole card.
function updateEstadoBadgeElement(badgeEl, estadoValue){
  if (!badgeEl) return;
  const estadoFinal = normalizeEditableValue("estado", estadoValue || "Ativo");
  badgeEl.className = `badge ${badgeClass(estadoFinal)}`;
  badgeEl.textContent = estadoFinal;
}

/**
 * Keeps the "Guardar alterações" button/label and the dirty-row highlight
 * (`.card-dirty`) in sync with how many edits are sitting in `pendingRows`.
 *
 * Gets called after anything that adds or removes a pending edit.
 *
 * @returns {void}
 */
function refreshSaveAllUI(){
  const changedCount = pendingRows.size;

  if (saveAllBtn) {
    saveAllBtn.disabled = changedCount === 0;
    saveAllBtn.textContent = changedCount > 0 ? `Guardar alterações (${changedCount})` : "Guardar alterações";
  }

  if (saveAllInfo) {
    saveAllInfo.textContent = changedCount > 0
      ? `${changedCount} orçamento(s) com alterações por guardar`
      : "Sem alterações por guardar";
  }

  tbody.querySelectorAll(".orc-card[data-ref]").forEach((card) => {
    const ref = card.dataset.ref || "";
    card.classList.toggle("card-dirty", pendingRows.has(ref));
  });
}

/**
 * Records an in-progress edit to one field of one Orçamento in `pendingRows`,
 * or clears it if the new value matches the base row again — i.e. the user
 * undid their change back to the last-saved state. Doesn't touch the network;
 * persistence happens later via `saveAllOrcamentos()`
 * (POST /api/orcamentos/guardar_lote), scheduled by `scheduleAutoSave()`.
 *
 * @param {string} ref - Orçamento referência (primary key).
 * @param {string} field - One of `EDITABLE_FIELDS`.
 * @param {*} value - New raw value from the input/select.
 * @returns {void}
 */
function setPendingField(ref, field, value){
  if (!ref || !EDITABLE_FIELDS.includes(field)) return;
  const base = getBaseRow(ref);
  if (!base || !base.referencia) return;

  const normalized = normalizeEditableValue(field, value);
  const currentPending = pendingRows.get(ref) || {};
  const nextPending = { ...currentPending, [field]: normalized };

  let isDirty = false;
  for (const f of EDITABLE_FIELDS) {
    const baseVal = normalizeEditableValue(f, base[f] || "");
    const nextVal = normalizeEditableValue(f, (nextPending[f] !== undefined ? nextPending[f] : base[f]) || "");
    if (baseVal !== nextVal) {
      isDirty = true;
      break;
    }
  }

  if (isDirty) pendingRows.set(ref, nextPending);
  else pendingRows.delete(ref);

  refreshSaveAllUI();
}

/**
 * Re-renders one Orçamento card's inputs/badges from `getMergedRow(ref)`
 * without rebuilding the whole list. We use this after a pending-field edit
 * or a seen/unseen toggle, just to keep that one visible card in sync.
 *
 * @param {string} ref - Orçamento referência.
 * @returns {void}
 */
function updateRowFromMerged(ref){
  const card = getRowElementByRef(ref);
  if (!card) return;
  const merged = getMergedRow(ref);
  const base = getBaseRow(ref);

  const clienteInput = card.querySelector("input[data-field='cliente']");
  const emailInput = card.querySelector("input[data-field='email']");
  const ftInput = card.querySelector("input[data-field='ft_associada']");
  const estadoInput = card.querySelector("select[data-field='estado']");
  const prioridadeInput = card.querySelector("select[data-field='prioridade']");
  const tagsInput = card.querySelector("input[data-field='tags']");
  const notasInput = card.querySelector("input[data-field='notas']");
  const stateBadge = card.querySelector("[data-state-badge]");
  const prioridadeBadge = card.querySelector("[data-prio-badge]");
  const followupSlot = card.querySelector("[data-followup-slot]");
  const seenBtn = card.querySelector("[data-toggle-seen]");
  const dateEl = card.querySelector("[data-date-envio]");

  if (clienteInput) clienteInput.value = merged.cliente || "";
  if (emailInput) emailInput.value = merged.email || "";
  if (ftInput) ftInput.value = merged.ft_associada || "";
  if (estadoInput) estadoInput.value = normalizeEditableValue("estado", merged.estado || "Ativo");
  if (prioridadeInput) prioridadeInput.value = normalizeEditableValue("prioridade", merged.prioridade || "Média");
  if (tagsInput) tagsInput.value = Array.isArray(merged.tags) ? merged.tags.join(", ") : (merged.tags || merged.tags_text || "");
  if (notasInput) notasInput.value = merged.notas || "";
  if (dateEl) dateEl.textContent = formatDateCompact(merged.data_envio || base.data_envio || "");
  updateEstadoBadgeElement(stateBadge, merged.estado || "Ativo");
  if (prioridadeBadge) {
    const p = normalizeEditableValue("prioridade", merged.prioridade || "Média");
    prioridadeBadge.className = `badge ${prioridadeBadgeClass(p)}`;
    prioridadeBadge.textContent = p;
  }
  if (seenBtn) {
    const isSeen = Number(merged.seen || 0) === 1;
    seenBtn.textContent = isSeen ? "Não lido" : "Marcar lido";
  }
  const isNewVisual = Number(merged.is_new || 0) === 1 || Number(merged.seen || 0) === 0;
  card.classList.toggle("card-new", isNewVisual);
  const refSlot = card.querySelector(".orc-ident-main");
  if (refSlot) {
    const currentBadge = refSlot.querySelector("[data-new-badge]");
    if (isNewVisual && !currentBadge) {
      refSlot.insertAdjacentHTML("beforeend", `<span class="badge novo" data-new-badge>Novo</span>`);
    }
    if (!isNewVisual && currentBadge) currentBadge.remove();
  }
  if (followupSlot) followupSlot.innerHTML = buildFollowupBadge({ ...base, ...merged });
}

/**
 * Fills in the Orçamento detail modal's fields (cliente, email, estado,
 * notas, PDF status, ...) from the merged (base + pending) row data.
 *
 * @param {string} ref - Orçamento referência to display.
 * @returns {void}
 */
function fillOrcamentoDetail(ref){
  const data = getMergedRow(ref);
  if (!data || !data.referencia) return;

  if (orcDetailRef) orcDetailRef.textContent = data.referencia;
  if (orcDetailCliente) orcDetailCliente.value = data.cliente || "";
  if (orcDetailEmail) orcDetailEmail.value = data.email || "";
  if (orcDetailFt) orcDetailFt.value = data.ft_associada || "";
  if (orcDetailEstado) orcDetailEstado.value = normalizeEditableValue("estado", data.estado || "Ativo");
  if (orcDetailPrioridade) orcDetailPrioridade.value = normalizeEditableValue("prioridade", data.prioridade || "Média");
  if (orcDetailTags) orcDetailTags.value = Array.isArray(data.tags) ? data.tags.join(", ") : (data.tags || data.tags_text || "");
  if (orcDetailNotas) orcDetailNotas.value = data.notas || "";
  if (orcDetailMotivo) orcDetailMotivo.value = data.motivo_perdido || "";
  if (orcDetailSeen) orcDetailSeen.checked = Number(data.seen || 0) === 1;
  if (orcDetailHot) orcDetailHot.checked = Number(data.hot_cliente || 0) === 1;
  if (orcPdfStatus) {
    if (data.has_pdf && data.pdf_url) {
      const enc = encodeURIComponent(data.referencia);
      orcPdfStatus.innerHTML = `
        <div class="orc-pdf-actions">
          <a href="/api/orcamentos/${enc}/pdf" target="_blank" class="btn ghost">Ver PDF</a>
          <a href="/api/orcamentos/${enc}/pdf?download=true" download class="btn ghost">Download</a>
        </div>`;
    } else {
      orcPdfStatus.innerHTML = `<p class="orc-pdf-none">Nenhum PDF carregado ainda.</p>`;
    }
  }
}

/**
 * Opens the Orçamento detail modal for `ref`: marks it as seen, fills in
 * the form fields, and kicks off loading the timeline
 * (GET /api/orcamentos/{ref}/timeline) and tasks (GET /api/orcamentos/{ref}/tasks).
 *
 * @param {string} ref - Orçamento referência to open.
 * @returns {void}
 */
function openOrcamentoDetail(ref){
  if (!ref) return;
  currentOrcamentoRef = ref;
  markOrcamentoAsSeen(ref);
  fillOrcamentoDetail(ref);
  loadOrcamentoTimeline(ref);
  loadOrcamentoTasks(ref);
  if (modalOrcamento) modalOrcamento.classList.remove("hidden");
}

// Hides the Orçamento detail modal and forgets the "currently open" reference.
function closeOrcamentoDetail(){
  if (modalOrcamento) modalOrcamento.classList.add("hidden");
  currentOrcamentoRef = "";
}

/**
 * Clears the local "novo"/unseen visual state for an Orçamento — card badge,
 * `is_new`/`seen` flags on the in-memory row — ahead of (and independent
 * from) the server actually confirming the "marcar visto" call. Keeps the
 * UI feeling responsive instead of waiting on the network.
 *
 * @param {string} ref - Orçamento referência.
 * @returns {void}
 */
function clearNovoLocal(ref){
  seenLocally.add(ref);
  const base = rowsByRef.get(ref);
  if (base) {
    base.is_new = 0;
    base.seen = 1;
  }

  const idx = currentOrRows.findIndex((r) => (r && r.referencia) === ref);
  if (idx >= 0 && currentOrRows[idx]) {
    currentOrRows[idx].is_new = 0;
    currentOrRows[idx].seen = 1;
  }

  const card = getRowElementByRef(ref);
  if (card) {
    card.classList.remove("card-new");
    const badge = card.querySelector("[data-new-badge]");
    if (badge) badge.remove();
  }
}

/**
 * Marks an Orçamento as seen/read — optimistically in the UI, and on the
 * server via `POST /api/orcamentos/marcar_visto?or_ref=...`.
 *
 * Guards against duplicate in-flight calls for the same ref (`seenInFlight`)
 * and does nothing if it's already seen. We let network failures pass
 * silently here (see the inner try/catch) since worst case, the backend
 * just marks it seen on the next click or reload.
 *
 * @param {string} ref - Orçamento referência to mark as seen.
 * @returns {Promise<void>}
 */
async function markOrcamentoAsSeen(ref){
  const row = getMergedRow(ref);
  if (!ref || Number(row.seen || 0) === 1 || seenInFlight.has(ref)) return;
  seenInFlight.add(ref);
  clearNovoLocal(ref);
  const currentPending = pendingRows.get(ref);
  if (currentPending && Object.prototype.hasOwnProperty.call(currentPending, "seen")) {
    delete currentPending.seen;
    if (Object.keys(currentPending).length > 0) pendingRows.set(ref, currentPending);
    else pendingRows.delete(ref);
    refreshSaveAllUI();
  }

  try {
    await fetch(`/api/orcamentos/marcar_visto?${new URLSearchParams({ or_ref: ref }).toString()}`, {
      method: "POST",
    });
  } catch (_err) {
    // Sem bloqueio: no pior cenário o backend marca no próximo clique/reload.
  } finally {
    seenInFlight.delete(ref);
  }
}

// Returns "Follow-up" badge HTML when a row is flagged or stale (>=7 days no reply), otherwise "".
function buildFollowupBadge(row){
  const estadoAtual = row.estado || "Ativo";
  if (estadoAtual === "Concluído" || estadoAtual === "Não comprado") return "";
  if (row.follow_up === 1 || Number(row.days_no_reply || 0) >= 7) {
    return `<span class="badge followup">Follow-up</span>`;
  }
  return "";
}

/**
 * Saves every pending Orçamento edit in one batch via
 * `POST /api/orcamentos/guardar_lote` (body: `{ rows: [...] }`), then clears
 * `pendingRows` and re-fetches the list (`load()`) and the pending faturas
 * panel (`loadFtPendentes()`) once it succeeds.
 *
 * Gets triggered by the "Guardar alterações" button, by
 * `scheduleAutoSave()`'s debounce timer, and by a few inline actions
 * (estado/prioridade change).
 *
 * @returns {Promise<void>}
 */
async function saveAllOrcamentos(){
  if (pendingRows.size === 0) return;

  const rowsPayload = Array.from(pendingRows.keys()).map((ref) => {
    const merged = getMergedRow(ref);
    return {
      referencia: ref,
      cliente: merged.cliente || "",
      email: merged.email || "",
      ft_associada: merged.ft_associada || "",
      estado: normalizeEditableValue("estado", merged.estado || "Ativo"),
      notas: merged.notas || "",
      prioridade: normalizeEditableValue("prioridade", merged.prioridade || "Média"),
      tags: Array.isArray(merged.tags) ? merged.tags.join(", ") : (merged.tags || merged.tags_text || ""),
      motivo_perdido: merged.motivo_perdido || "",
      seen: Number(merged.seen || 0) === 1 ? 1 : 0,
      hot_cliente: Number(merged.hot_cliente || 0) === 1 ? 1 : 0,
    };
  });

  if (saveAllBtn) saveAllBtn.disabled = true;
  syncStatus.textContent = `a guardar ${rowsPayload.length} alterações...`;

  const res = await fetch("/api/orcamentos/guardar_lote", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ rows: rowsPayload }),
  });
  const j = await res.json();

  if (!res.ok || j.ok === false) {
    syncStatus.textContent = "erro ao guardar";
    showToast(j.error || "Erro ao guardar alterações.", "error");
    refreshSaveAllUI();
    return;
  }

  pendingRows.clear();
  refreshSaveAllUI();

  const missingCount = (j.missing || []).length;
  syncStatus.textContent = missingCount > 0
    ? `guardado com avisos (${j.saved || rowsPayload.length})`
    : "alterações guardadas com sucesso";
  showToast(missingCount > 0 ? `Guardado com avisos (${j.saved || rowsPayload.length} registos).` : "Alterações guardadas com sucesso!", "success");

  await load();
  await loadFtPendentes();
}

// ── Orçamentos list rendering ───────────────────────────────────────────────

/**
 * Rebuilds the whole Orçamentos card list from scratch: one `.orc-card` per
 * row (identification, estado/prioridade, dados internos, ações), then wires
 * up every card's inline-edit listeners (input/change -> setPendingField +
 * scheduleAutoSave) and action buttons (follow-up, concluir, não comprado,
 * seen toggle, detail, cliente, delete).
 *
 * This is purely a DOM rebuild — it doesn't fetch anything, callers hand it
 * already-loaded rows.
 *
 * @param {Array<object>} rows - Orçamento rows as returned by GET /api/emails.
 * @returns {void}
 */
function render(rows){
  tbody.innerHTML = "";
  updateKPIs(rows);

  rows.forEach(r => {
    const merged = getMergedRow(r.referencia);
    const card = document.createElement("article");
    card.className = "orc-card";
    card.dataset.ref = r.referencia || "";
    const isNovo = Number(merged.is_new || r.is_new || 0) === 1;
    const prioridadeAtual = normalizeEditableValue("prioridade", merged.prioridade || "Média");
    const isSeen = Number(merged.seen || 0) === 1;
    const hotCliente = Number(merged.hot_cliente || 0) === 1;
    if (isNovo) card.classList.add("card-new");
    const actions = [];

    const _estadoCard = merged.estado || r.estado;
    if ((r.follow_up === 1 || Number(r.days_no_reply || 0) >= 7) && _estadoCard !== "Concluído" && _estadoCard !== "Não comprado") {
      actions.push(
        `<button class="btn" data-follow="1" data-ref="${esc(r.referencia)}">Follow-up</button>`
      );
    }

    if ((merged.estado || r.estado) !== "Concluído" && (merged.estado || r.estado) !== "Não comprado") {
      actions.push(`<button class="btn" data-mark-conc="1" data-ref="${esc(r.referencia)}">Concluir / FT</button>`);
    }

    if ((merged.estado || r.estado) !== "Não comprado") {
      actions.push(`<button class="btn" data-mark-no="1" data-ref="${esc(r.referencia)}">Não comprado</button>`);
    }

    actions.push(
      `<button class="btn ghost" data-toggle-seen="1" data-ref="${esc(r.referencia)}">${isSeen ? "Não lido" : "Marcar lido"}</button>`
    );
    actions.push(`<button class="btn ghost" data-detail="1" data-ref="${esc(r.referencia)}">Detalhe</button>`);
    actions.push(`<button class="btn" data-open-client="1" data-ref="${esc(r.referencia)}">Cliente</button>`);
    actions.push(`<button class="btn danger" data-del="1" data-ref="${esc(r.referencia)}">Eliminar</button>`);

    const tagsText = Array.isArray(merged.tags) ? merged.tags.join(", ") : (merged.tags || merged.tags_text || "");
    const followUpInfo = (r.follow_up === 1 && Number(r.days_no_reply || 0) > 0)
      ? `<small class="orc-followup-note">Sem resposta há ${esc(String(r.days_no_reply || 0))} dias</small>`
      : "";

    card.innerHTML = `
      <div class="orc-card-head">
        <div class="orc-ident-main">
          <button class="orc-ref-btn" data-open-detail="1" data-ref="${esc(r.referencia)}">${esc(r.referencia || "")}</button>
          ${isNovo ? `<span class="badge novo" data-new-badge>Novo</span>` : ""}
          ${hotCliente ? `<span class="badge hot-badge">Cliente quente</span>` : ""}
        </div>
        <div class="orc-head-right">
          <span class="orc-date" data-date-envio>${esc(formatDateCompact(r.data_envio || ""))}</span>
          ${followUpInfo}
        </div>
      </div>

      <div class="orc-card-grid">
        <section class="orc-block">
          <p class="orc-block-title">Identificação</p>
          <div class="orc-field-two">
            <div class="orc-field">
              <label>Cliente</label>
              <input class="input table-input" data-field="cliente" type="text" value="${esc(merged.cliente || "")}" />
            </div>
            <div class="orc-field">
              <label>Email</label>
              <input class="input table-input" data-field="email" type="text" value="${esc(merged.email || "")}" />
            </div>
          </div>
        </section>

        <section class="orc-block">
          <p class="orc-block-title">Estado e prioridade</p>
          <div class="orc-field-row">
            <div class="orc-field">
              <label>Estado</label>
              <select class="input table-select" data-field="estado">
                ${buildEstadoOptions(merged.estado || "Ativo")}
              </select>
            </div>
            <span class="badge ${badgeClass(merged.estado || "Ativo")}" data-state-badge>${esc(merged.estado || "Ativo")}</span>
          </div>
          <div class="orc-field-row">
            <div class="orc-field">
              <label>Prioridade</label>
              <select class="input table-select" data-field="prioridade">
                ${buildPrioridadeOptions(prioridadeAtual)}
              </select>
            </div>
            <span class="badge ${prioridadeBadgeClass(prioridadeAtual)}" data-prio-badge>${esc(prioridadeAtual)}</span>
          </div>
          <div class="orc-field">
            <label>Tags</label>
            <input class="input table-input" data-field="tags" type="text" value="${esc(tagsText)}" placeholder="Tags..." />
          </div>
          <div class="orc-inline-badges" data-followup-slot>${buildFollowupBadge({ ...r, ...merged })}</div>
        </section>

        <section class="orc-block">
          <p class="orc-block-title">Dados internos</p>
          <div class="orc-field">
            <label>FT associada</label>
            <input class="input table-input" data-field="ft_associada" type="text" value="${esc(merged.ft_associada || "")}" placeholder="FT..." />
          </div>
          <div class="orc-field">
            <label>Valor (€)</label>
            <input class="input table-input" data-field="valor" type="number" step="0.01" min="0" value="${merged.valor != null ? merged.valor : (r.valor != null ? r.valor : "")}" placeholder="Auto-detectado do PDF..." />
          </div>
          <div class="orc-field">
            <label>Notas</label>
            <input class="input table-input notes-input" data-field="notas" type="text" value="${esc(merged.notas || "")}" placeholder="Notas internas..." />
          </div>
        </section>

        <section class="orc-block orc-actions-block">
          <p class="orc-block-title">Ações</p>
          <div class="actions-stack">${actions.length ? actions.join(" ") : `<span class="small">—</span>`}</div>
        </section>
      </div>
    `;

    tbody.appendChild(card);
  });

  tbody.querySelectorAll(".orc-card[data-ref]").forEach((card) => {
    const ref = card.dataset.ref || "";
    const refBtn = card.querySelector("[data-open-detail]");
    const clienteInput = card.querySelector("input[data-field='cliente']");
    const emailInput = card.querySelector("input[data-field='email']");
    const ftInput = card.querySelector("input[data-field='ft_associada']");
    const valorInput = card.querySelector("input[data-field='valor']");
    const estadoInput = card.querySelector("select[data-field='estado']");
    const prioridadeInput = card.querySelector("select[data-field='prioridade']");
    const tagsInput = card.querySelector("input[data-field='tags']");
    const notasInput = card.querySelector("input[data-field='notas']");

    if (refBtn) {
      refBtn.addEventListener("click", (e) => {
        e.preventDefault();
        openOrcamentoDetail(ref);
      });
    }

    card.addEventListener("click", (e) => {
      if (e.target.closest("input,select,textarea,button,label,a")) return;
      markOrcamentoAsSeen(ref);
    });

    if (clienteInput) clienteInput.addEventListener("input", () => { setPendingField(ref, "cliente", clienteInput.value); scheduleAutoSave(); });
    if (emailInput) emailInput.addEventListener("input", () => { setPendingField(ref, "email", emailInput.value); scheduleAutoSave(); });
    if (ftInput) ftInput.addEventListener("input", () => { setPendingField(ref, "ft_associada", ftInput.value); scheduleAutoSave(); });
    if (valorInput) valorInput.addEventListener("input", () => { setPendingField(ref, "valor", valorInput.value); scheduleAutoSave(); });
    if (notasInput) notasInput.addEventListener("input", () => { setPendingField(ref, "notas", notasInput.value); scheduleAutoSave(); });
    if (tagsInput) tagsInput.addEventListener("input", () => { setPendingField(ref, "tags", tagsInput.value); scheduleAutoSave(); });
    if (prioridadeInput) {
      prioridadeInput.addEventListener("change", () => {
        setPendingField(ref, "prioridade", prioridadeInput.value);
        const badge = card.querySelector("[data-prio-badge]");
        if (badge) {
          badge.className = `badge ${prioridadeBadgeClass(prioridadeInput.value)}`;
          badge.textContent = prioridadeInput.value;
        }
        saveAllOrcamentos();
      });
    }
    if (estadoInput) {
      estadoInput.addEventListener("change", () => {
        setPendingField(ref, "estado", estadoInput.value);
        updateEstadoBadgeElement(card.querySelector("[data-state-badge]"), estadoInput.value);
        saveAllOrcamentos();
      });
    }
  });

  tbody.querySelectorAll("button[data-follow]").forEach(btn => {
    btn.addEventListener("click", () => {
      const ref = btn.dataset.ref || "";
      const merged = getMergedRow(ref);
      openFollow(ref, merged.email || "");
    });
  });

  tbody.querySelectorAll("button[data-detail]").forEach(btn => {
    btn.addEventListener("click", () => {
      openOrcamentoDetail(btn.dataset.ref || "");
    });
  });

  tbody.querySelectorAll("button[data-toggle-seen]").forEach(btn => {
    btn.addEventListener("click", async () => {
      const ref = btn.dataset.ref || "";
      const merged = getMergedRow(ref);
      const currentSeen = Number(merged.seen || 0) === 1;
      if (currentSeen) {
        await fetch(`/api/orcamentos/marcar_nao_lido?${new URLSearchParams({ or_ref: ref }).toString()}`, {
          method: "POST",
        });
        const base = rowsByRef.get(ref) || {};
        base.seen = 0;
        base.is_new = 1;
      } else {
        await markOrcamentoAsSeen(ref);
      }
      const existingPending = pendingRows.get(ref) || {};
      delete existingPending.seen;
      if (Object.keys(existingPending).length > 0) pendingRows.set(ref, existingPending);
      else pendingRows.delete(ref);
      refreshSaveAllUI();
      updateRowFromMerged(ref);
    });
  });

  tbody.querySelectorAll("button[data-mark-conc]").forEach(btn => {
    btn.addEventListener("click", () => openAssoc("", btn.dataset.ref));
  });

  tbody.querySelectorAll("button[data-mark-no]").forEach(btn => {
    btn.addEventListener("click", async () => {
      const ref = btn.dataset.ref || "";
      setPendingField(ref, "estado", "Não comprado");
      updateRowFromMerged(ref);
      await saveAllOrcamentos();
    });
  });

  tbody.querySelectorAll("button[data-del]").forEach(btn => {
    btn.addEventListener("click", async () => {
      const ref = btn.dataset.ref || "";
      const ok = confirm(`Eliminar o orçamento ${ref} da BD e do Excel?`);
      if (!ok) return;

      const res = await fetch(
        `/api/orcamentos/eliminar?${new URLSearchParams({ or_ref: ref }).toString()}`,
        { method: "DELETE" }
      );

      const j = await res.json();

      if (!res.ok || j.ok === false) {
        showToast(j.error || "Erro ao eliminar orçamento.", "error");
        return;
      }

      showToast(`Orçamento ${ref} eliminado.`, "success");
      await load();
      await loadFtPendentes();
    });
  });

  tbody.querySelectorAll("button[data-open-client]").forEach(btn => {
    btn.addEventListener("click", () => {
      const ref = btn.dataset.ref || "";
      const merged = getMergedRow(ref);
      const em = (merged.email || "").trim();
      if (!em) {
        showToast("Este orçamento não tem email preenchido.", "warning");
        return;
      }
      openCliente(em);
    });
  });

  refreshSaveAllUI();
}

// ── Data loading: Orçamentos list, KPIs, alerts, timeline, tasks ───────────────

/**
 * Fetches the Orçamentos list from `GET /api/emails` (with q/estado/
 * prioridade/tag/quick filters pulled from the toolbar), refreshes local
 * caches (`currentOrRows`, `rowsByRef`), drops any stale `pendingRows`
 * entries, and re-renders the list. Also refreshes the open detail modal
 * (if there is one), the advanced KPIs, and — if the Alerts tab is visible —
 * notifications.
 *
 * This is the main "refresh everything" entry point. Gets called after
 * most mutating actions and on the 30s polling interval.
 *
 * @returns {Promise<void>}
 */
async function load(){
  const params = new URLSearchParams();
  if (q && q.value.trim()) params.set("q", q.value.trim());
  if (estado && estado.value) params.set("estado", estado.value);
  if (prioridadeFiltro && prioridadeFiltro.value) params.set("prioridade", prioridadeFiltro.value);
  if (tagFiltro && tagFiltro.value.trim()) params.set("tag", tagFiltro.value.trim());
  if (activeQuickFilter) params.set("quick", activeQuickFilter);

  const res = await fetch(`/api/emails?${params.toString()}`);
  const rows = await res.json();
  currentOrRows = Array.isArray(rows) ? rows : [];
  currentOrRows.forEach((row) => {
    if (row && row.referencia && seenLocally.has(row.referencia)) {
      row.is_new = 0;
      row.seen = 1;
    }
  });

  rowsByRef.clear();
  currentOrRows.forEach((row) => {
    if (row && row.referencia) rowsByRef.set(row.referencia, row);
  });

  for (const ref of Array.from(pendingRows.keys())) {
    if (!rowsByRef.has(ref)) pendingRows.delete(ref);
  }

  render(currentOrRows);

  if (currentOrcamentoRef && modalOrcamento && !modalOrcamento.classList.contains("hidden")) {
    fillOrcamentoDetail(currentOrcamentoRef);
  }

  await loadAdvancedKpis();
  if (alertsView && !alertsView.classList.contains("hidden")) {
    await loadNotifications();
  }
}

/**
 * Fetches monthly conversion KPIs from `GET /api/crm/kpis` and updates the
 * "Novos este mês" / "Conversão mensal" tiles. Fails silently, leaving the
 * current UI as-is, since this is a secondary, non-blocking KPI refresh.
 *
 * @returns {Promise<void>}
 */
async function loadAdvancedKpis(){
  try {
    const res = await fetch("/api/crm/kpis");
    const j = await res.json();
    if (!res.ok || j.ok === false) return;
    if (kNovosMes) countUp(kNovosMes, Number(j.total_mes || 0));
    if (kConversaoMes) kConversaoMes.textContent = `${Number(j.conversao_mes || 0).toFixed(1)}%`;
  } catch (_err) {
    // Keep the current UI as-is, don't let this break anything.
  }
}

// ── Alerts tab ───────────────────────────────────────────────────────────────

/**
 * Renders the Alerts sidebar from a combined array of notification items
 * (backend alerts + client-side duplicate-detection entries), wiring each
 * item's click to select it (`renderAlertDetail`) and, optionally, jump to
 * its Orçamento. Auto-selects the first alert if nothing's selected yet.
 *
 * @param {Array<object>} items - Notification/alert objects (severity, title, detail, or_ref, ...).
 * @returns {void}
 */
function renderNotifications(items){
  if (!notificationsBox) return;
  const rows = Array.isArray(items) ? items : [];
  if (!rows.length) {
    notificationsBox.innerHTML = `<div class="notification-item">Sem alertas no momento.</div>`;
    if (alertsSummary) alertsSummary.textContent = "Sem alertas ativos";
    if (alertDetailBox) alertDetailBox.textContent = "Seleciona um alerta para veres mais informação.";
    return;
  }
  const visible = rows.slice(0, 40);
  if (alertsSummary) alertsSummary.textContent = `${visible.length} alerta(s) ativos`;
  notificationsBox.innerHTML = visible.map((item, idx) => `
    <button class="notification-item ${esc(item.severity || "info")}" data-jump-ref="${esc(item.or_ref || "")}" data-alert-index="${idx}">
      <span class="notification-title">${esc(item.title || "Alerta")}</span>
      <small>${esc(item.detail || "")}</small>
      <small><strong>${esc(item.or_ref || "—")}</strong> · ${esc(item.estado || "—")} · ${esc(item.prioridade || "—")}</small>
    </button>
  `).join("");

  notificationsBox.querySelectorAll("[data-alert-index]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const idx = Number(btn.getAttribute("data-alert-index") || 0);
      selectedAlert = visible[idx] || null;
      renderAlertDetail();
      const ref = btn.getAttribute("data-jump-ref") || "";
      if (!ref) return;
      if (crmView && !crmView.classList.contains("hidden")) {
        openOrcamentoDetail(ref);
      }
    });
  });

  if (!selectedAlert && visible.length) {
    selectedAlert = visible[0];
    renderAlertDetail();
  }
}

/**
 * Renders the detail panel for `selectedAlert` (severity, title, cliente,
 * estado, days without reply, suggestion) and wires up its "Abrir orçamento"
 * and "Marcar lido" actions.
 *
 * @returns {void}
 */
function renderAlertDetail(){
  if (!alertDetailBox) return;
  if (!selectedAlert) {
    alertDetailBox.textContent = "Seleciona um alerta para veres mais informação.";
    return;
  }
  const ref = selectedAlert.or_ref || "";
  const severity = selectedAlert.severity || "info";
  alertDetailBox.innerHTML = `
    <div class="alert-detail-card ${esc(severity)}">
      <div class="alert-detail-head">
        <span class="badge ${esc(severity)}">${esc(severity.toUpperCase())}</span>
        <strong>${esc(selectedAlert.title || "Alerta")}</strong>
      </div>
      <p>${esc(selectedAlert.detail || "")}</p>
      <p><strong>Referência:</strong> ${esc(ref || "—")}</p>
      <p><strong>Cliente:</strong> ${esc(selectedAlert.cliente || "—")}</p>
      <p><strong>Email:</strong> ${esc(selectedAlert.email || "—")}</p>
      <p><strong>Estado:</strong> ${esc(selectedAlert.estado || "—")} · <strong>Prioridade:</strong> ${esc(selectedAlert.prioridade || "—")}</p>
      <p><strong>Dias sem resposta:</strong> ${esc(String(selectedAlert.days_no_reply ?? "0"))}</p>
      <p><strong>Sugestão:</strong> ${esc(selectedAlert.suggestion || "")}</p>
      <div class="alert-detail-actions">
        <button class="btn primary" id="openAlertOrcBtn" ${ref ? "" : "disabled"}>Abrir orçamento</button>
        <button class="btn ghost" id="markAlertReadBtn" ${ref ? "" : "disabled"}>Marcar lido</button>
      </div>
    </div>
  `;
  const openBtn = document.getElementById("openAlertOrcBtn");
  const markBtn = document.getElementById("markAlertReadBtn");
  if (openBtn && ref) {
    openBtn.addEventListener("click", () => {
      setActiveView("crm");
      openOrcamentoDetail(ref);
    });
  }
  if (markBtn && ref) {
    markBtn.addEventListener("click", async () => {
      await markOrcamentoAsSeen(ref);
      await load();
      await loadAlertsTab();
    });
  }
}

/**
 * Fetches backend alert notifications (`GET /api/crm/notifications?limit=20`)
 * and possible-duplicate Orçamentos (`GET /api/orcamentos/duplicados?limit=8`)
 * in parallel, merges them, and hands the combined list off to
 * `renderNotifications`. Fails silently so a transient error doesn't block
 * the whole Alerts tab.
 *
 * @returns {Promise<void>}
 */
async function loadNotifications(){
  try {
    const [notifRes, dupRes] = await Promise.all([
      fetch("/api/crm/notifications?limit=20"),
      fetch("/api/orcamentos/duplicados?limit=8"),
    ]);
    const j = await notifRes.json();
    const dup = await dupRes.json();
    if (!notifRes.ok || j.ok === false) return;
    const duplicateNotifs = (dup.items || []).slice(0, 5).map((item) => ({
      severity: "info",
      title: `Possível duplicado (${item.total})`,
      detail: `${item.key}: ${item.refs.slice(0, 3).join(", ")}`,
      or_ref: (item.refs && item.refs[0]) || "",
    }));
    renderNotifications([...(j.notifications || []), ...duplicateNotifs]);
  } catch (_err) {
    // Just ignore it, don't block on this.
  }
}

// Refreshes everything the Alerts tab shows (KPIs + notifications) in parallel.
async function loadAlertsTab(){
  await Promise.all([loadAdvancedKpis(), loadNotifications()]);
}

// ── Orçamento detail: timeline & tasks ──────────────────────────────────────

/**
 * Renders the Orçamento detail modal's event timeline from already-fetched
 * event data (most recent 50), or an empty-state message if there's nothing.
 *
 * @param {Array<object>} events - Timeline events (title/event_type, details, at).
 * @returns {void}
 */
function renderTimeline(events){
  if (!orcTimeline) return;
  const rows = Array.isArray(events) ? events : [];
  if (!rows.length) {
    orcTimeline.innerHTML = `<div class="timeline-item"><strong>Sem histórico</strong><small>Ainda não existem eventos registados.</small></div>`;
    return;
  }
  orcTimeline.innerHTML = rows.slice(0, 50).map((ev) => `
    <div class="timeline-item">
      <strong>${esc(ev.title || ev.event_type || "Evento")}</strong>
      <small>${esc(ev.details || "")}</small>
      <span>${esc((ev.at || "").replace("T", " ").slice(0, 19))}</span>
    </div>
  `).join("");
}

/**
 * Fetches an Orçamento's event timeline via
 * `GET /api/orcamentos/{ref}/timeline?limit=80` and renders it. If it fails,
 * we render an empty timeline rather than leaving stale/loading content up.
 *
 * @param {string} ref - Orçamento referência.
 * @returns {Promise<void>}
 */
async function loadOrcamentoTimeline(ref){
  if (!ref || !orcTimeline) return;
  try {
    const res = await fetch(`/api/orcamentos/${encodeURIComponent(ref)}/timeline?limit=80`);
    const j = await res.json();
    if (!res.ok || j.ok === false) {
      renderTimeline([]);
      return;
    }
    renderTimeline(j.events || []);
  } catch (_err) {
    renderTimeline([]);
  }
}

/**
 * Renders the Orçamento detail modal's task checklist and wires each task's
 * toggle-done (`POST /api/orcamentos/tasks/{id}/toggle?done=...`) and delete
 * (`DELETE /api/orcamentos/tasks/{id}`) buttons, refreshing tasks + timeline
 * afterward either way.
 *
 * @param {Array<object>} tasks - Task objects (id, title, notes, prioridade, done).
 * @returns {void}
 */
function renderTasks(tasks){
  if (!orcTasks) return;
  const rows = Array.isArray(tasks) ? tasks : [];
  if (!rows.length) {
    orcTasks.innerHTML = `<div class="task-item empty">Sem tarefas associadas.</div>`;
    return;
  }
  orcTasks.innerHTML = rows.map((task) => `
    <div class="task-item ${Number(task.done || 0) === 1 ? "done" : ""}">
      <div class="task-main">
        <strong>${esc(task.title || "")}</strong>
        <small>${esc(task.notes || "")}</small>
      </div>
      <div class="task-meta">
        <span class="badge ${prioridadeBadgeClass(task.prioridade || "Média")}">${esc(task.prioridade || "Média")}</span>
        <button class="btn ghost" data-task-toggle="${esc(String(task.id))}" data-task-done="${Number(task.done || 0) === 1 ? 0 : 1}">${Number(task.done || 0) === 1 ? "Reabrir" : "Concluir"}</button>
        <button class="btn danger" data-task-del="${esc(String(task.id))}">Eliminar</button>
      </div>
    </div>
  `).join("");

  orcTasks.querySelectorAll("[data-task-toggle]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const id = btn.getAttribute("data-task-toggle");
      const done = btn.getAttribute("data-task-done");
      await fetch(`/api/orcamentos/tasks/${id}/toggle?${new URLSearchParams({ done }).toString()}`, { method: "POST" });
      if (currentOrcamentoRef) {
        await loadOrcamentoTasks(currentOrcamentoRef);
        await loadOrcamentoTimeline(currentOrcamentoRef);
      }
    });
  });

  orcTasks.querySelectorAll("[data-task-del]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const id = btn.getAttribute("data-task-del");
      await fetch(`/api/orcamentos/tasks/${id}`, { method: "DELETE" });
      if (currentOrcamentoRef) {
        await loadOrcamentoTasks(currentOrcamentoRef);
        await loadOrcamentoTimeline(currentOrcamentoRef);
      }
    });
  });
}

/**
 * Fetches an Orçamento's task list via `GET /api/orcamentos/{ref}/tasks`
 * and renders it. Renders an empty list if the fetch fails.
 *
 * @param {string} ref - Orçamento referência.
 * @returns {Promise<void>}
 */
async function loadOrcamentoTasks(ref){
  if (!ref || !orcTasks) return;
  try {
    const res = await fetch(`/api/orcamentos/${encodeURIComponent(ref)}/tasks`);
    const j = await res.json();
    if (!res.ok || j.ok === false) {
      renderTasks([]);
      return;
    }
    renderTasks(j.tasks || []);
  } catch (_err) {
    renderTasks([]);
  }
}

/**
 * Creates a new task on whichever Orçamento is currently open via
 * `POST /api/orcamentos/{ref}/tasks` (body: `{ title, prioridade }`), then
 * clears the title input and reloads tasks + timeline.
 *
 * @returns {Promise<void>}
 */
async function createOrcamentoTask(){
  if (!currentOrcamentoRef || !orcTaskTitle) return;
  const title = (orcTaskTitle.value || "").trim();
  if (!title) return;
  const prioridade = (orcTaskPriority && orcTaskPriority.value) || "Média";
  await fetch(`/api/orcamentos/${encodeURIComponent(currentOrcamentoRef)}/tasks`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ title, prioridade }),
  });
  orcTaskTitle.value = "";
  await loadOrcamentoTasks(currentOrcamentoRef);
  await loadOrcamentoTimeline(currentOrcamentoRef);
}

// ── Faturas (FT) pendentes panel ────────────────────────────────────────────

/**
 * Fetches faturas that are still waiting on an Orçamento association via
 * `GET /api/faturas_pendentes` and renders them as a table, wiring each
 * row's "Associar" button to `openAssoc(ft_ref)`.
 *
 * @returns {Promise<void>}
 */
async function loadFtPendentes(){
  if (!tbodyFt) return;
  const res = await fetch("/api/faturas_pendentes");
  const rows = await res.json();
  tbodyFt.innerHTML = "";

  rows.forEach(r => {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td><strong>${esc(r.ft_ref)}</strong></td>
      <td>${esc(r.date || "")}</td>
      <td>${esc((r.to || r.from) || "")}</td>
      <td>${esc(r.subject || "")}</td>
      <td><button class="btn primary" data-ft="${esc(r.ft_ref)}">Associar</button></td>
    `;
    tbodyFt.appendChild(tr);
  });

  tbodyFt.querySelectorAll("button[data-ft]").forEach(btn => {
    btn.addEventListener("click", () => openAssoc(btn.dataset.ft));
  });
}

// ── Excel import / auto-sync ────────────────────────────────────────────────

/**
 * Kicks off a server-side Excel re-import via `POST /api/import_excel`,
 * updates the sync status text with the resulting ref count, then reloads
 * the Orçamentos list and pending faturas.
 *
 * @returns {Promise<void>}
 */
async function importExcel(){
  syncStatus.textContent = "a importar excel...";
  const res = await fetch("/api/import_excel", { method: "POST" });
  const j = await res.json();

  if (j.ok === false) {
    syncStatus.textContent = "erro excel";
  } else {
    syncStatus.textContent = `excel importado (${j.refs_in_db || 0} refs)`;
  }

  await load();
  await loadFtPendentes();
}

/**
 * Fetches the configured auto-sync interval via `GET /api/settings` and
 * updates `autoSyncMinutes`. Falls back to the default (30 min) if there's
 * an error or the value doesn't make sense.
 *
 * @returns {Promise<void>}
 */
async function loadAutoSyncSettings(){
  try {
    const res = await fetch("/api/settings");
    const j = await res.json();
    const minutes = Number((j && j.auto_sync_minutes) || 30);
    if (Number.isFinite(minutes) && minutes >= 1) {
      autoSyncMinutes = Math.floor(minutes);
    }
  } catch (_err) {
    autoSyncMinutes = 30;
  }
}

/**
 * (Re)starts the periodic `runSync({ auto: true })` timer at whatever
 * interval `loadAutoSyncSettings()` configured (`autoSyncMinutes`). Clears
 * any timer that's already running first, so it's safe to call this more
 * than once.
 *
 * @returns {void}
 */
function startAutoSyncScheduler(){
  if (autoSyncTimer) clearInterval(autoSyncTimer);
  const intervalMs = autoSyncMinutes * 60 * 1000;
  autoSyncTimer = setInterval(() => {
    runSync({ auto: true });
  }, intervalMs);
}

/**
 * Runs an email sync via `POST /api/sync`, updates the sync status text and
 * shows a toast (manual runs only), then reloads Orçamentos + pending
 * faturas. Also fires off a best-effort background NEF sync
 * (`POST /api/nefs/sync`) and refreshes the NEFs tab if it's currently open.
 *
 * Guarded by `syncInProgress` so overlapping calls — a manual click landing
 * during an auto-sync, say — don't run at the same time.
 *
 * @param {object} [options]
 * @param {boolean} [options.auto=false] - Whether this is a silent, scheduled
 *   auto-sync (quieter status text, no success toast) vs. a manual click.
 * @returns {Promise<void>}
 */
async function runSync({ auto = false } = {}){
  if (syncInProgress) return;
  syncInProgress = true;

  if (auto) syncStatus.textContent = `auto-sync em curso (${autoSyncMinutes} min)...`;
  else syncStatus.textContent = "a sincronizar emails...";

  try {
    const res = await fetch("/api/sync", { method: "POST" });
    const j = await res.json();

    if (j.ok === false) {
      syncStatus.textContent = auto ? "erro auto-sync" : "erro";
      showToast(j.error || "Erro na sincronização.", "error");
    } else {
      syncStatus.textContent = auto
        ? `auto-sync ok (${j.emails_found || 0} emails)`
        : `ok (emails: ${j.emails_found}, OR: ${j.or_refs})`;
      if (!auto) showToast(`Sync completo — ${j.emails_found || 0} emails, ${j.or_refs || 0} OR refs.`, "success");
    }

    await load();
    await loadFtPendentes();

    // Also sync NEFs silently in background
    try {
      const nefRes = await fetch("/api/nefs/sync", { method: "POST" });
      const nefJ = await nefRes.json();
      if (nefJ.created > 0) {
        if (nefStatus) nefStatus.textContent = `NEFs novas: ${nefJ.created}`;
      }
      if (!nefsView.classList.contains("hidden")) {
        await loadNefSuppliers();
        await loadNefKpis();
      }
    } catch (_e) {
      // Surfaced from Task 2's hardening pass: a background NEF sync
      // failing shouldn't block the email sync above, but the user should
      // still find out their NEF data might be stale.
      showToast("Não foi possível sincronizar as NEFs em segundo plano.", "error");
    }
  } finally {
    syncInProgress = false;
  }
}

// Manual "Sincronizar" button entry point — always a non-auto sync.
async function sync(){
  await runSync({ auto: false });
}

/**
 * Fetches NEF KPI counters (`GET /api/nefs/kpis`: suppliers, total docs,
 * pendentes, concluídas, total value) and updates the NEFs tab's tiles.
 *
 * @returns {Promise<void>}
 */
async function loadNefKpis(){
  try {
    const res = await fetch("/api/nefs/kpis");
    const j = await res.json();
    if (nefKpiFornecedores) countUp(nefKpiFornecedores, j.total_suppliers ?? 0);
    if (nefKpiTotal) countUp(nefKpiTotal, j.total_docs ?? 0);
    if (nefKpiPendentes) countUp(nefKpiPendentes, j.pendentes ?? 0);
    if (nefKpiConcluidas) countUp(nefKpiConcluidas, j.concluidas ?? 0);
    if (nefKpiValor) nefKpiValor.textContent = formatMoney(String(j.total_value ?? 0));
  } catch(_e) {
    // Surfaced from Task 2's hardening pass.
    showToast("Não foi possível carregar os indicadores das NEFs.", "error");
  }
}

// ── NEF suppliers & documents list ──────────────────────────────────────────

/**
 * Fetches all NEF suppliers (`GET /api/nefs/suppliers`), renders the
 * supplier sidebar (including a "Todos os fornecedores" entry and a search
 * filter), wires each supplier button to select it and reload its documents,
 * then loads the documents list for whichever supplier is currently selected.
 *
 * @returns {Promise<void>}
 */
async function loadNefSuppliers(){
  const res = await fetch("/api/nefs/suppliers");
  const rows = await res.json();
  allNefSuppliers = rows || [];

  if (!nefSuppliersList) return;
  nefSuppliersList.innerHTML = "";

  if (!rows.length) {
    nefSuppliersList.innerHTML = '<div class="empty-state" style="margin:12px">Ainda não existem NEFs importadas.</div>';
    if (nefDocsList) nefDocsList.innerHTML = '<tr><td colspan="7" class="nef2-empty">Sem NEFs registadas.</td></tr>';
    return;
  }

  const filter = ((nefSupplierSearch && nefSupplierSearch.value) || '').trim().toLowerCase();
  const filtered = rows.filter(r => !filter || (r.name || '').toLowerCase().includes(filter) || String(r.nif || '').toLowerCase().includes(filter));

  // "Todos" button
  const totalDocs = rows.reduce((s, r) => s + (r.document_count || 0), 0);
  const allBtn = document.createElement("button");
  allBtn.className = `nef2-supplier-item all-suppliers ${currentSupplierId === null ? "active" : ""}`;
  allBtn.innerHTML = `<div class="nef2-supplier-row"><strong>Todos os fornecedores</strong><span class="list-badge">${totalDocs}</span></div>`;
  allBtn.addEventListener("click", async () => {
    currentSupplierId = null;
    currentDocumentId = null;
    if (nefDocsTitle) nefDocsTitle.textContent = "Todas as NEFs";
    await loadNefSuppliers();
    await loadNefDocuments(null);
  });
  nefSuppliersList.appendChild(allBtn);

  if (!filtered.length) {
    const emptyEl = document.createElement("div");
    emptyEl.className = "empty-state";
    emptyEl.style.margin = "12px";
    emptyEl.textContent = "Nenhum fornecedor encontrado.";
    nefSuppliersList.appendChild(emptyEl);
  }

  filtered.forEach(r => {
    const btn = document.createElement("button");
    btn.className = `nef2-supplier-item ${currentSupplierId === r.id ? "active" : ""}`;
    btn.innerHTML = `
      <div class="nef2-supplier-row"><strong>${esc(r.name)}</strong><span class="list-badge">${r.document_count}</span></div>
      <span class="list-meta">${r.document_count} NEF(s)</span>
    `;
    btn.addEventListener("click", async () => {
      currentSupplierId = r.id;
      currentDocumentId = null;
      if (nefDocsTitle) nefDocsTitle.textContent = r.name || "NEFs";
      if (nefSelectionTitle) nefSelectionTitle.textContent = r.name || "Fornecedor";
      if (nefSelectionText) nefSelectionText.textContent = `${r.document_count || 0} documento(s) disponível(is).`;
      await loadNefSuppliers();
      await loadNefDocuments(r.id);
    });
    nefSuppliersList.appendChild(btn);
  });

  await loadNefDocuments(currentSupplierId);
}

// NOTE: an earlier duplicate definition of loadNefSupplierCard() used to live
// here. JS function declarations are hoisted and the later one wins, so the
// first copy never actually ran — we removed it as dead code (the real
// implementation is further down this file).
// ── NEF PDF upload flow (preview → confirm) ─────────────────────────────────

/**
 * Opens the NEF upload-confirmation modal, pre-filled from a preview
 * payload returned by `POST /api/nefs/upload-preview`.
 *
 * @param {object|null} preview - Preview data (supplier_name, document_number,
 *   document_date, total_amount, our_nef_ref, upload_token, ...); no-ops if falsy.
 * @returns {void}
 */
function openNefUploadModal(preview){
  pendingNefUpload = preview || null;
  if (!pendingNefUpload) return;

  uploadSupplierName.value = pendingNefUpload.supplier_name || "";
  uploadSupplierDocNumber.value = pendingNefUpload.document_number || "";
  uploadSupplierDocDate.value = pendingNefUpload.document_date || "";
  uploadSupplierTotal.value = pendingNefUpload.total_amount || "";
  uploadOurNefRef.value = pendingNefUpload.our_nef_ref || pendingNefUpload.document_number || "";
  uploadNefNotes.value = "";

  modalNefUpload.classList.remove("hidden");
}

// Closes the NEF upload modal, restoring the "our NEF ref" field's fallback value.
function closeNefUploadModal(){
  modalNefUpload.classList.add("hidden");
  const fallbackRef = pendingNefUpload ? (pendingNefUpload.our_nef_ref || pendingNefUpload.document_number || "") : "";
  pendingNefUpload = null;
  uploadOurNefRef.value = fallbackRef;
  uploadNefNotes.value = "";
}

/**
 * Uploads a selected NEF PDF for parsing via
 * `POST /api/nefs/upload-preview` (multipart form, field "pdf"). If the
 * backend was confident enough to auto-match/create the supplier+document,
 * it saves immediately and the NEF views refresh; otherwise we show the
 * preview in `openNefUploadModal()` so someone can confirm it by hand.
 *
 * @returns {Promise<void>}
 */
async function uploadNef(){
  const file = nefPdfInput.files && nefPdfInput.files[0];
  if (!file) {
    nefStatus.textContent = "Seleciona um PDF";
    return;
  }

  const form = new FormData();
  form.append("pdf", file);

  nefStatus.textContent = "A ler PDF...";
  const res = await fetch("/api/nefs/upload-preview", { method: "POST", body: form });
  const j = await res.json();

  if (j.ok === false) {
    nefStatus.textContent = j.error || "Erro no upload";
    showToast(j.error || "Erro no upload do PDF.", "error");
    return;
  }

  if (j.auto_created) {
    nefStatus.textContent = `Importado: ${j.our_nef_ref || j.supplier_name}`;
    currentSupplierId = j.supplier_id;
    currentDocumentId = j.document_id;
    nefPdfInput.value = "";
    await loadNefSuppliers();
    await loadNefKpis();
    await loadNefDocuments(currentSupplierId);
    await loadNefDetail(currentDocumentId);
  } else {
    openNefUploadModal(j);
  }
}

/**
 * Confirms a pending NEF upload preview via
 * `POST /api/nefs/upload-confirm` (multipart form: upload_token,
 * our_nef_ref, notes) — "our_nef_ref" has to be filled in first. On
 * success, closes the modal and refreshes suppliers/KPIs/documents/detail.
 *
 * @returns {Promise<void>}
 */
async function confirmNefUpload(){
  if (!pendingNefUpload) return;

  const our_nef_ref = (uploadOurNefRef.value || "").trim();
  const notes = (uploadNefNotes.value || "").trim();

  if (!our_nef_ref) {
    showToast("Indica a vossa NEF interna.", "warning");
    return;
  }

  const form = new FormData();
  form.append("upload_token", pendingNefUpload.upload_token || "");
  form.append("our_nef_ref", our_nef_ref);
  form.append("notes", notes);

  nefStatus.textContent = "A guardar NEF...";
  const res = await fetch("/api/nefs/upload-confirm", { method: "POST", body: form });
  const j = await res.json();

  if (j.ok === false) {
    nefStatus.textContent = j.error || "Erro ao guardar";
    showToast(j.error || "Erro ao guardar NEF.", "error");
    return;
  }

  showToast(`NEF importada: ${j.supplier_name || our_nef_ref}.`, "success");
  nefStatus.textContent = `Importado: ${j.supplier_name}`;
  currentSupplierId = j.supplier_id;
  currentDocumentId = j.document_id;
  nefPdfInput.value = "";
  closeNefUploadModal();

  await loadNefSuppliers();
  await loadNefKpis();
  await loadNefDocuments(currentSupplierId);
  await loadNefDetail(currentDocumentId);
}

// ── Follow-up email modal ───────────────────────────────────────────────────

/**
 * Opens the follow-up email modal, pre-filled with a mailto-ready subject
 * and a Portuguese body template referencing `ref`.
 *
 * @param {string} ref - Orçamento referência to follow up on.
 * @param {string} emailAddr - Recipient email to pre-fill.
 * @returns {void}
 */
function openFollow(ref, emailAddr){
  modal.classList.remove("hidden");
  modalRef.textContent = `Ref: ${ref}`;
  mTo.value = emailAddr || "";
  mSubj.value = `Follow-up orçamento ${ref}`;
  mBody.value =
`Bom dia,

Gostaríamos de confirmar se teve oportunidade de analisar o orçamento ${ref}.

Estamos disponíveis para qualquer esclarecimento.

Cumprimentos,
Zentrion`;
}

// Closes the follow-up email modal.
function closeFollow(){
  modal.classList.add("hidden");
}

copyBtn.addEventListener("click", async () => {
  await navigator.clipboard.writeText(mBody.value);
  copyBtn.textContent = "Copiado ✓";
  setTimeout(() => copyBtn.textContent = "Copiar mensagem", 1200);
});

openMailBtn.addEventListener("click", () => {
  const to = encodeURIComponent(mTo.value || "");
  const subj = encodeURIComponent(mSubj.value || "");
  const body = encodeURIComponent(mBody.value || "");
  window.location.href = `mailto:${to}?subject=${subj}&body=${body}`;
});

closeModal.addEventListener("click", closeFollow);
modal.addEventListener("click", (e) => {
  if (e.target === modal) closeFollow();
});

// ── Associate FT (fatura) to an Orçamento modal ─────────────────────────────

/**
 * Opens the "associate FT to Orçamento" modal and fills the Orçamento
 * dropdown from `GET /api/orcamentos_abertos` (open Orçamentos only).
 *
 * @param {string} ft_ref - Fatura reference being associated (may be "" for manual entry).
 * @param {string} [preselectedOr=""] - Orçamento referência to pre-select in the dropdown.
 * @returns {Promise<void>}
 */
async function openAssoc(ft_ref, preselectedOr = ""){
  currentFtRef = ft_ref || "";
  modalFt.classList.remove("hidden");
  modalFtRef.textContent = currentFtRef ? `FT: ${currentFtRef}` : "Associar FT manual";
  ftRefInput.value = currentFtRef || "";
  ftOrSelect.innerHTML = "<option>Carregando...</option>";

  const res = await fetch("/api/orcamentos_abertos");
  const ors = await res.json();

  ftOrSelect.innerHTML = "";
  ors.forEach(o => {
    const opt = document.createElement("option");
    opt.value = o.referencia;
    opt.textContent = `${o.referencia}  (${o.estado})  ${o.email || ""}`;
    ftOrSelect.appendChild(opt);
  });

  if (ors.length === 0) {
    const opt = document.createElement("option");
    opt.value = "";
    opt.textContent = "Sem orçamentos em aberto";
    ftOrSelect.appendChild(opt);
  }

  if (preselectedOr) {
    ftOrSelect.value = preselectedOr;
  }
}

// Closes the FT-association modal and resets its transient state.
function closeAssoc(){
  modalFt.classList.add("hidden");
  currentFtRef = "";
  ftRefInput.value = "";
}

closeModalFt.addEventListener("click", closeAssoc);
modalFt.addEventListener("click", (e) => {
  if (e.target === modalFt) closeAssoc();
});

// Confirms the FT association: links ft_ref to or_ref (POST /api/associar_ft)
// if a FT ref was given, otherwise just marks the Orçamento "Concluído"
// (POST /api/definir_estado) — either way, refreshes the list and pending faturas after.
confirmAssocBtn.addEventListener("click", async () => {
  const or_ref = ftOrSelect.value;
  const ft_ref = (ftRefInput.value || currentFtRef || "").trim();

  if (!or_ref) return;

  if (ft_ref) {
    const params = new URLSearchParams({ ft_ref, or_ref });
    await fetch(`/api/associar_ft?${params.toString()}`, { method: "POST" });
  } else {
    const params = new URLSearchParams({ or_ref, estado: "Concluído" });
    await fetch(`/api/definir_estado?${params.toString()}`, { method: "POST" });
  }

  closeAssoc();
  pendingRows.delete(or_ref);
  await load();
  await loadFtPendentes();
});

// ── Cliente detail modal ────────────────────────────────────────────────────

/**
 * Opens the Cliente detail modal and fetches that customer's stats/history
 * via `GET /api/cliente?email=...` — totals by estado, conversão %, and a
 * historical Orçamentos table.
 *
 * @param {string} emailAddr - Customer email to look up.
 * @returns {Promise<void>}
 */
async function openCliente(emailAddr){
  modalCliente.classList.remove("hidden");
  cliEmail.textContent = emailAddr;
  cliStats.textContent = "a carregar...";
  cliHist.innerHTML = "";

  const res = await fetch(`/api/cliente?email=${encodeURIComponent(emailAddr)}`);
  const j = await res.json();

  const by = j.by_estado || {};
  cliStats.innerHTML = `
    <div><strong>Total:</strong> ${j.total || 0}</div>
    <div><strong>Concluídos:</strong> ${by["Concluído"] || 0}</div>
    <div><strong>Ativos:</strong> ${by["Ativo"] || 0}</div>
    <div><strong>A confirmar:</strong> ${by["A confirmar"] || 0}</div>
    <div><strong>Não comprados:</strong> ${by["Não comprado"] || 0}</div>
    <div><strong>Conversão:</strong> ${j.conversao || 0}%</div>
  `;

  (j.historico || []).forEach(h => {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td>${esc(h.referencia)}</td>
      <td>${esc(h.data_envio)}</td>
      <td><span class="badge ${badgeClass(h.estado)}">${esc(h.estado)}</span></td>
    `;
    cliHist.appendChild(tr);
  });
}

// Closes the Cliente detail modal.
function closeCliente(){
  modalCliente.classList.add("hidden");
}

closeModalCliente.addEventListener("click", closeCliente);
modalCliente.addEventListener("click", (e) => {
  if (e.target === modalCliente) closeCliente();
});

if (closeModalOrcamento) closeModalOrcamento.addEventListener("click", closeOrcamentoDetail);
if (modalOrcamento) {
  modalOrcamento.addEventListener("click", (e) => {
    if (e.target === modalOrcamento) closeOrcamentoDetail();
  });
}
// ── Orçamento detail modal: field wiring ────────────────────────────────────
// Each field below mirrors the pattern used by the card-list inputs: on
// input/change it stages the value via setPendingField() and re-renders the
// underlying card (updateRowFromMerged). Persistence still goes through the
// batched saveAllOrcamentos() call, not a per-field request.
const orcSaveStatus = document.getElementById("orcSaveStatus");
// "Guardar e fechar": flushes any pending edits (saveAllOrcamentos) before closing.
if (applyOrcDetailBtn) {
  applyOrcDetailBtn.addEventListener("click", async () => {
    if (currentOrcamentoRef) updateRowFromMerged(currentOrcamentoRef);
    if (pendingRows.size > 0) {
      applyOrcDetailBtn.disabled = true;
      applyOrcDetailBtn.textContent = "A guardar...";
      await saveAllOrcamentos();
      applyOrcDetailBtn.disabled = false;
      applyOrcDetailBtn.textContent = "Guardar e fechar";
    }
    closeOrcamentoDetail();
  });
}
if (orcDetailCliente) {
  orcDetailCliente.addEventListener("input", () => {
    if (!currentOrcamentoRef) return;
    setPendingField(currentOrcamentoRef, "cliente", orcDetailCliente.value);
    updateRowFromMerged(currentOrcamentoRef);
  });
}
if (orcDetailEmail) {
  orcDetailEmail.addEventListener("input", () => {
    if (!currentOrcamentoRef) return;
    setPendingField(currentOrcamentoRef, "email", orcDetailEmail.value);
    updateRowFromMerged(currentOrcamentoRef);
  });
}
if (orcDetailFt) {
  orcDetailFt.addEventListener("input", () => {
    if (!currentOrcamentoRef) return;
    setPendingField(currentOrcamentoRef, "ft_associada", orcDetailFt.value);
    updateRowFromMerged(currentOrcamentoRef);
  });
}
if (orcDetailEstado) {
  orcDetailEstado.addEventListener("change", () => {
    if (!currentOrcamentoRef) return;
    setPendingField(currentOrcamentoRef, "estado", orcDetailEstado.value);
    updateRowFromMerged(currentOrcamentoRef);
  });
}
if (orcDetailPrioridade) {
  orcDetailPrioridade.addEventListener("change", () => {
    if (!currentOrcamentoRef) return;
    setPendingField(currentOrcamentoRef, "prioridade", orcDetailPrioridade.value);
    updateRowFromMerged(currentOrcamentoRef);
  });
}
if (orcDetailTags) {
  orcDetailTags.addEventListener("input", () => {
    if (!currentOrcamentoRef) return;
    setPendingField(currentOrcamentoRef, "tags", orcDetailTags.value);
    updateRowFromMerged(currentOrcamentoRef);
  });
}
if (orcDetailNotas) {
  orcDetailNotas.addEventListener("input", () => {
    if (!currentOrcamentoRef) return;
    setPendingField(currentOrcamentoRef, "notas", orcDetailNotas.value);
    updateRowFromMerged(currentOrcamentoRef);
  });
}
if (orcDetailMotivo) {
  orcDetailMotivo.addEventListener("input", () => {
    if (!currentOrcamentoRef) return;
    setPendingField(currentOrcamentoRef, "motivo_perdido", orcDetailMotivo.value);
    updateRowFromMerged(currentOrcamentoRef);
  });
}
if (orcDetailSeen) {
  orcDetailSeen.addEventListener("change", () => {
    if (!currentOrcamentoRef) return;
    setPendingField(currentOrcamentoRef, "seen", orcDetailSeen.checked ? "1" : "0");
    updateRowFromMerged(currentOrcamentoRef);
  });
}
if (orcDetailHot) {
  orcDetailHot.addEventListener("change", () => {
    if (!currentOrcamentoRef) return;
    setPendingField(currentOrcamentoRef, "hot_cliente", orcDetailHot.checked ? "1" : "0");
    updateRowFromMerged(currentOrcamentoRef);
  });
}
if (addOrcTaskBtn) addOrcTaskBtn.addEventListener("click", createOrcamentoTask);

if (orcTaskTitle) {
  orcTaskTitle.addEventListener("keydown", async (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      await createOrcamentoTask();
    }
  });
}

// ── Modal open/close wiring (NEF upload modal) ──────────────────────────────
if (closeModalNefUpload) closeModalNefUpload.addEventListener("click", closeNefUploadModal);
if (cancelNefSaveBtn) cancelNefSaveBtn.addEventListener("click", closeNefUploadModal);
if (confirmNefSaveBtn) confirmNefSaveBtn.addEventListener("click", confirmNefUpload);
if (modalNefUpload) {
  modalNefUpload.addEventListener("click", (e) => {
    if (e.target === modalNefUpload) closeNefUploadModal();
  });
}

// ── Toolbar buttons & filters (CRM view) ────────────────────────────────────
if (syncBtn) syncBtn.addEventListener("click", sync);
if (saveAllBtn) saveAllBtn.addEventListener("click", saveAllOrcamentos);
if (exportCsvBtn) {
  exportCsvBtn.addEventListener("click", () => {
    const params = new URLSearchParams();
    if (q && q.value.trim()) params.set("q", q.value.trim());
    if (estado && estado.value) params.set("estado", estado.value);
    if (prioridadeFiltro && prioridadeFiltro.value) params.set("prioridade", prioridadeFiltro.value);
    if (tagFiltro && tagFiltro.value.trim()) params.set("tag", tagFiltro.value.trim());
    if (activeQuickFilter) params.set("quick", activeQuickFilter);
    params.set("format", "csv");
    window.open(`/api/orcamentos/export?${params.toString()}`, "_blank");
  });
}
if (refreshBtn) {
  refreshBtn.addEventListener("click", async () => {
    await load();
    await loadFtPendentes();
    if (!nefsView.classList.contains("hidden")) await loadNefSuppliers();
  });
}
if (importExcelBtn) importExcelBtn.addEventListener("click", importExcel);
if (uploadNefBtn) uploadNefBtn.addEventListener("click", uploadNef);
if (syncNefBtn) syncNefBtn.addEventListener("click", syncNefs);
if (estado) {
  estado.addEventListener("change", async () => {
    await load();
    await loadFtPendentes();
  });
}
if (prioridadeFiltro) prioridadeFiltro.addEventListener("change", async () => { await load(); });
if (tagFiltro) tagFiltro.addEventListener("input", async () => { await load(); });
if (q) q.addEventListener("input", async () => { await load(); });
quickFilterBtns.forEach((btn) => {
  btn.addEventListener("click", async () => {
    activeQuickFilter = btn.getAttribute("data-quick") || "";
    quickFilterBtns.forEach((item) => item.classList.toggle("active", item === btn));
    await load();
  });
});
modeBtns.forEach((btn) => {
  btn.addEventListener("click", () => {
    activeViewMode = btn.getAttribute("data-mode") || "operacional";
    modeBtns.forEach((item) => item.classList.toggle("active", item === btn));
    document.body.classList.toggle("mode-gestao", activeViewMode === "gestao");
  });
});
// ══════════════════════════════════════════════════════════════════════════════
// CALENDAR
// ══════════════════════════════════════════════════════════════════════════════

// ── Web Push / Service Worker ─────────────────────────────────────────────────

// Converts a URL-safe base64 VAPID public key into the Uint8Array form that
// PushManager.subscribe()'s applicationServerKey option expects.
function _urlBase64ToUint8Array(base64String) {
  const padding = "=".repeat((4 - base64String.length % 4) % 4);
  const base64 = (base64String + padding).replace(/-/g, "+").replace(/_/g, "/");
  const raw = atob(base64);
  return Uint8Array.from([...raw].map(c => c.charCodeAt(0)));
}

/**
 * Registers (or reuses) a browser Push subscription for the given service
 * worker registration and sends it to the backend to store, so the server
 * can push calendar-due notifications later even if the tab is closed.
 *
 * Flow: `GET /api/vapid-public-key` -> `swReg.pushManager.subscribe(...)`
 * -> `POST /api/push/subscribe` (body: the PushSubscription JSON).
 *
 * @param {ServiceWorkerRegistration} swReg - The registered service worker
 *   (see `_requestCalNotifPermission`).
 * @returns {Promise<void>}
 */
async function _registerPushSubscription(swReg) {
  try {
    const kr = await fetch("/api/vapid-public-key");
    if (!kr.ok) return;
    const { publicKey } = await kr.json();
    if (!publicKey) return;

    let sub = await swReg.pushManager.getSubscription();
    if (!sub) {
      sub = await swReg.pushManager.subscribe({
        userVisibleOnly: true,
        applicationServerKey: _urlBase64ToUint8Array(publicKey),
      });
    }
    await fetch("/api/push/subscribe", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(sub.toJSON()),
    });
  } catch (_e) {
    // Surfaced from Task 2's hardening pass: push isn't supported by the
    // browser, was denied, or the subscribe/register call just failed.
    showToast("Não foi possível ativar as notificações push.", "error");
  }
}

/**
 * Asks for browser Notification permission for the Calendar feature and,
 * if it's granted, registers the service worker (`/sw.js`) and its Push
 * subscription. Runs when the Calendar tab opens and once on page load.
 *
 * @returns {Promise<void>}
 */
async function _requestCalNotifPermission() {
  if (!("Notification" in window)) return;
  if (Notification.permission === "granted") { _calNotifGranted = true; }
  else if (Notification.permission !== "denied") {
    const r = await Notification.requestPermission();
    _calNotifGranted = r === "granted";
  }

  // Register service worker and push subscription
  if (_calNotifGranted && "serviceWorker" in navigator) {
    try {
      const reg = await navigator.serviceWorker.register("/sw.js", { scope: "/" });
      await navigator.serviceWorker.ready;
      await _registerPushSubscription(reg);
    } catch (_e) {
      // Surfaced from Task 2's hardening pass: service worker registration
      // failed, so calendar push notifications just won't work here.
      showToast("Não foi possível ativar as notificações do calendário.", "error");
    }
  }
}

// Formats an ISO "YYYY-MM-DDTHH:MM:SS" calendar event date as "DD/MM/YYYY[ HH:MM]".
function _fmtCalDate(isoStr) {
  if (!isoStr) return "";
  try {
    const [datePart, timePart] = isoStr.split("T");
    const [y, m, d] = datePart.split("-");
    return timePart ? `${d}/${m}/${y} ${timePart.slice(0,5)}` : `${d}/${m}/${y}`;
  } catch(_e) { return isoStr; }
}

// Builds a human-readable Portuguese recurrence label ("Uma vez" / "De 3 em 3 dias") for an event.
function _calRecLabel(ev) {
  if (ev.recurrence === "once") return "Uma vez";
  if (ev.recurrence === "repeat") {
    const val = ev.repeat_value || 1;
    const unit = ev.repeat_unit || "days";
    const names = CAL_UNIT_PT[unit] || [unit, unit];
    return `De ${val} em ${val} ${val === 1 ? names[0] : names[1]}`;
  }
  return ev.recurrence || "Uma vez";
}

/**
 * Fetches all calendar events via `GET /api/calendar/events`, stashes them
 * in `_calAllEvents`, and re-renders the event list and the overdue badge.
 *
 * @returns {Promise<void>}
 */
async function loadCalendarEvents() {
  try {
    const r = await fetch("/api/calendar/events");
    if (!r.ok) return;
    _calAllEvents = await r.json();
    renderCalendarEvents();
    _calUpdateBadge();
  } catch(_e) {
    // Surfaced from Task 2's hardening pass.
    showToast("Não foi possível carregar os eventos do calendário.", "error");
  }
}

/**
 * Renders the event-card list for whichever `_calOwner` is currently
 * selected, highlighting overdue events, and wires each card's edit
 * (`openCalEventModal`), delete (`DELETE /api/calendar/events/{id}`), and
 * "Feito / Próximo" dismiss (`POST /api/calendar/events/{id}/dismiss`) actions.
 *
 * @returns {void}
 */
function renderCalendarEvents() {
  const list = document.getElementById("calendarList");
  if (!list) return;
  const events = _calAllEvents.filter(e => e.owner === _calOwner && e.active);
  if (!events.length) {
    const ownerLabel = CAL_EMPLOYEES.find(x => x.key === _calOwner)?.label || _calOwner;
    list.innerHTML = `<div class="cal-empty">Sem eventos para <strong>${esc(ownerLabel)}</strong>.<br>Clica em <em>+ Novo evento</em> para adicionar.</div>`;
    return;
  }
  const now = new Date();
  list.innerHTML = events.map(ev => {
    const overdue = ev.next_due && new Date(ev.next_due) <= now;
    return `<div class="cal-event-card ${overdue ? "cal-overdue" : ""}">
      <div class="cal-event-head">
        <div class="cal-event-title">${esc(ev.title)}</div>
        <div class="cal-event-actions">
          <button class="btn-xs btn ghost" data-cal-edit="${esc(String(ev.id))}">Editar</button>
          <button class="btn-xs btn danger" data-cal-del="${esc(String(ev.id))}">✕</button>
        </div>
      </div>
      ${ev.notes ? `<div class="cal-event-notes">${esc(ev.notes)}</div>` : ""}
      <div class="cal-event-meta">
        ${ev.next_due ? `<span class="cal-badge ${overdue ? "cal-badge-overdue" : ""}">📅 ${esc(_fmtCalDate(ev.next_due))}</span>` : ""}
        <span class="cal-badge cal-badge-rec">🔁 ${esc(_calRecLabel(ev))}</span>
        ${overdue ? `<button class="btn-xs btn primary" data-cal-dismiss="${esc(String(ev.id))}">✓ Feito / Próximo</button>` : ""}
      </div>
    </div>`;
  }).join("");

  list.querySelectorAll("[data-cal-edit]").forEach(btn => {
    btn.onclick = () => openCalEventModal(parseInt(btn.getAttribute("data-cal-edit")));
  });
  list.querySelectorAll("[data-cal-del]").forEach(btn => {
    btn.onclick = async () => {
      if (!confirm("Apagar este evento?")) return;
      await fetch(`/api/calendar/events/${btn.getAttribute("data-cal-del")}`, { method: "DELETE" });
      await loadCalendarEvents();
    };
  });
  list.querySelectorAll("[data-cal-dismiss]").forEach(btn => {
    btn.onclick = async () => {
      const id = btn.getAttribute("data-cal-dismiss");
      await fetch(`/api/calendar/events/${id}/dismiss`, { method: "POST" });
      _calShownNotifIds.delete(parseInt(id));
      await loadCalendarEvents();
      _renderCalDuePanel();
    };
  });
}

// Updates the calendar sidebar badge/pill counts from the overdue events in `_calAllEvents`.
function _calUpdateBadge() {
  const badge = document.getElementById("calSidebarBadge");
  const pill  = document.getElementById("calPendingInfo");
  const now = new Date();
  const overdue = _calAllEvents.filter(e => e.active && e.next_due && new Date(e.next_due) <= now);
  if (badge) {
    badge.textContent = overdue.length;
    badge.style.display = overdue.length ? "inline-flex" : "none";
  }
  if (pill) {
    if (overdue.length) { pill.textContent = `${overdue.length} pendente${overdue.length > 1 ? "s" : ""}`; pill.style.display = "inline"; }
    else { pill.style.display = "none"; }
  }
}

// ── Floating due-panel ────────────────────────────────────────────────────────

let _calDuePanelEvents = []; // events currently shown in panel

/**
 * Renders the floating "due now" panel from `_calDuePanelEvents`, wiring up
 * each card's close (local dismiss only), "Feito / Próximo" (calls
 * `POST /api/calendar/events/{id}/dismiss`, then reloads), and "Ver
 * calendário" (jumps to the event's owner tab) actions.
 *
 * @returns {void}
 */
function _renderCalDuePanel() {
  const panel = document.getElementById("calDuePanel");
  if (!panel) return;
  if (!_calDuePanelEvents.length) { panel.style.display = "none"; panel.innerHTML = ""; return; }
  panel.style.display = "flex";
  panel.innerHTML = _calDuePanelEvents.map(ev => {
    const ownerLabel = CAL_EMPLOYEES.find(x => x.key === ev.owner)?.label || ev.owner;
    return `<div class="cal-due-card" data-due-id="${esc(String(ev.id))}">
      <div class="cal-due-card-head">
        <div>
          <div class="cal-due-card-owner">📅 ${esc(ownerLabel)}</div>
          <div class="cal-due-card-title">${esc(ev.title)}</div>
        </div>
        <button class="cal-due-close" data-due-close="${esc(String(ev.id))}" title="Fechar aviso">✕</button>
      </div>
      ${ev.notes ? `<div class="cal-due-card-notes">${esc(ev.notes)}</div>` : ""}
      <div class="cal-due-card-actions">
        <button class="btn primary cal-due-card-dismiss" data-due-dismiss="${esc(String(ev.id))}">✓ Feito / Próximo</button>
        <button class="btn ghost" data-due-goto="${esc(String(ev.id))}">Ver calendário</button>
      </div>
    </div>`;
  }).join("");

  panel.querySelectorAll("[data-due-close]").forEach(btn => {
    btn.onclick = () => {
      const id = parseInt(btn.getAttribute("data-due-close"));
      _calDuePanelEvents = _calDuePanelEvents.filter(e => e.id !== id);
      _renderCalDuePanel();
    };
  });
  panel.querySelectorAll("[data-due-dismiss]").forEach(btn => {
    btn.onclick = async () => {
      const id = btn.getAttribute("data-due-dismiss");
      await fetch(`/api/calendar/events/${id}/dismiss`, { method: "POST" });
      _calShownNotifIds.delete(parseInt(id));
      _calDuePanelEvents = _calDuePanelEvents.filter(e => e.id !== parseInt(id));
      _renderCalDuePanel();
      await loadCalendarEvents();
    };
  });
  panel.querySelectorAll("[data-due-goto]").forEach(btn => {
    btn.onclick = () => {
      const ev = _calDuePanelEvents.find(e => e.id === parseInt(btn.getAttribute("data-due-goto")));
      if (ev) { _calOwner = ev.owner; _updateCalOwnerTabs(); }
      setActiveView("calendar");
    };
  });
}

// ── Calendar modal ────────────────────────────────────────────────────────────

// ── Calendar event modal (create/edit) ──────────────────────────────────────

/**
 * Opens the calendar event modal — blank for a new event, or pre-filled
 * from `_calAllEvents` when editing an existing one.
 *
 * @param {number|null} editId - Event id to edit, or null/falsy to create a new one.
 * @returns {void}
 */
function openCalEventModal(editId) {
  _calEditId = editId || null;
  const modal  = document.getElementById("modalCalEvent");
  const headEl = document.getElementById("calEventModalTitle");
  const errEl  = document.getElementById("calEventErr");
  if (!modal) return;
  if (headEl) headEl.textContent = editId ? "Editar Evento" : "Novo Evento";
  if (errEl) errEl.style.display = "none";

  const fOwner  = document.getElementById("calOwnerSelect");
  const fTitle  = document.getElementById("calTitleInput");
  const fNotes  = document.getElementById("calNotesInput");
  const fDate   = document.getElementById("calDateInput");
  const fTime   = document.getElementById("calTimeInput");
  const fRepVal = document.getElementById("calRepeatValue");
  const fRepUnit= document.getElementById("calRepeatUnit");
  const fOnce   = document.getElementById("calRecOnce");
  const fRepeat = document.getElementById("calRecRepeat");
  const repFields = document.getElementById("calRepeatFields");

  if (editId) {
    const ev = _calAllEvents.find(x => x.id === editId);
    if (ev) {
      if (fOwner) fOwner.value  = ev.owner;
      if (fTitle) fTitle.value  = ev.title;
      if (fNotes) fNotes.value  = ev.notes || "";
      if (fDate)  fDate.value   = ev.event_date || "";
      if (fTime)  fTime.value   = ev.event_time || "";
      const isRepeat = ev.recurrence === "repeat";
      if (fOnce)  fOnce.checked   = !isRepeat;
      if (fRepeat) fRepeat.checked = isRepeat;
      if (repFields) repFields.style.display = isRepeat ? "flex" : "none";
      if (fRepVal) fRepVal.value = ev.repeat_value || 1;
      if (fRepUnit) fRepUnit.value = ev.repeat_unit || "days";
      _calUpdateRepeatPreview();
    }
  } else {
    if (fOwner) fOwner.value  = _calOwner;
    if (fTitle) fTitle.value  = "";
    if (fNotes) fNotes.value  = "";
    if (fDate)  fDate.value   = new Date().toISOString().slice(0, 10);
    if (fTime)  fTime.value   = "";
    if (fOnce)  fOnce.checked   = true;
    if (fRepeat) fRepeat.checked = false;
    if (repFields) repFields.style.display = "none";
    if (fRepVal)  fRepVal.value  = 1;
    if (fRepUnit) fRepUnit.value = "days";
    _calUpdateRepeatPreview();
  }
  modal.classList.remove("hidden");
  if (fTitle) fTitle.focus();
}

// Keeps the "De X em X <unidade>" preview text in the modal in sync as the repeat inputs change.
function _calUpdateRepeatPreview() {
  const fRepVal  = document.getElementById("calRepeatValue");
  const fRepUnit = document.getElementById("calRepeatUnit");
  const v2 = document.getElementById("calRepeatValue2");
  const u2 = document.getElementById("calRepeatUnit2");
  if (!fRepVal || !fRepUnit) return;
  const val  = parseInt(fRepVal.value) || 1;
  const unit = fRepUnit.value || "days";
  const names = CAL_UNIT_PT[unit] || [unit, unit];
  if (v2) v2.textContent = val;
  if (u2) u2.textContent = val === 1 ? names[0] : names[1];
}

// Closes the calendar event modal.
function closeCalEventModal() {
  const modal = document.getElementById("modalCalEvent");
  if (modal) modal.classList.add("hidden");
}

/**
 * Validates and submits the calendar event form: creates via
 * `POST /api/calendar/events`, or updates via
 * `PUT /api/calendar/events/{_calEditId}` if an event is being edited.
 * On success, closes the modal, switches the owner tab to match the saved
 * event's owner, and reloads the list.
 *
 * @returns {Promise<void>}
 */
async function saveCalendarEvent() {
  const fOwner  = document.getElementById("calOwnerSelect");
  const fTitle  = document.getElementById("calTitleInput");
  const fNotes  = document.getElementById("calNotesInput");
  const fDate   = document.getElementById("calDateInput");
  const fTime   = document.getElementById("calTimeInput");
  const fRepVal = document.getElementById("calRepeatValue");
  const fRepUnit= document.getElementById("calRepeatUnit");
  const fRepeat = document.getElementById("calRecRepeat");
  const errEl   = document.getElementById("calEventErr");

  const isRepeat = fRepeat?.checked;
  const payload = {
    owner:        (fOwner?.value   || "geral"),
    title:        (fTitle?.value   || "").trim(),
    notes:        (fNotes?.value   || "").trim(),
    event_date:   (fDate?.value    || "").trim(),
    event_time:   (fTime?.value    || "").trim(),
    recurrence:   isRepeat ? "repeat" : "once",
    repeat_value: isRepeat ? (parseInt(fRepVal?.value) || 1) : 1,
    repeat_unit:  isRepeat ? (fRepUnit?.value || "days")     : "days",
  };
  if (!payload.title) {
    if (errEl) { errEl.textContent = "O título é obrigatório."; errEl.style.display = ""; }
    return;
  }
  const url    = _calEditId ? `/api/calendar/events/${_calEditId}` : "/api/calendar/events";
  const method = _calEditId ? "PUT" : "POST";
  try {
    const r = await fetch(url, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
    const j = await r.json();
    if (!j.ok) {
      if (errEl) { errEl.textContent = j.error || "Erro ao guardar."; errEl.style.display = ""; }
      return;
    }
    closeCalEventModal();
    await loadCalendarEvents();
    _calOwner = payload.owner;
    _updateCalOwnerTabs();
    renderCalendarEvents();
  } catch(_e) {
    if (errEl) { errEl.textContent = "Erro de rede."; errEl.style.display = ""; }
  }
}

// Highlights the active owner tab (.cal-owner-tab) to match `_calOwner`.
function _updateCalOwnerTabs() {
  document.querySelectorAll(".cal-owner-tab").forEach(tab => {
    tab.classList.toggle("active", tab.getAttribute("data-owner") === _calOwner);
  });
}

// ── Notification check ────────────────────────────────────────────────────────

/**
 * Polls for due calendar events via `GET /api/calendar/due`, refreshes the
 * full event list/badge to stay accurate, and — for any event not already
 * shown this session — adds it to the floating due-panel and fires a
 * browser `Notification` (if permission was granted). Runs every 10s from
 * a `setInterval` further down this file.
 *
 * @returns {Promise<void>}
 */
async function _checkCalendarDue() {
  try {
    const r = await fetch("/api/calendar/due");
    if (!r.ok) return;
    const due = await r.json();

    // Update all events list for badge accuracy
    const allR = await fetch("/api/calendar/events");
    if (allR.ok) _calAllEvents = await allR.json();
    _calUpdateBadge();
    if (calendarView && !calendarView.classList.contains("hidden")) renderCalendarEvents();

    if (!due.length) return;

    // Show new events in the floating panel
    due.forEach(ev => {
      if (_calShownNotifIds.has(ev.id)) return; // already shown this check cycle
      _calShownNotifIds.add(ev.id);

      // Add to panel if not already there
      if (!_calDuePanelEvents.find(e => e.id === ev.id)) {
        _calDuePanelEvents.push(ev);
      }

      // Browser notification
      const ownerLabel = CAL_EMPLOYEES.find(x => x.key === ev.owner)?.label || ev.owner;
      if (_calNotifGranted) {
        try {
          const n = new Notification(`📅 ${ownerLabel}: ${ev.title}`, {
            body: ev.notes || _fmtCalDate(ev.next_due),
            tag: `cal-${ev.id}`,
          });
          n.onclick = () => { window.focus(); _calOwner = ev.owner; _updateCalOwnerTabs(); setActiveView("calendar"); };
        } catch(_e2) {}
      }
    });

    _renderCalDuePanel();

    // Shown IDs get reset after render so the next cycle picks up
    // re-triggered events — for repeat events, next_due will have advanced
    // after dismiss, so the same ID won't show up again until it's due again.
  } catch(_e) {
    // Surfaced from Task 2's hardening pass.
    showToast("Não foi possível verificar os eventos pendentes do calendário.", "error");
  }
}

// ── Modal radio wiring ────────────────────────────────────────────────────────

(function _wireCalModal() {
  const fOnce    = document.getElementById("calRecOnce");
  const fRepeat  = document.getElementById("calRecRepeat");
  const repFields= document.getElementById("calRepeatFields");
  const fRepVal  = document.getElementById("calRepeatValue");
  const fRepUnit = document.getElementById("calRepeatUnit");

  if (fOnce) fOnce.addEventListener("change", () => {
    if (fOnce.checked && repFields) repFields.style.display = "none";
  });
  if (fRepeat) fRepeat.addEventListener("change", () => {
    if (fRepeat.checked && repFields) repFields.style.display = "flex";
    _calUpdateRepeatPreview();
  });
  if (fRepVal)  fRepVal.addEventListener("input",  _calUpdateRepeatPreview);
  if (fRepUnit) fRepUnit.addEventListener("change", _calUpdateRepeatPreview);
})();

// Owner tab switching
document.querySelectorAll(".cal-owner-tab").forEach(tab => {
  tab.addEventListener("click", () => {
    _calOwner = tab.getAttribute("data-owner");
    _updateCalOwnerTabs();
    renderCalendarEvents();
  });
});

// Modal wiring
const _calAddBtn = document.getElementById("calAddBtn");
const _closeCalBtn = document.getElementById("closeCalEventModalBtn");
const _cancelCalBtn = document.getElementById("cancelCalEventBtn");
const _confirmCalBtn = document.getElementById("confirmCalEventBtn");
const _modalCalEvent = document.getElementById("modalCalEvent");

if (_calAddBtn) _calAddBtn.addEventListener("click", () => openCalEventModal(null));
if (_closeCalBtn) _closeCalBtn.addEventListener("click", closeCalEventModal);
if (_cancelCalBtn) _cancelCalBtn.addEventListener("click", closeCalEventModal);
if (_confirmCalBtn) _confirmCalBtn.addEventListener("click", saveCalendarEvent);
if (_modalCalEvent) _modalCalEvent.addEventListener("click", e => { if (e.target === _modalCalEvent) closeCalEventModal(); });

// Check due events every 10 seconds (in-app panel + badge)
setInterval(_checkCalendarDue, 10_000);
// On load: register SW (for push even when tab is closed), then first check
setTimeout(async () => {
  await _requestCalNotifPermission(); // registers SW + push subscription
  await _checkCalendarDue();
}, 3000);

// ══════════════════════════════════════════════════════════════════════════════

// ── Tab buttons & remaining NEF toolbar wiring ──────────────────────────────
if (tabCrmBtn) tabCrmBtn.addEventListener("click", () => setActiveView("crm"));
if (tabAlertsBtn) tabAlertsBtn.addEventListener("click", () => setActiveView("alerts"));
if (tabNefsBtn) tabNefsBtn.addEventListener("click", () => setActiveView("nefs"));
if (tabCalBtn) tabCalBtn.addEventListener("click", () => setActiveView("calendar"));
if (closeNefDetailModal) closeNefDetailModal.addEventListener("click", closeNefModal);
if (nefDetailModal) nefDetailModal.addEventListener("click", (e) => { if (e.target === nefDetailModal) closeNefModal(); });
if (syncNefBtnInline) syncNefBtnInline.addEventListener("click", () => syncNefs());
if (triggerUploadInline) triggerUploadInline.addEventListener("click", () => nefPdfInput && nefPdfInput.click());
if (openQuickNefUpload) openQuickNefUpload.addEventListener("click", () => nefPdfInput && nefPdfInput.click());
if (nefSupplierSearch) nefSupplierSearch.addEventListener("input", () => loadNefSuppliers());
if (nefDocSearch) nefDocSearch.addEventListener("input", () => renderNefDocuments(currentSupplierId));
if (nefEstadoFilter) nefEstadoFilter.addEventListener("change", () => renderNefDocuments(currentSupplierId));

// Background refresh every 30s (list + pending faturas) — we skip it while
// someone's actively typing in a table field with unsaved changes, so a
// refresh never clobbers an edit that's still in progress.
setInterval(async () => {
  if (syncInProgress) return;
  const activeElement = document.activeElement;
  const editingInTable =
    !!activeElement &&
    tbody &&
    tbody.contains(activeElement) &&
    (activeElement.matches("input") || activeElement.matches("select") || activeElement.matches("textarea"));
  if (editingInTable && pendingRows.size > 0) return;
  await load();
  await loadFtPendentes();
}, 30000);

/**
 * Bootstraps the CRM view: loads auto-sync settings, starts the auto-sync
 * scheduler, loads the Orçamentos list + pending faturas, and activates
 * the CRM tab. Gets invoked once, right at the bottom of this section.
 *
 * @returns {Promise<void>}
 */
async function initCrm(){
  await loadAutoSyncSettings();
  startAutoSyncScheduler();
  await load();
  await loadFtPendentes();
  setActiveView("crm");
}

initCrm();

// ── NEF detail modal (clear/open/close + list rendering) ───────────────────

// Resets the NEF detail modal back to its empty placeholder state (no NEF selected).
function clearNefDetail(){
  if (nefDetailTitle) nefDetailTitle.textContent = "Seleciona uma NEF";
  if (nefMeta) nefMeta.innerHTML = '<div class="empty-state">Seleciona uma NEF para ver e editar os dados.</div>';
  if (nefItemsTbody) nefItemsTbody.innerHTML = "";
  if (nefPdfFrame) nefPdfFrame.src = "about:blank";
  if (nefRawText) nefRawText.value = "";
}

// Hides the NEF detail modal.
function closeNefModal(){
  if (nefDetailModal) nefDetailModal.classList.add("hidden");
}

// Shows the NEF detail modal.
function openNefModal(){
  if (nefDetailModal) nefDetailModal.classList.remove("hidden");
}

// Formats a NEF document's date + total into a compact one-line summary.
function renderNefDocMeta(doc){
  const dateLabel = doc.document_date || 'Sem data';
  const amountLabel = formatMoney(doc.total_amount || '');
  return `${esc(dateLabel)} · ${esc(amountLabel)}`;
}

/**
 * Fetches all NEF documents via `GET /api/nefs/documents` — always the full
 * set, so text search can match across suppliers — and renders the filtered
 * list for `supplierId`.
 *
 * @param {number|null} supplierId - Supplier to pre-filter by, or null for "all".
 * @returns {Promise<void>}
 */
async function loadNefDocuments(supplierId){
  // Always fetch all docs so search works globally across suppliers
  const res = await fetch('/api/nefs/documents');
  const rows = await res.json();
  allNefDocuments = rows || [];
  renderNefDocuments(supplierId);
}

/**
 * Renders the NEF documents table from `allNefDocuments`, applying the
 * search box, the estado filter, and — when there's no search text — the
 * supplier filter too. Wires each row's open action to `loadNefDetail(id)`.
 *
 * @param {number|null} supplierId - Supplier id to filter by (ignored while searching).
 * @returns {void}
 */
function renderNefDocuments(supplierId){
  if (!nefDocsList) return;
  nefDocsList.innerHTML = "";

  const q = ((nefDocSearch && nefDocSearch.value) || '').trim().toLowerCase();
  const estadoQ = (nefEstadoFilter && nefEstadoFilter.value) || '';

  const filtered = allNefDocuments.filter(r => {
    // When search text is present, search globally (ignore supplier filter)
    const matchSupplier = q ? true : (supplierId == null || r.supplier_id === supplierId);
    const matchQ = !q || [r.our_nef_ref, r.document_number, r.original_filename, r.supplier_name, r.document_date, r.estado, r.total_amount, r.customer_order_ref].some(v => String(v || '').toLowerCase().includes(q));
    const matchEstado = !estadoQ || (r.estado || 'Pendente') === estadoQ;
    return matchSupplier && matchQ && matchEstado;
  });

  if (!filtered.length) {
    nefDocsList.innerHTML = '<tr><td colspan="7" class="nef2-empty">Sem NEFs para este filtro.</td></tr>';
    return;
  }

  filtered.forEach(r => {
    const tr = document.createElement("tr");
    tr.className = `nef2-row${currentDocumentId === r.id ? " nef2-row-active" : ""}`;
    const invBadge = r.invoice_count
      ? `<span class="list-badge">${r.invoice_count}</span>`
      : `<span class="list-badge nef2-badge-empty">—</span>`;
    tr.innerHTML = `
      <td><strong>${esc(r.our_nef_ref || r.document_number || "—")}</strong><br><small class="list-meta">${esc(r.original_filename || "")}</small></td>
      <td>${esc(r.supplier_name || "Não identificado")}</td>
      <td>${esc(r.document_date || "—")}</td>
      <td class="nef2-amount"><strong>${esc(formatMoney(r.total_amount || ""))}</strong></td>
      <td><span class="badge ${badgeClass(r.estado || "Pendente")}">${esc(r.estado || "Pendente")}</span></td>
      <td>${invBadge}</td>
      <td><button class="btn ghost nef2-open-btn">Abrir</button></td>
    `;
    tr.querySelector(".nef2-open-btn").addEventListener("click", async (e) => {
      e.stopPropagation();
      currentDocumentId = r.id;
      renderNefDocuments(supplierId);
      await loadNefDetail(r.id);
    });
    tr.addEventListener("click", async () => {
      currentDocumentId = r.id;
      renderNefDocuments(supplierId);
      await loadNefDetail(r.id);
    });
    nefDocsList.appendChild(tr);
  });
}

/**
 * Fetches one supplier's details via `GET /api/nefs/suppliers/{id}` and, if
 * there's no NEF document currently open, renders a read-only supplier
 * summary card in the NEF detail modal — used when browsing by supplier
 * rather than by document.
 *
 * @param {number} supplierId - Supplier id to load.
 * @returns {Promise<void>}
 */
async function loadNefSupplierCard(supplierId){
  const res = await fetch(`/api/nefs/suppliers/${supplierId}`);
  const s = await res.json();
  if (s.ok === false) return;
  if (nefSelectionTitle) nefSelectionTitle.textContent = s.name || "Fornecedor";
  if (nefSelectionText) nefSelectionText.textContent = `${s.document_count || 0} NEF(s) registada(s). Usa o feed central para abrir o detalhe completo em popup.`;
  if (!currentDocumentId) {
    nefDetailTitle.textContent = s.name || "Fornecedor";
    nefMeta.innerHTML = `
      <div class="nef-meta-box">
        <div class="detail-hero compact">
          <div>
            <div class="detail-eyebrow">Fornecedor</div>
            <h3>${esc(s.name || 'Fornecedor')}</h3>
            <p>${esc((s.document_count || 0) + ' NEF(s) registadas')}</p>
          </div>
        </div>
        <div class="nef-edit-grid detail-form-grid">
          <div class="field-group"><label class="field-label">Fornecedor</label><input class="input" value="${esc(s.name || "")}" readonly></div>
          <div class="field-group"><label class="field-label">NIF</label><input class="input" value="${esc(s.nif || "")}" readonly></div>
          <div class="field-group"><label class="field-label">Contacto</label><input class="input" value="${esc(s.contacto || "")}" readonly></div>
          <div class="field-group"><label class="field-label">Telefone</label><input class="input" value="${esc(s.telefone || "")}" readonly></div>
          <div class="field-group"><label class="field-label">Email</label><input class="input" value="${esc(s.email || "")}" readonly></div>
          <div class="field-group full"><label class="field-label">Morada</label><textarea class="textarea" readonly>${esc(s.morada || "")}</textarea></div>
        </div>
      </div>`;
  }
}

/**
 * Renders the delivery-address ("morada de entrega") cards for whichever
 * NEF is currently open, from the in-memory `_currentMoradasEntrega` array
 * — edits here stay local until the "Guardar" button persists them via
 * `loadNefDetail`'s save handler. Wires up per-card remove and live field edits.
 *
 * @returns {void}
 */
function _renderMoradasEntrega() {
  const box = document.getElementById("nefMoradasBox");
  if (!box) return;
  if (!_currentMoradasEntrega.length) {
    box.innerHTML = '<div class="small" style="color:var(--text-muted)">Sem destinatários.</div>';
    return;
  }
  const _cardColors = [
    "#fff8e1","#e8f5e9","#e3f2fd","#fce4ec","#f3e5f5","#e0f7fa","#fff3e0","#e8eaf6"
  ];
  box.innerHTML = _currentMoradasEntrega.map((m, i) => `
    <div class="nef-morada-card" data-idx="${i}" style="background:${_cardColors[i % _cardColors.length]};border-color:${_cardColors[i % _cardColors.length]}">
      <div class="nef-morada-card-head">
        <span class="nef-morada-num">#${i + 1}</span>
        <button class="btn danger btn-xs" data-rm-morada="${i}">Remover</button>
      </div>
      <div class="nef-morada-fields">
        <label class="field-label">Nome / Destino</label>
        <input class="input" data-morada-field="nome" data-idx="${i}" value="${esc(m.nome || "")}" placeholder="Ex: João Silva" />
        <label class="field-label">Morada</label>
        <textarea class="textarea" data-morada-field="morada" data-idx="${i}" rows="2" placeholder="Morada completa">${esc(m.morada || "")}</textarea>
        <label class="field-label">Notas (este cliente)</label>
        <textarea class="textarea" data-morada-field="notas" data-idx="${i}" rows="2" placeholder="Ex: Entregar em mão, pedir pelo Dr. Silva…">${esc(m.notas || "")}</textarea>
      </div>
    </div>`).join('');

  // Remove buttons
  box.querySelectorAll("[data-rm-morada]").forEach(btn => {
    btn.onclick = () => {
      _currentMoradasEntrega.splice(parseInt(btn.dataset.rmMorada, 10), 1);
      _renderMoradasEntrega();
    };
  });

  // Live-edit: any field change updates _currentMoradasEntrega immediately
  box.querySelectorAll("[data-morada-field]").forEach(el => {
    el.addEventListener("input", () => {
      const idx = parseInt(el.dataset.idx, 10);
      const field = el.dataset.moradaField;
      if (_currentMoradasEntrega[idx]) {
        _currentMoradasEntrega[idx][field] = el.value;
      }
    });
  });
}

/**
 * Loads and renders the full NEF detail modal for one document: fetches
 * `GET /api/nefs/documents/{id}` and builds the editable form (supplier
 * fields, items table, delivery addresses, invoices, customer notes), then
 * wires up every action button in the modal — save, delete, change estado,
 * add/remove invoice, upload/remove customer notes, delivery-address
 * autocomplete. Each inner action re-fetches this same detail view (or the
 * relevant sub-list) after a successful mutation, to stay in sync with the
 * server — check the endpoint noted above each inline handler below.
 *
 * @param {number} documentId - NEF document id to load.
 * @returns {Promise<void>}
 */
async function loadNefDetail(documentId){
  const res = await fetch(`/api/nefs/documents/${documentId}`);
  const d = await res.json();
  if (d.ok === false) { clearNefDetail(); return; }
  currentDocumentId = d.id;
  currentSupplierId = d.supplier_id;
  openNefModal();
  const totalPretty = formatMoney(d.total_amount || '');
  const invoiceCount = (d.invoices || []).length;
  nefDetailTitle.textContent = d.our_nef_ref || d.document_number || d.original_filename || "Detalhe da NEF";
  nefMeta.innerHTML = `
    <div class="ndm-box">

      <div class="ndm-info-bar">
        <div class="ndm-info-left">
          <span class="ndm-supplier">${esc(d.supplier_name || 'Fornecedor não identificado')}</span>
          <strong class="ndm-ref">${esc(d.our_nef_ref || d.document_number || d.original_filename || '—')}</strong>
          <div class="ndm-meta-row">
            <span class="badge ${badgeClass(d.estado || 'Pendente')}">${esc(d.estado || 'Pendente')}</span>
            ${d.document_date ? `<span class="ndm-date">${esc(d.document_date)}</span>` : ''}
            ${d.para_clientes ? `<span class="ndm-para">Para: ${esc(d.para_clientes)}</span>` : ''}
          </div>
        </div>
        <div class="ndm-info-stats">
          <div class="ndm-stat">
            <span class="ndm-stat-label">Valor</span>
            <strong class="ndm-stat-val ${totalPretty === '—' ? 'ndm-stat-empty' : ''}">${esc(totalPretty)}</strong>
          </div>
          <div class="ndm-stat">
            <span class="ndm-stat-label">Faturas</span>
            <strong class="ndm-stat-val">${invoiceCount}</strong>
          </div>
        </div>
      </div>

      <div class="ndm-action-bar">
        <button class="btn primary ndm-btn-save" id="nefSaveBtn">Guardar</button>
        <button class="btn ndm-btn-dl" id="nefDownloadBtn">Ver PDF</button>
        <a class="btn ghost ndm-btn-dl" href="${esc(d.download_url || d.pdf_url || '#')}" download id="nefRealDownloadBtn">Download</a>
        <div class="ndm-estado-btns">
          <button class="btn ndm-state-btn" id="nefPendenteBtn">Chegou</button>
          <button class="btn ndm-state-btn" id="nefIncompletaBtn">Incompleta</button>
          <button class="btn ndm-state-btn" id="nefConcluirBtn">Concluída</button>
        </div>
        <button class="btn danger ndm-btn-del" id="nefDeleteBtn">Eliminar</button>
      </div>

      <div class="ndm-form-grid">
        <div class="ndm-fg"><label class="field-label">Nossa NEF</label><input class="input" id="nefOurRefInput" type="text" value="${esc(d.our_nef_ref || "")}" /></div>
        <div class="ndm-fg"><label class="field-label">Documento fornecedor</label><input class="input" id="nefDocNumberInput" type="text" value="${esc(d.document_number || "")}" /></div>
        <div class="ndm-fg"><label class="field-label">Fornecedor</label><input class="input" id="nefSupplierNameInput" type="text" value="${esc(d.supplier_name || "")}" /></div>
        <div class="ndm-fg ndm-valor"><label class="field-label">Valor da NEF</label><input class="input" id="nefTotalInput" type="text" value="${esc(moneyInputValue(d.total_amount || ""))}" /></div>
        <div class="ndm-fg"><label class="field-label">Data</label><input class="input" id="nefDocDateInput" type="text" value="${esc(d.document_date || "")}" /></div>
        <div class="ndm-fg"><label class="field-label">Ref. cliente</label><input class="input" id="nefCustomerRefInput" type="text" value="${esc(d.customer_order_ref || "")}" /></div>
        <div class="ndm-fg ndm-full">
          <div class="nef-destinatarios-panel">
            <div class="nef-destinatarios-header">
              <span class="nef-destinatarios-title">Destinatários e moradas de entrega</span>
              <span class="nef-destinatarios-hint">Preenche um cartão por cada pessoa/laboratório que vai receber.</span>
            </div>
            <div id="nefMoradasBox" class="nef-moradas-list"></div>
            <div class="nef-morada-add">
              <p class="nef-add-label">+ Novo destinatário</p>
              <div class="nef-nome-autocomplete-wrap" style="position:relative">
                <input type="text" class="input" id="nefMoradaNome" placeholder="Nome / Destino (ex: João Silva)" autocomplete="off" />
                <div id="nefNomeSuggestions" class="nef-autocomplete-dropdown" style="display:none"></div>
              </div>
              <textarea class="textarea" id="nefMoradaTexto" rows="2" placeholder="Morada completa"></textarea>
              <textarea class="textarea" id="nefMoradaNotas" rows="2" placeholder="Notas para este destinatário (opcional)"></textarea>
              <button class="btn primary" id="nefMoradaAddBtn">+ Adicionar destinatário</button>
            </div>
          </div>
        </div>

        <div class="ndm-divider ndm-full"><span>Fornecedor</span></div>
        <div class="ndm-fg"><label class="field-label">NIF</label><input class="input" id="nefNifInput" type="text" value="${esc((d.supplier && d.supplier.nif) || "")}" /></div>
        <div class="ndm-fg"><label class="field-label">Contacto</label><input class="input" id="nefContactInput" type="text" value="${esc((d.supplier && d.supplier.contacto) || "")}" /></div>
        <div class="ndm-fg"><label class="field-label">Telefone</label><input class="input" id="nefPhoneInput" type="text" value="${esc((d.supplier && d.supplier.telefone) || "")}" /></div>
        <div class="ndm-fg"><label class="field-label">Email</label><input class="input" id="nefEmailInput" type="text" value="${esc((d.supplier && d.supplier.email) || "")}" /></div>
        <div class="ndm-fg ndm-full"><label class="field-label">Morada</label><textarea class="textarea" id="nefAddressInput" readonly style="background:var(--bg-muted,#f5f5f5);cursor:default">${esc((d.supplier && d.supplier.morada) || "")}</textarea></div>
        <div class="ndm-divider ndm-full"><span>Faturas associadas</span></div>
        <div class="ndm-fg ndm-full ndm-invoice-panel">
          <div id="nefInvoicesBox" class="nef-invoice-list">${invoiceCount ? (d.invoices || []).map(inv => `<div class="nef-invoice-row"><span><strong>${esc(inv.invoice_ref)}</strong>${inv.invoice_note ? `<small> ${esc(inv.invoice_note)}</small>` : ''}</span><button class="btn danger" data-del-invoice="${esc(String(inv.id))}">Remover</button></div>`).join('') : `<div class="small">Sem faturas associadas</div>`}</div>
          <div class="nef-invoice-add" style="margin-top:10px">
            <input type="text" class="input" id="nefInvoiceRefInput" placeholder="Ex: FT2026/001" />
            <input type="text" class="input" id="nefInvoiceNoteInput" placeholder="Observação opcional" />
            <button class="btn primary" id="nefAddInvoiceBtn">Adicionar</button>
          </div>
        </div>

        <div class="ndm-divider ndm-full"><span>Nota(s) do cliente</span></div>
        <div class="ndm-fg ndm-full ndm-notes-panel">
          <div id="nefCustomerNotesList" class="nef-customer-notes-list"><div class="small">A carregar...</div></div>
          <div class="nef-customer-notes-upload">
            <label class="btn" for="nefCustomerNoteInput" style="cursor:pointer;display:inline-flex;align-items:center;gap:6px">
              Anexar nota (PDF/PNG/JPG)
            </label>
            <input type="file" id="nefCustomerNoteInput" accept=".pdf,.png,.jpg,.jpeg" style="display:none" />
          </div>
          <div class="small">Podes anexar a nota de encomenda que o cliente te enviou. Fica associada a esta NEF.</div>
        </div>
      </div>
    </div>`;

  nefItemsTbody.innerHTML = "";
  (d.items || []).forEach(item => {
    const tr = document.createElement("tr");
    tr.innerHTML = `<td><strong>${esc(item.ref)}</strong></td><td>${esc(item.descricao)}</td><td>${esc(item.quantidade)}</td><td>${esc(formatMoney(item.preco))}</td><td><strong>${esc(formatMoney(item.valor))}</strong></td><td>${esc(item.localizacao)}</td>`;
    nefItemsTbody.appendChild(tr);
  });

  if (nefRawText) nefRawText.value = d.raw_text || "";
  if (nefPdfFrame) nefPdfFrame.src = "about:blank";

  // ── Delivery addresses ─────────────────────────────────────────────────
  _currentMoradasEntrega = Array.isArray(d.moradas_entrega) ? JSON.parse(JSON.stringify(d.moradas_entrega)) : [];
  _renderMoradasEntrega();

  const nefMoradaAddBtn = document.getElementById("nefMoradaAddBtn");
  if (nefMoradaAddBtn) {
    nefMoradaAddBtn.onclick = () => {
      const nome  = (document.getElementById("nefMoradaNome")  || {}).value?.trim() || "";
      const morada = (document.getElementById("nefMoradaTexto") || {}).value?.trim() || "";
      const notas  = (document.getElementById("nefMoradaNotas") || {}).value?.trim() || "";
      if (!nome && !morada) return;
      _currentMoradasEntrega.push({ nome, morada, notas });
      _renderMoradasEntrega();
      ["nefMoradaNome","nefMoradaTexto","nefMoradaNotas"].forEach(id => {
        const el = document.getElementById(id);
        if (el) el.value = "";
      });
    };
  }

  // ── Autocomplete for nome field ───────────────────────────────────────────
  (function _wireAutocomplete() {
    const nomeInput  = document.getElementById("nefMoradaNome");
    const dropdown   = document.getElementById("nefNomeSuggestions");
    const moradaInput = document.getElementById("nefMoradaTexto");
    const notasInput  = document.getElementById("nefMoradaNotas");
    if (!nomeInput || !dropdown) return;

    let _acTimer = null;

    // Hides and clears the destinatário name-autocomplete dropdown.
    function _hideDropdown() {
      dropdown.style.display = "none";
      dropdown.innerHTML = "";
    }

    /**
     * Renders the autocomplete dropdown for the destinatário "nome" field:
     * groups matches by normalized name (case-insensitive), dedupes repeated
     * moradas within each group, and wires each suggestion so it fills the
     * nome/morada inputs when picked (on mousedown).
     *
     * @param {Array<object>} results - Matches from GET /api/nefs/destinatarios?q=...
     * @returns {void}
     */
    function _renderDropdown(results) {
      if (!results.length) { _hideDropdown(); return; }

      // group by normalised name (case-insensitive), dedup moradas within each group
      const groups = {}; // key = nome.trim().toUpperCase()
      const groupLabel = {}; // key → display nome (first seen)
      results.forEach(r => {
        const key = (r.nome || "").trim().toUpperCase();
        if (!groupLabel[key]) groupLabel[key] = (r.nome || "").trim();
        if (!groups[key]) groups[key] = [];
        const normMorada = (r.morada || "").trim();
        if (!groups[key].some(x => (x.morada || "").trim() === normMorada)) {
          groups[key].push(r);
        }
      });

      let html = "";
      Object.entries(groups).forEach(([key, items]) => {
        const displayNome = groupLabel[key];
        html += `<div class="nef-autocomplete-group-label">${esc(displayNome)}</div>`;
        items.forEach(item => {
          const lines = (item.morada || "").split("\n").map(l => l.trim()).filter(Boolean);
          const preview = lines.slice(0, 3).join(" · ");
          html += `<div class="nef-autocomplete-item" data-morada="${esc(item.morada || "")}" data-nome="${esc(displayNome)}">
            ${preview
              ? `<div class="nef-autocomplete-morada">${esc(preview)}</div>`
              : `<em class="nef-ac-sem-morada">sem morada guardada</em>`}
          </div>`;
        });
      });

      dropdown.innerHTML = html;
      dropdown.style.display = "block";

      dropdown.querySelectorAll(".nef-autocomplete-item").forEach(el => {
        el.addEventListener("mousedown", e => {
          e.preventDefault();
          nomeInput.value = el.getAttribute("data-nome");
          if (moradaInput) moradaInput.value = el.getAttribute("data-morada");
          // notas are always per-delivery — never pre-fill them
          _hideDropdown();
        });
      });
    }

    // Debounced (200ms) destinatário-name search-as-you-type: queries
    // GET /api/nefs/destinatarios?q=... once 2+ chars are typed. We left
    // this as a genuinely low-stakes silent failure (out of Task 2's scope)
    // — an autocomplete list failing to populate isn't worth a toast on
    // every keystroke, and the field is still fully usable without it.
    nomeInput.addEventListener("input", () => {
      clearTimeout(_acTimer);
      const q = nomeInput.value.trim();
      if (q.length < 2) { _hideDropdown(); return; }
      _acTimer = setTimeout(async () => {
        try {
          const r = await fetch(`/api/nefs/destinatarios?q=${encodeURIComponent(q)}`);
          if (!r.ok) return;
          const data = await r.json();
          _renderDropdown(data);
        } catch(_e) { /* silently ignore */ }
      }, 200);
    });

    // Escape key closes the suggestions dropdown.
    nomeInput.addEventListener("keydown", e => {
      if (e.key === "Escape") _hideDropdown();
    });

    document.addEventListener("click", e => {
      if (!dropdown.contains(e.target) && e.target !== nomeInput) _hideDropdown();
    }, { capture: true });
  })();

  /**
   * Fetches and renders the customer-attached notes/files for this NEF
   * document via `GET /api/nefs/documents/{id}/customer-notes` — shows an
   * image thumbnail for PNG/JPG attachments, or a plain "Abrir PDF" link
   * for everything else. Wires each note's delete button to
   * `DELETE /api/nefs/customer-notes/{id}`.
   *
   * @returns {Promise<void>}
   */
  async function loadCustomerNotes(){
    const notesBox = document.getElementById("nefCustomerNotesList");
    if (!notesBox) return;
    try {
      const nr = await fetch(`/api/nefs/documents/${d.id}/customer-notes`);
      const notes = await nr.json();
      if (!notes.length) {
        notesBox.innerHTML = '<div class="small">Sem notas de cliente anexadas.</div>';
      } else {
        notesBox.innerHTML = notes.map(n => {
          const isImg = /\.(png|jpe?g)$/i.test(n.original_filename);
          const preview = isImg
            ? `<a href="${esc(n.url)}" target="_blank"><img src="${esc(n.url)}" class="nef-note-thumb" alt="${esc(n.original_filename)}" /></a>`
            : `<a href="${esc(n.url)}" target="_blank" class="btn ghost">Abrir PDF</a>`;
          return `<div class="nef-customer-note-row">
            <div class="nef-note-info">
              <span>${esc(n.original_filename)}</span>
              ${preview}
            </div>
            <button class="btn danger" data-del-customer-note="${esc(String(n.id))}">Remover</button>
          </div>`;
        }).join('');
        notesBox.querySelectorAll("[data-del-customer-note]").forEach(btn => {
          btn.onclick = async () => {
            const r2 = await fetch(`/api/nefs/customer-notes/${btn.getAttribute("data-del-customer-note")}`, {method:"DELETE"});
            const j2 = await r2.json();
            if (!r2.ok || j2.ok === false) { showToast(j2.error || "Erro ao remover.", "error"); return; }
            await loadCustomerNotes();
          };
        });
      }
    } catch(_e) {
      notesBox.innerHTML = '<div class="small">Erro ao carregar notas.</div>';
    }
  }
  loadCustomerNotes();

  // ── NEF detail modal: action buttons (upload note, download, delete, save, estado, invoices) ──
  // Uploads a customer note/file attachment via
  // POST /api/nefs/documents/{id}/customer-notes (multipart form, field "file").
  const noteInput = document.getElementById("nefCustomerNoteInput");
  if (noteInput) {
    noteInput.value = "";
    noteInput.onchange = async () => {
      const file = noteInput.files && noteInput.files[0];
      if (!file) return;
      const form = new FormData();
      form.append("file", file);
      const r = await fetch(`/api/nefs/documents/${d.id}/customer-notes`, {method:"POST", body:form});
      const j = await r.json();
      if (!r.ok || j.ok === false) { showToast(j.error || "Erro ao enviar ficheiro.", "error"); return; }
      showToast("Nota anexada com sucesso.", "success");
      noteInput.value = "";
      await loadCustomerNotes();
    };
  }

  // "Ver PDF": loads the NEF's PDF into the inline preview iframe — no fetch, just sets `src`.
  document.getElementById("nefDownloadBtn").onclick = () => {
    const pdfUrl = d.download_url || d.pdf_url || "";
    if (nefPdfFrame && pdfUrl) nefPdfFrame.src = pdfUrl;
  };
  // Deletes this NEF document via DELETE /api/nefs/documents/{id}, once confirmed.
  document.getElementById("nefDeleteBtn").onclick = async () => {
    if (!confirm("Eliminar esta NEF?")) return;
    const r = await fetch(`/api/nefs/documents/${d.id}`, {method:"DELETE"});
    const j = await r.json();
    if (!r.ok || j.ok === false) { showToast(j.error || "Erro ao eliminar.", "error"); return; }
    showToast("NEF eliminada.", "success");
    currentDocumentId = null;
    closeNefModal();
    await loadNefSuppliers();
    await loadNefKpis();
  };
  // Saves all editable NEF fields (supplier info, moradas de entrega, etc.)
  // via POST /api/nefs/documents/{id}/update, then reloads this detail view.
  document.getElementById("nefSaveBtn").onclick = async () => {
    const payload = {
      supplier_name: document.getElementById("nefSupplierNameInput").value,
      our_nef_ref: document.getElementById("nefOurRefInput").value,
      document_number: document.getElementById("nefDocNumberInput").value,
      document_date: document.getElementById("nefDocDateInput").value,
      total_amount: document.getElementById("nefTotalInput").value,
      customer_order_ref: document.getElementById("nefCustomerRefInput").value,
      moradas_entrega: _currentMoradasEntrega,
      nif: document.getElementById("nefNifInput").value,
      contacto: document.getElementById("nefContactInput").value,
      telefone: document.getElementById("nefPhoneInput").value,
      email: document.getElementById("nefEmailInput").value,
      morada: document.getElementById("nefAddressInput").value,
    };
    const r = await fetch(`/api/nefs/documents/${d.id}/update`, {method:"POST", headers:{"Content-Type":"application/json"}, body: JSON.stringify(payload)});
    const j = await r.json();
    if (!r.ok || j.ok === false) { showToast(j.error || "Erro ao guardar.", "error"); return; }
    showToast("NEF guardada com sucesso.", "success");
    await loadNefSuppliers();
    await loadNefKpis();
    currentDocumentId = d.id;
    await loadNefDetail(d.id);
  };
  /**
   * Changes this NEF document's estado via
   * `POST /api/nefs/documents/{id}/estado?estado=...`, then refreshes
   * suppliers/KPIs and reloads this detail view. Bound to the three estado
   * shortcut buttons below (Chegou/Incompleta/Concluída).
   *
   * @param {string} value - New estado value (e.g. "Chegou", "Incompleta", "Concluída").
   * @returns {Promise<void>}
   */
  async function setNefState(value){
    const r = await fetch(`/api/nefs/documents/${d.id}/estado?${new URLSearchParams({estado:value}).toString()}`, {method:"POST"});
    const j = await r.json();
    if (!r.ok || j.ok === false) { showToast(j.error || "Erro ao alterar estado.", "error"); return; }
    showToast(`Estado alterado para ${value}.`, "success");
    await loadNefSuppliers();
    await loadNefKpis();
    currentDocumentId = d.id;
    await loadNefDetail(d.id);
  }
  document.getElementById("nefPendenteBtn").onclick = () => setNefState("Chegou");
  document.getElementById("nefIncompletaBtn").onclick = () => setNefState("Incompleta");
  document.getElementById("nefConcluirBtn").onclick = () => setNefState("Concluída");
  // Adds an associated fatura reference via
  // POST /api/nefs/documents/{id}/invoices?invoice_ref=...&invoice_note=...
  document.getElementById("nefAddInvoiceBtn").onclick = async () => {
    const invoice_ref = (document.getElementById("nefInvoiceRefInput").value || "").trim();
    const invoice_note = (document.getElementById("nefInvoiceNoteInput").value || "").trim();
    if (!invoice_ref) { showToast("Indica a referência da fatura.", "warning"); return; }
    const r = await fetch(`/api/nefs/documents/${d.id}/invoices?${new URLSearchParams({invoice_ref, invoice_note}).toString()}`, {method:"POST"});
    const j = await r.json();
    if (!r.ok || j.ok === false) { showToast(j.error || "Erro ao adicionar fatura.", "error"); return; }
    showToast("Fatura adicionada.", "success");
    await loadNefDetail(d.id);
  };
  // Removes an associated fatura via DELETE /api/nefs/invoices/{id}.
  document.querySelectorAll("[data-del-invoice]").forEach(btn => btn.onclick = async () => {
    const r = await fetch(`/api/nefs/invoices/${btn.getAttribute("data-del-invoice")}`, {method:"DELETE"});
    const j = await r.json();
    if (!r.ok || j.ok === false) { showToast(j.error || "Erro ao remover fatura.", "error"); return; }
    showToast("Fatura removida.", "success");
    await loadNefDetail(d.id);
  });
}

/**
 * Kicks off an async NEF sync via `POST /api/nefs/sync` (the backend runs
 * it in the background), then polls `GET /api/nefs/sync/status` every 2s —
 * up to 120 attempts / 4 minutes — until it reports not-running. Updates
 * `nefStatus` with progress/result along the way and refreshes suppliers +
 * KPIs once it's done.
 *
 * @returns {Promise<void>}
 */
async function syncNefs(){
  if (nefStatus) nefStatus.textContent = "A iniciar sync de NEFs...";
  const res = await fetch('/api/nefs/sync', {method:'POST'});
  const j = await res.json();
  if (!res.ok || j.ok === false) {
    if (nefStatus) nefStatus.textContent = j.error || 'Erro na sync de NEFs';
    showToast(j.error || "Erro na sync de NEFs.", "error");
    return;
  }
  if (nefStatus) nefStatus.textContent = "Sync em curso (pode demorar 30-60s)...";
  // Poll until sync finishes
  let attempts = 0;
  const poll = setInterval(async () => {
    attempts++;
    try {
      const sr = await fetch('/api/nefs/sync/status');
      const sj = await sr.json();
      if (!sj.running) {
        clearInterval(poll);
        const last = sj.last || {};
        if (last.ok === false) {
          if (nefStatus) nefStatus.textContent = `Erro: ${last.error || 'desconhecido'}`;
        } else {
          if (nefStatus) nefStatus.textContent = `NEFs novas: ${last.created || 0} · ignoradas: ${last.skipped || 0}`;
        }
        await loadNefSuppliers();
        await loadNefKpis();
      } else if (attempts > 120) {
        clearInterval(poll);
        if (nefStatus) nefStatus.textContent = "Sync demorou demasiado — verifica o servidor";
      }
    } catch(_e) { clearInterval(poll); }
  }, 2000);
}

// ── Novo OR (manual creation) ──────────────────────────────────────────────
const novoOrBtn       = document.getElementById("novoOrBtn");
const modalNovoOr     = document.getElementById("modalNovoOr");
const closeModalNovoOr  = document.getElementById("closeModalNovoOr");
const cancelNovoOrBtn   = document.getElementById("cancelNovoOrBtn");
const confirmNovoOrBtn  = document.getElementById("confirmNovoOrBtn");
const novoOrRef       = document.getElementById("novoOrRef");
const novoOrCliente   = document.getElementById("novoOrCliente");
const novoOrEmail     = document.getElementById("novoOrEmail");
const novoOrData      = document.getElementById("novoOrData");
const novoOrValor     = document.getElementById("novoOrValor");
const novoOrEstado    = document.getElementById("novoOrEstado");
const novoOrNotas     = document.getElementById("novoOrNotas");
const novoOrErr       = document.getElementById("novoOrErr");

/**
 * Opens the manual "Novo Orçamento" creation modal, resetting its fields
 * and auto-suggesting the next sequential OR reference number (based on
 * the highest `OR_2026/N` suffix currently sitting in `currentOrRows`).
 *
 * @returns {void}
 */
function openNovoOrModal() {
  if (!modalNovoOr) return;
  // Auto-suggest next OR number
  const nums = currentOrRows.map(r => {
    const m = (r.referencia || "").match(/OR_\d+\/(\d+)/);
    return m ? parseInt(m[1]) : 0;
  });
  const next = nums.length ? Math.max(...nums) + 1 : 1;
  if (novoOrRef) novoOrRef.value = `OR_2026/${next}`;
  if (novoOrCliente) novoOrCliente.value = "";
  if (novoOrEmail) novoOrEmail.value = "";
  if (novoOrData) novoOrData.value = new Date().toISOString().slice(0, 10);
  if (novoOrValor) novoOrValor.value = "";
  if (novoOrEstado) novoOrEstado.value = "Ativo";
  if (novoOrNotas) novoOrNotas.value = "";
  if (novoOrErr) { novoOrErr.style.display = "none"; novoOrErr.textContent = ""; }
  modalNovoOr.classList.remove("hidden");
}

// Closes the "Novo Orçamento" modal.
function closeNovoOrModal() {
  if (modalNovoOr) modalNovoOr.classList.add("hidden");
}

if (novoOrBtn) novoOrBtn.addEventListener("click", openNovoOrModal);
if (closeModalNovoOr) closeModalNovoOr.addEventListener("click", closeNovoOrModal);
if (cancelNovoOrBtn) cancelNovoOrBtn.addEventListener("click", closeNovoOrModal);
if (modalNovoOr) modalNovoOr.addEventListener("click", e => { if (e.target === modalNovoOr) closeNovoOrModal(); });

// Submits the "Novo Orçamento" form: checks the referência is filled in,
// then creates the record via `POST /api/orcamentos` (body: referencia,
// cliente, email, data_envio, valor, estado, notas) and refreshes the list.
if (confirmNovoOrBtn) {
  confirmNovoOrBtn.addEventListener("click", async () => {
    const ref = (novoOrRef ? novoOrRef.value : "").trim();
    if (!ref) {
      if (novoOrErr) { novoOrErr.textContent = "A referência é obrigatória."; novoOrErr.style.display = ""; }
      return;
    }
    confirmNovoOrBtn.disabled = true;
    confirmNovoOrBtn.textContent = "A criar...";
    try {
      const payload = {
        referencia: ref,
        cliente: novoOrCliente ? novoOrCliente.value.trim() : "",
        email: novoOrEmail ? novoOrEmail.value.trim() : "",
        data_envio: novoOrData ? novoOrData.value : "",
        valor: novoOrValor && novoOrValor.value ? parseFloat(novoOrValor.value) : null,
        estado: novoOrEstado ? novoOrEstado.value : "Ativo",
        notas: novoOrNotas ? novoOrNotas.value.trim() : "",
      };
      const res = await fetch("/api/orcamentos", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const j = await res.json();
      if (!j.ok) {
        if (novoOrErr) { novoOrErr.textContent = j.error || "Erro ao criar."; novoOrErr.style.display = ""; }
        return;
      }
      closeNovoOrModal();
      showToast(`${ref} criado com sucesso.`, "success");
      await loadOrcamentos();
    } catch (err) {
      if (novoOrErr) { novoOrErr.textContent = "Erro de rede."; novoOrErr.style.display = ""; }
    } finally {
      confirmNovoOrBtn.disabled = false;
      confirmNovoOrBtn.textContent = "Criar Orçamento";
    }
  });
}
