/* PortWatcher – Cockpit-UI (ohne Build-Schritt). Daten kommen von /api/*.
   Texte stehen in i18n.js (Deutsch/Englisch); die API antwortet in der Sprache aus dem X-Lang-Header. */
"use strict";
(() => {
  const LC = window.LightweightCharts;
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const TICKER_RE = /^[A-Z0-9][A-Z0-9.\-=^]{0,19}$/;

  // ------------------------------------------------------------------ Speicher (nur Komfort, darf fehlen)
  const keep = {
    get(k, d) { try { const v = localStorage.getItem(k); return v === null ? d : JSON.parse(v); } catch { return d; } },
    set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* egal */ } },
  };

  // ------------------------------------------------------------------ Sprache
  const DICT = window.PW_I18N;
  const LANGS = ["de", "en"];
  const LOCALE = { de: "de-DE", en: "en-GB" };
  function initialLang() {
    const saved = keep.get("pw-lang", null);
    if (LANGS.includes(saved)) return saved;
    const nav = (navigator.languages && navigator.languages[0]) || navigator.language || "de";
    return nav.toLowerCase().startsWith("de") ? "de" : "en";
  }
  let LANG = initialLang();
  /** Text aus i18n.js; Platzhalter {name} werden ersetzt (Werte kommen bereits formatiert). */
  function L(key, params) {
    let s = DICT[LANG][key] ?? DICT.de[key] ?? key;
    if (params) s = s.replace(/\{(\w+)\}/g, (m, k) => (params[k] ?? m));
    return s;
  }

  // ------------------------------------------------------------------ Zahlen & Daten
  // de: 1.234,56 · +3,2 % · 12.345 €     en: 1,234.56 · +3.2% · €12,345
  // Monatsnamen fest statt über Intl: en-GB liefert sonst je nach Browser "Sept"
  const MON = { de: ["Jan", "Feb", "Mär", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Dez"],
    en: ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"] };
  let NF = {}, hhmm;
  function setLocale() {
    NF = {};
    hhmm = new Intl.DateTimeFormat(LOCALE[LANG], { hour: "2-digit", minute: "2-digit", hour12: false });
  }
  setLocale();
  const two = (n) => String(n).padStart(2, "0");
  /** Zeitpunkt in Ortszeit: de "11.12., 15:02", en "11 Dec, 15:02" */
  const ddhh = { format(d) {
    return (LANG === "de" ? `${two(d.getDate())}.${two(d.getMonth() + 1)}.` : `${d.getDate()} ${MON.en[d.getMonth()]}`) + ", " + hhmm.format(d);
  } };
  const nf = (d) => NF[d] || (NF[d] = new Intl.NumberFormat(LOCALE[LANG], { minimumFractionDigits: d, maximumFractionDigits: d }));
  function num(x, d = 2, sign = false) {
    if (x === null || x === undefined || Number.isNaN(x)) return "–";
    const s = nf(d).format(Math.abs(x));
    if (Math.abs(x) < 0.5 * 10 ** -d) return s;
    return (x < 0 ? "−" : sign ? "+" : "") + s;
  }
  const pct = (x, d = 1, sign = true) => (x == null ? "–" : num(x, d, sign) + (LANG === "de" ? "\u00a0%" : "%"));
  function eur(x, d = 0, sign = false) {
    if (x == null) return "–";
    const s = num(x, d, sign);
    if (LANG === "de") return s + "\u00a0€";
    return /^[+−]/.test(s) ? s[0] + "€" + s.slice(1) : "€" + s;
  }
  const pp = (x) => (x == null ? "–" : num(x, 1, true) + "\u00a0" + L("dep.pp"));
  const pdec = (p) => (p == null ? 2 : Math.abs(p) < 1 ? 4 : Math.abs(p) >= 10000 ? 0 : 2);
  const price = (p) => num(p, pdec(p));
  const dir = (x) => (x > 0 ? "up" : x < 0 ? "down" : "");
  const arrow = (x) => (x > 0 ? "↑" : x < 0 ? "↓" : "");
  /** Kalendertag "YYYY-MM-DD": de "11.12.2026", en "11 Dec 2026" */
  function day(s) {
    if (!s) return "–";
    const [y, m, d] = s.slice(0, 10).split("-");
    return LANG === "de" ? `${d}.${m}.${y}` : `${+d} ${MON.en[+m - 1]} ${y}`;
  }
  const isoDay = (d) => d.toISOString().slice(0, 10);
  // Zeitstempel aus dem Chart (String, BusinessDay oder Unix) -> "YYYY-MM-DD"
  const tkey = (t) => (t == null ? null : typeof t === "string" ? t : typeof t === "number" ? isoDay(new Date(t * 1000))
    : `${t.year}-${String(t.month).padStart(2, "0")}-${String(t.day).padStart(2, "0")}`);
  // Börsenkürzel von Yahoo; Namen mit Übersetzung stehen in i18n.js (ex.*)
  const EXCHANGES = { NMS: "NASDAQ", NGM: "NASDAQ", NCM: "NASDAQ", NYQ: "NYSE", ASE: "NYSE American", GER: "Xetra",
    AMS: "Euronext Amsterdam", PAR: "Euronext Paris", MIL: "Borsa Italiana" };
  const exchange = (code) => (code && DICT.de["ex." + code] ? L("ex." + code) : EXCHANGES[code] || code || "");
  const stripIcon = (t) => String(t || "").replace(/^[^\p{L}\p{N}]+/u, "");

  // ------------------------------------------------------------------ Zustand
  const S = {
    data: null, sel: null, detail: null, req: 0, stamp: null,
    range: keep.get("pw-range", "1J"),
    depotRange: keep.get("pw-drange", "1J"),
    overlays: new Set(keep.get("pw-ovl", ["sma20", "sma50", "sma200", "levels", "signals"])),
    sort: keep.get("pw-sort", "weight"),
    query: "",
    alertDays: keep.get("pw-adays", 7),
  };
  const charts = { price: null, depot: null };

  // ------------------------------------------------------------------ API
  async function api(path, opts = {}) {
    let r;
    const headers = { ...(opts.headers || {}), "X-Lang": LANG };
    try { r = await fetch(path, { ...opts, headers }); } catch { throw new Error(L("err.offline")); }
    let body = null;
    try { body = await r.json(); } catch { /* kein JSON */ }
    if (!r.ok) {
      const det = body && body.detail;
      throw new Error(typeof det === "string" ? det : L("err.request", { s: r.status }));
    }
    return body;
  }
  const post = (path, json) => api(path, json === undefined ? { method: "POST" } :
    { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(json) });

  // ------------------------------------------------------------------ Meldungen
  function toast(msg, err = false) {
    const el = document.createElement("div");
    el.className = "toast" + (err ? " err" : "");
    el.textContent = msg;
    $("#toasts").append(el);
    setTimeout(() => el.remove(), err ? 7000 : 4200);
  }
  async function busy(btn, fn) {
    if (btn) { btn.disabled = true; btn.classList.add("busy"); }
    try { return await fn(); } catch (e) { toast(e.message, true); } finally { if (btn) { btn.disabled = false; btn.classList.remove("busy"); } }
  }

  // ------------------------------------------------------------------ Farben aus den CSS-Tokens
  const cssv = (n) => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
  function palette() {
    const o = {};
    ["stage", "panel", "grid", "line", "line-strong", "ink", "ink2", "muted", "up", "down", "accent", "caution", "raised"].forEach((k) => { o[k] = cssv("--" + k); });
    return o;
  }
  function alpha(hex, a) {
    let h = hex.replace("#", "");
    if (h.length === 3) h = h.split("").map((c) => c + c).join("");
    const n = parseInt(h, 16);
    return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${a})`;
  }

  // ------------------------------------------------------------------ Laden
  async function loadState(force = false) {
    let data;
    try { data = await api("/api/state"); } catch (e) { toast(e.message, true); return; }
    const stamp = `${data.meta.last_fetch}|${data.meta.last_cycle}`;
    const changed = S.stamp !== null && stamp !== S.stamp;
    const first = S.data === null;
    S.data = data;
    S.stamp = stamp;
    renderTop();
    renderList();
    if (first) route();
    else if (changed || force) refreshView();
    const loading = data.meta.warming || data.instruments.some((i) => !i.has_data);
    if (loading) setTimeout(() => loadState(true), 2500);
  }
  function refreshView() {
    if (S.sel === "depot") renderDepot();
    else if (S.sel) loadInstrument(S.sel, true);
  }

  // ------------------------------------------------------------------ Kopfzeile
  function renderTop() {
    const { depot: d, meta } = S.data;
    const k = (label, value, extra = "", cls = "") =>
      `<div class="kpi ${cls}"><span class="k">${label}</span><span class="v">${value}${extra ? `<small>${extra}</small>` : ""}</span></div>`;
    if (d) {
      const p1 = (d.perf.find((p) => p.key === "1J") || {});
      $("#kpis").innerHTML =
        k(L("kpi.value"), eur(d.total_value)) +
        k(L("kpi.today"), `<span class="${dir(d.day_change)}">${eur(d.day_change, 0, true)}</span>`, `<span class="${dir(d.day_pct)}">${pct(d.day_pct)}</span>`) +
        k(L("kpi.since"), `<span class="${dir(d.pnl)}">${eur(d.pnl, 0, true)}</span>`, `<span class="${dir(d.pnl_pct)}">${pct(d.pnl_pct)}</span>`, "opt2") +
        k(L("kpi.year"), `<span class="${dir(p1.value)}">${pct(p1.value)}</span>`, p1.benchmark != null ? `${esc(meta.benchmark.name)} ${pct(p1.benchmark)}` : "", "opt") +
        k(L("kpi.risk"), eur(d.total_risk), d.risk_pct != null ? pct(d.risk_pct, 1, false) : "", "opt");
      $("#lamps").hidden = false;
      $("#lamps").innerHTML = d.lamps.map((l) => {
        const tip = l.hints.length ? l.hints.map((h) => h.text + (h.tickers.length ? " " + h.tickers.join(", ") : "")).join("\n") : L("lamp.nothing");
        const state = L("lamp.state." + l.level);
        return `<button type="button" class="lamp" data-lamp="${l.key}" data-level="${l.level}" title="${esc(tip)}" aria-label="${esc(l.label)}: ${state}"><i></i><span>${esc(l.label)}</span></button>`;
      }).join("");
    } else {
      $("#kpis").innerHTML = `<div class="kpi-empty">${L("kpi.empty")} <button type="button" data-act="import">${L("kpi.import")}</button></div>`;
      $("#lamps").hidden = true;
    }
    const when = meta.last_fetch ? hhmm.format(new Date(meta.last_fetch)) : null;
    $("#status").innerHTML =
      (meta.data_source === "demo" ? `<span class="chip demo" title="${esc(L("status.demo.title"))}"><span class="long">${L("status.demo")}</span><span class="short">${L("status.demo.short")}</span></span>` : "") +
      (when ? `<span class="when">${L("status.asof", { t: when })}</span>` : "");
    const n = S.data.alerts_24h;
    $("#alert-count").hidden = !n;
    $("#alert-count").textContent = n > 99 ? "99+" : n;
    $("#tg-state").textContent = L(meta.telegram ? "menu.tg.on" : "menu.tg.off");
    $$(".desktop-only").forEach((el) => { el.hidden = !meta.desktop; });
  }

  // ------------------------------------------------------------------ Liste
  function spark(vals) {
    if (!vals || vals.length < 2) return `<span class="sp"></span>`;
    const w = 62, h = 26, p = 2;
    let min = Infinity, max = -Infinity;
    for (const v of vals) { if (v < min) min = v; if (v > max) max = v; }
    const sx = (w - 2 * p) / (vals.length - 1);
    const sy = max === min ? 0 : (h - 2 * p) / (max - min);
    const pts = vals.map((v, i) => `${(p + i * sx).toFixed(1)},${(h - p - (v - min) * sy).toFixed(1)}`).join(" ");
    const col = vals[vals.length - 1] >= vals[0] ? "var(--up)" : "var(--down)";
    return `<svg class="sp" viewBox="0 0 ${w} ${h}" aria-hidden="true"><polyline points="${pts}" fill="none" stroke="${col}" stroke-width="1.3" stroke-linejoin="round" stroke-linecap="round" opacity=".9"/></svg>`;
  }
  const scoreChip = (s) => (s ? `<span class="score" data-s="${s}" title="${L("score.chip", { s })}">${s}</span>` : "");

  function sorted(arr, group) {
    const by = {
      weight: (a, b) => (b.position?.weight_pct ?? -1) - (a.position?.weight_pct ?? -1) || (b.score || 0) - (a.score || 0),
      score: (a, b) => (b.score || 0) - (a.score || 0) || a.ticker.localeCompare(b.ticker),
      move: (a, b) => Math.abs(b.day_pct || 0) - Math.abs(a.day_pct || 0),
      name: (a, b) => (a.name || a.ticker).localeCompare(b.name || b.ticker, LOCALE[LANG]),
    };
    const key = group === "watch" && S.sort === "weight" ? "score" : S.sort;
    return [...arr].sort(by[key]);
  }

  function rowHtml(it) {
    const nodata = !it.has_data;
    return `<button type="button" class="row" role="option" data-sel="${esc(it.ticker)}" aria-selected="${S.sel === it.ticker}">
      <span class="tk">${esc(it.ticker)}</span>
      <span class="nm">${esc(it.name || "")}</span>
      ${nodata ? `<span class="sp"></span>` : spark(it.spark)}
      <span class="px">${nodata ? "" : price(it.last)}</span>
      <span class="ch ${dir(it.day_pct)}">${nodata ? `<span class="muted">${L("list.no_data")}</span>` : pct(it.day_pct)}</span>
      <span class="sc">${scoreChip(it.score)}</span>
    </button>`;
  }

  function renderList() {
    const { instruments, depot, meta } = S.data;
    const q = S.query.trim().toLowerCase();
    const match = (i) => !q || i.ticker.toLowerCase().includes(q) || (i.name || "").toLowerCase().includes(q);
    const port = sorted(instruments.filter((i) => i.in_portfolio && match(i)), "port");
    const watch = sorted(instruments.filter((i) => !i.in_portfolio && i.in_watchlist && match(i)), "watch");
    let html = "";
    if (!q) {
      html += `<button type="button" class="row total" role="option" data-sel="depot" aria-selected="${S.sel === "depot"}">
        <span class="tk">${L("list.total")}</span>
        <span class="nm">${depot ? L("list.positions", { n: port.length }) : L("list.not_imported")}</span>
        <span class="px">${depot ? eur(depot.total_value) : ""}</span>
        <span class="ch ${depot ? dir(depot.day_pct) : ""}">${depot ? pct(depot.day_pct) : ""}</span>
        <span class="sc"></span></button>`;
    }
    const up = S.query.trim().toUpperCase();
    const offer = up && TICKER_RE.test(up) && !instruments.some((i) => i.ticker === up);
    if (offer) {
      html += `<button type="button" class="row action" role="option" data-sel="${esc(up)}" aria-selected="false">
        <span class="tk">${L("list.open", { t: esc(up) })}</span><span class="nm">${L("list.open.sub")}</span>
        <span class="sp"></span><span class="px"></span><span class="ch"></span><span class="sc"></span></button>`;
    }
    const loading = meta.warming && !instruments.some((i) => i.has_data);
    if (port.length) html += `<div class="group-head">${L("list.portfolio")} <span>${port.length}</span></div>` + port.map(rowHtml).join("");
    if (watch.length) html += `<div class="group-head">${L("list.watchlist")} <span>${watch.length}</span></div>` + watch.map(rowHtml).join("");
    if (loading) html += `<div class="empty-note">${L("list.loading")}</div>` + `<div class="skeleton"></div>`.repeat(5);
    else if (!port.length && !watch.length && !offer) {
      html += `<div class="empty-note">${q ? L("list.no_match", { q: esc(S.query) }) : L("list.empty")}</div>`;
    }
    $("#list").innerHTML = html;
  }
  function markSelection() {
    $$("#list .row").forEach((r) => r.setAttribute("aria-selected", String(r.dataset.sel === S.sel)));
    const cur = $(`#list .row[aria-selected="true"]`);
    if (cur) cur.scrollIntoView({ block: "nearest" });
  }

  // ------------------------------------------------------------------ Navigation
  function go(sel) {
    const h = sel === "depot" ? "#/depot" : "#/" + encodeURIComponent(sel);
    if (location.hash === h) route(); else location.hash = h;
  }
  function route() {
    if (!S.data) return;
    const raw = decodeURIComponent(location.hash.replace(/^#\/?/, ""));
    document.body.classList.toggle("detail", raw !== "");
    let sel = raw ? (raw.toLowerCase() === "depot" ? "depot" : raw.toUpperCase()) : null;
    if (!sel) sel = S.data.depot ? "depot" : (S.data.instruments[0]?.ticker || "depot");
    S.sel = sel;
    markSelection();
    if (sel === "depot") renderDepot(); else loadInstrument(sel);
  }

  // ------------------------------------------------------------------ Charts: gemeinsame Optionen
  function baseOptions(c, formatter) {
    return {
      autoSize: true,
      layout: {
        background: { type: "solid", color: c.stage }, textColor: c.muted, fontSize: 12,
        fontFamily: "'Barlow SC', 'Barlow Semi Condensed', system-ui, sans-serif",
        panes: { separatorColor: c.line, separatorHoverColor: alpha(c.accent, 0.22), enableResize: true },
        attributionLogo: true,
      },
      grid: { vertLines: { visible: false }, horzLines: { color: c.grid } },
      rightPriceScale: { borderVisible: false, minimumWidth: 76 },
      timeScale: {
        borderVisible: false, rightOffset: 6, minBarSpacing: 1.2,
        // 0 = Jahr, 1 = Monat, sonst Tag – Monatsnamen in der gewählten Sprache
        tickMarkFormatter: (t, type) => { const [y, m, d] = tkey(t).split("-"); return type === 0 ? y : type === 1 ? MON[LANG][+m - 1] : String(+d); },
      },
      crosshair: {
        mode: LC.CrosshairMode.Normal,
        vertLine: { color: c.muted, width: 1, style: LC.LineStyle.Solid, labelBackgroundColor: c.ink2 },
        horzLine: { color: c.muted, width: 1, style: LC.LineStyle.Solid, labelBackgroundColor: c.ink2 },
      },
      localization: { locale: LOCALE[LANG], timeFormatter: (t) => day(tkey(t)), priceFormatter: formatter || ((p) => num(p, pdec(p))) },
    };
  }
  function destroy(which) {
    const ch = charts[which];
    if (!ch) return;
    ch.ro?.disconnect();
    ch.chart.remove();
    charts[which] = null;
  }
  const MONTHS = { "3M": 3, "6M": 6, "1J": 12, "2J": 24 };
  function rangeStart(lastIso, key) {
    const d = new Date(lastIso + "T00:00:00Z");
    if (key === "YTD") return `${lastIso.slice(0, 4)}-01-01`;
    if (key === "1M") d.setUTCMonth(d.getUTCMonth() - 1);
    else d.setUTCMonth(d.getUTCMonth() - (MONTHS[key] || 12));
    return isoDay(d);
  }

  // ------------------------------------------------------------------ Einzelwert
  async function loadInstrument(t, keepView = false) {
    const req = ++S.req;
    if (!keepView) {
      destroy("depot");
      $("#stage").innerHTML = `<div class="stage-empty"><p>${L("inst.loading", { t: esc(t) })}</p></div>`;
      $("#inspector").innerHTML = "";
    }
    let d;
    try { d = await api("/api/instrument/" + encodeURIComponent(t)); } catch (e) {
      if (req !== S.req) return;
      destroy("price");
      $("#stage").innerHTML = `<div class="stage-empty"><h2>${L("inst.not_found", { t: esc(t) })}</h2><p>${esc(e.message)}</p>
        <button type="button" class="btn" data-sel="depot">${L("inst.to_depot")}</button></div>`;
      return;
    }
    if (req !== S.req) return;
    S.detail = d;
    renderInstrument(d);
  }

  const OVL = [
    ["sma20", "ovl.sma20", (c) => `<line x1="0" y1="4" x2="18" y2="4" stroke="${c.ink2}" stroke-width="1.2"/>`],
    ["ema20", "ovl.ema20", (c) => `<line x1="0" y1="4" x2="18" y2="4" stroke="${c.ink2}" stroke-width="1.2" stroke-dasharray="3 2"/>`],
    ["sma50", "ovl.sma50", (c) => `<line x1="0" y1="4" x2="18" y2="4" stroke="${c.accent}" stroke-width="2.2"/>`],
    ["sma200", "ovl.sma200", (c) => `<line x1="0" y1="4" x2="18" y2="4" stroke="${c.ink}" stroke-width="2.2"/>`],
    ["bollinger", "ovl.bollinger", (c) => `<line x1="0" y1="1.5" x2="18" y2="1.5" stroke="${c.muted}" stroke-dasharray="1 2"/><line x1="0" y1="6.5" x2="18" y2="6.5" stroke="${c.muted}" stroke-dasharray="1 2"/>`],
    ["levels", "ovl.levels", (c) => `<line x1="0" y1="4" x2="18" y2="4" stroke="${c.muted}" stroke-dasharray="4 3"/>`],
    ["signals", "ovl.signals", (c) => `<path d="M3 7 6 2 9 7Z" fill="${c.up}"/><path d="M11 1h6l-3 5Z" fill="${c.down}"/>`],
  ];

  function renderInstrument(d) {
    const prev = charts.price;
    const keepRange = prev && prev.d.ticker === d.ticker ? prev.chart.timeScale().getVisibleLogicalRange() : null;
    const c = palette();
    const role = L(d.tracked ? "role." + d.role : "role.untracked");
    const ex = exchange(d.exchange);
    $("#stage").innerHTML = `
      <section class="stage-head">
        <div class="title">
          <button type="button" class="btn quiet back" data-back>${L("back")}</button>
          <h1>${esc(d.name)}</h1>
          <div class="sub"><b>${esc(d.ticker)}</b>${ex ? `<span>${esc(ex)}</span>` : ""}<span>${esc(d.currency || "")}</span>${d.sector ? `<span>${esc(d.sector_name || d.sector)}</span>` : ""}<span class="tag">${role}</span></div>
        </div>
        <div class="quote">
          <div class="px">${price(d.last)}<small>${esc(d.currency || "")}</small></div>
          <div class="chg ${dir(d.day_pct)}">${arrow(d.day_pct)} ${num(d.day_abs, pdec(d.last), true)} (${pct(d.day_pct)})<span class="asof">${L("asof", { d: day(d.date) })}</span></div>
        </div>
        <div class="controls">
          <div class="seg" id="range" role="group" aria-label="${L("range.aria")}">${["3M", "6M", "1J", "2J", "Max"].map((r) => `<button type="button" data-range="${r}" aria-pressed="${S.range === r}">${L("range." + r)}</button>`).join("")}</div>
          <div class="toggles" id="ovl" role="group" aria-label="${L("ovl.aria")}">${OVL.map(([id, key, sw]) =>
            `<button type="button" class="toggle" data-ovl="${id}" aria-pressed="${S.overlays.has(id)}"><svg viewBox="0 0 18 8" aria-hidden="true">${sw(c)}</svg>${L(key)}</button>`).join("")}</div>
        </div>
      </section>
      <div class="chart-wrap" id="chart-wrap">
        <div class="chart" id="chart"></div>
        <div class="legend" id="lg0"></div><div class="legend" id="lg1"></div><div class="legend" id="lg2"></div>
      </div>`;
    $("#inspector").innerHTML = inspectorInstrument(d);
    buildPriceChart(d);
    if (keepRange && charts.price) charts.price.chart.timeScale().setVisibleLogicalRange(keepRange);
  }

  function buildPriceChart(d) {
    destroy("price");
    destroy("depot");
    const el = $("#chart");
    if (!el || !d.candles.length) return;
    const c = palette();
    const dec = pdec(d.last);
    const chart = LC.createChart(el, baseOptions(c, (p) => num(p, dec)));
    const candles = chart.addSeries(LC.CandlestickSeries, {
      upColor: c.stage, downColor: c.down, borderUpColor: c.up, borderDownColor: c.down,
      wickUpColor: c.up, wickDownColor: c.down, priceLineColor: c.muted, priceLineStyle: LC.LineStyle.Dotted,
      priceFormat: { type: "price", precision: pdec(d.last), minMove: 10 ** -pdec(d.last) },
    }, 0);
    candles.setData(d.candles);
    candles.priceScale().applyOptions({ scaleMargins: { top: 0.08, bottom: 0.2 } });

    const vol = chart.addSeries(LC.HistogramSeries, { priceScaleId: "vol", priceFormat: { type: "volume" }, lastValueVisible: false, priceLineVisible: false }, 0);
    vol.priceScale().applyOptions({ scaleMargins: { top: 0.84, bottom: 0 }, visible: false });
    vol.setData(d.volume.map((v) => ({ time: v.time, value: v.value, color: alpha(v.up ? c.up : c.down, 0.3) })));

    const lineOpts = { priceLineVisible: false, lastValueVisible: true, crosshairMarkerVisible: false };
    const defs = {
      sma20: ["sma_20", "SMA 20", c.ink2, 1, LC.LineStyle.Solid],
      ema20: ["ema_20", "EMA 20", c.ink2, 1, LC.LineStyle.Dashed],
      sma50: ["sma_50", "SMA 50", c.accent, 2, LC.LineStyle.Solid],
      sma200: ["sma_200", "SMA 200", c.ink, 2, LC.LineStyle.Solid],
    };
    const lines = {};
    for (const [id, [key, title, color, width, style]] of Object.entries(defs)) {
      if (!d.lines[key] || !d.lines[key].length) continue;
      lines[id] = chart.addSeries(LC.LineSeries, { ...lineOpts, color, lineWidth: width, lineStyle: style, title, visible: S.overlays.has(id) }, 0);
      lines[id].setData(d.lines[key]);
    }
    const bb = { ...lineOpts, lastValueVisible: false, color: c.muted, lineWidth: 1, lineStyle: LC.LineStyle.Dotted, visible: S.overlays.has("bollinger") };
    lines.bbU = chart.addSeries(LC.LineSeries, bb, 0);
    lines.bbU.setData(d.lines.bb_upper || []);
    lines.bbL = chart.addSeries(LC.LineSeries, bb, 0);
    lines.bbL.setData(d.lines.bb_lower || []);

    const rsi = chart.addSeries(LC.LineSeries, {
      color: c.ink, lineWidth: 1, priceLineVisible: false, crosshairMarkerVisible: false,
      autoscaleInfoProvider: () => ({ priceRange: { minValue: 0, maxValue: 100 } }),
    }, 1);
    rsi.setData(d.rsi);
    d.rsi_bounds.forEach((v) => rsi.createPriceLine({ price: v, color: c["line-strong"], lineWidth: 1, lineStyle: LC.LineStyle.Solid, axisLabelVisible: true }));

    const hist = chart.addSeries(LC.HistogramSeries, { priceLineVisible: false, lastValueVisible: false }, 2);
    hist.setData(d.macd_hist.map((p) => ({ ...p, color: alpha(p.value >= 0 ? c.up : c.down, 0.45) })));
    const macd = chart.addSeries(LC.LineSeries, { color: c.ink, lineWidth: 1, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false }, 2);
    macd.setData(d.macd);
    const sig = chart.addSeries(LC.LineSeries, { color: c.accent, lineWidth: 1, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false }, 2);
    sig.setData(d.macd_signal);

    const panes = chart.panes();
    panes[0].setStretchFactor(6);
    panes[1].setStretchFactor(1.5);
    panes[2].setStretchFactor(1.8);

    const ctx = { chart, d, c, candles, vol, lines, rsi, macd, sig, plines: [], markers: LC.createSeriesMarkers(candles, []) };
    charts.price = ctx;
    applyPriceLines(ctx);
    applyMarkers(ctx);
    applyRange(ctx);

    // Legenden je Fenster, folgen dem Fadenkreuz
    const evByDay = {};
    d.events.forEach((e) => { (evByDay[e.time] = evByDay[e.time] || []).push(e); });
    const idx = {};
    d.candles.forEach((k, i) => { idx[k.time] = i; });
    const valAt = (arr, t) => { const p = arr.find((x) => x.time === t); return p ? p.value : null; };
    const lastT = d.candles[d.candles.length - 1].time;
    function legend(t, data) {
      const i = idx[t];
      const k = d.candles[i] || d.candles[d.candles.length - 1];
      const prev = d.candles[(i ?? d.candles.length - 1) - 1];
      const ch = prev ? (k.close / prev.close - 1) * 100 : null;
      const ev = (evByDay[k.time] || []).map((e) => `<span class="ev">${esc(e.label)}</span>`).join("");
      $("#lg0").innerHTML = `<span><b>${day(k.time)}</b></span><span>${L("lg.open")} <b>${price(k.open)}</b></span><span>${L("lg.high")} <b>${price(k.high)}</b></span>` +
        `<span>${L("lg.low")} <b>${price(k.low)}</b></span><span>${L("lg.close")} <b>${price(k.close)}</b> <span class="${dir(ch)}">${pct(ch)}</span></span>${ev}`;
      const r = data ? data.get(rsi)?.value : valAt(d.rsi, k.time);
      $("#lg1").innerHTML = `<span>RSI 14 <b>${num(r, 1)}</b></span>`;
      const m = data ? data.get(macd)?.value : valAt(d.macd, k.time);
      const s = data ? data.get(sig)?.value : valAt(d.macd_signal, k.time);
      $("#lg2").innerHTML = `<span>MACD 12/26/9 <b>${num(m, 2)}</b></span><span>Signal <b>${num(s, 2)}</b></span>`;
    }
    legend(lastT, null);
    chart.subscribeCrosshairMove((p) => { if (p.time) legend(tkey(p.time), p.seriesData); else legend(lastT, null); });

    const place = () => {
      const ps = chart.panes();
      let top = 0;
      ps.forEach((pane, i) => {
        const lg = $("#lg" + i);
        if (lg) lg.style.top = `${top + 6}px`;
        top += pane.getHeight() + 1;
      });
    };
    ctx.ro = new ResizeObserver(() => requestAnimationFrame(place));
    ctx.ro.observe(el);
    requestAnimationFrame(place);
  }

  function applyPriceLines(ctx) {
    const { d, c, candles } = ctx;
    ctx.plines.forEach((pl) => candles.removePriceLine(pl));
    ctx.plines = [];
    const add = (o) => ctx.plines.push(candles.createPriceLine({ lineWidth: 1, axisLabelVisible: true, ...o }));
    if (S.overlays.has("levels")) {
      const sup = d.levels.filter((l) => l.price < d.last).slice(-2);
      const res = d.levels.filter((l) => l.price >= d.last).slice(0, 2);
      const st = { color: c.muted, lineStyle: LC.LineStyle.Dashed, axisLabelColor: c.raised, axisLabelTextColor: c.ink2 };
      sup.forEach((l) => add({ ...st, price: l.price, title: L("pl.support") }));
      res.forEach((l) => add({ ...st, price: l.price, title: L("pl.resistance") }));
    }
    const pos = d.position;
    if (pos && pos.stop_price) add({ price: pos.stop_price, color: c.down, lineStyle: LC.LineStyle.LargeDashed, title: L("pl.stop") });
    if (pos && pos.cost_trade) add({ price: pos.cost_trade, color: c.ink2, lineStyle: LC.LineStyle.Dotted, title: L("pl.cost") });
    d.user_levels.forEach((u) => add({ price: u.price, color: c.caution, lineStyle: LC.LineStyle.Dashed, title: L(u.side === "below" ? "pl.mark_below" : "pl.mark_above") }));
  }
  const MARKERS = {
    golden_cross: ["arrowUp", "belowBar", "up", "GC"],
    death_cross: ["arrowDown", "aboveBar", "down", "DC"],
    rsi_oversold: ["circle", "belowBar", "up", ""],
    rsi_overbought: ["circle", "aboveBar", "down", ""],
  };
  function applyMarkers(ctx) {
    const m = !S.overlays.has("signals") ? [] : ctx.d.events.filter((e) => MARKERS[e.code]).map((e) => {
      const [shape, position, col, text] = MARKERS[e.code];
      return { time: e.time, shape, position, color: ctx.c[col], text, size: shape === "circle" ? 0.6 : 1 };
    });
    ctx.markers.setMarkers(m);
  }
  function applyRange(ctx) {
    const last = ctx.d.candles[ctx.d.candles.length - 1].time;
    if (S.range === "Max") ctx.chart.timeScale().fitContent();
    else ctx.chart.timeScale().setVisibleRange({ from: rangeStart(last, S.range), to: last });
  }
  function applyOverlays(ctx) {
    for (const id of ["sma20", "ema20", "sma50", "sma200"]) ctx.lines[id]?.applyOptions({ visible: S.overlays.has(id) });
    ctx.lines.bbU.applyOptions({ visible: S.overlays.has("bollinger") });
    ctx.lines.bbL.applyOptions({ visible: S.overlays.has("bollinger") });
    applyPriceLines(ctx);
    applyMarkers(ctx);
  }

  // ------------------------------------------------------------------ Inspektor: Einzelwert
  const CAT_ORDER = ["trend", "momentum", "volatility", "levels"];
  function inspectorInstrument(d) {
    const s = d.score;
    const pf = d.role !== "watchlist";
    const scaleL = L(pf ? "scale.exit" : "scale.no_entry");
    const scaleR = L(pf ? "scale.add" : "scale.entry");
    let h = `<section class="sec"><h2>${L("sec.assessment")} <span>${L("asof", { d: day(d.date) })}</span></h2>
      <div class="verdict"><div class="big">${s.score}<small>/5</small></div><div class="lbl">${esc(s.label)}</div><div class="act">${esc(s.advice)}</div></div>
      <div class="meter" data-s="${s.score}" role="img" aria-label="${L("meter.aria", { s: s.score })}"><i></i><i></i><i></i><i></i><i></i></div>
      <div class="meter-scale"><span>${scaleL}</span><span>${scaleR}</span></div></section>`;

    h += `<section class="sec"><h2>${L("sec.breakdown")} <span>${L("sec.breakdown.sub")}</span></h2><div class="comp">` +
      CAT_ORDER.filter((k) => s.components[k] !== undefined).map((k) => {
        const v = s.components[k];
        const w = Math.min(Math.abs(v), 1) * 50;
        return `<span class="cl">${esc(s.categories[k])}<span class="w">${pct((s.weights[k] || 0) * 100, 0, false)}</span></span>
          <span class="dbar" aria-hidden="true" title="${num(v, 2, true)}"><b class="${v >= 0 ? "pos" : "neg"}" style="width:${w}%"></b></span>
          <span class="val ${dir(v)}">${num(v, 2, true)}</span>`;
      }).join("") + `</div></section>`;

    const groups = [...CAT_ORDER, "events"].map((k) => {
      const items = s.reasons.filter((r) => r.category === k);
      if (!items.length) return "";
      const title = s.categories[k];
      return `<div><h3>${esc(title)}</h3><ul>${items.map((r) =>
        `<li><i class="${r.sign > 0 ? "p" : r.sign < 0 ? "n" : "z"}" aria-hidden="true">${r.sign > 0 ? "↑" : r.sign < 0 ? "↓" : "·"}</i><span>${esc(r.text)}</span></li>`).join("")}</ul></div>`;
    }).join("");
    h += `<section class="sec"><h2>${L("sec.reasons")}</h2><div class="reasons">${groups}</div></section>`;

    const st = d.stats, nr = d.nearest;
    const dist = (v) => (v == null || d.last == null ? null : (v / d.last - 1) * 100);
    const fact = (label, value, x = "", cls = "") => `<dt>${label}</dt><dd class="${cls}">${value}</dd><dd class="x">${x}</dd>`;
    const rsiTxt = st.rsi == null ? "" : L(st.rsi >= d.rsi_bounds[1] ? "f.overbought" : st.rsi <= d.rsi_bounds[0] ? "f.oversold" : "f.neutral");
    let facts = "";
    if (nr.resistance) facts += fact(L("f.resistance"), price(nr.resistance.price), pct(nr.resistance.dist_pct));
    if (nr.support) facts += fact(L("f.support"), price(nr.support.price), pct(nr.support.dist_pct));
    facts += fact(L("f.high52"), price(st.high_52w), pct(dist(st.high_52w)));
    facts += fact(L("f.low52"), price(st.low_52w), pct(dist(st.low_52w)));
    if (st.sma_200) facts += fact(L("f.sma200"), price(st.sma_200), pct(dist(st.sma_200)));
    facts += fact(L("f.rsi"), num(st.rsi, 1), rsiTxt);
    facts += fact(L("f.atr"), pct(st.atr_pct, 1, false), L("f.per_day"));
    d.user_levels.forEach((u) => { facts += fact(esc(u.note || L(u.side === "below" ? "f.mark_below" : "f.mark_above")), price(u.price), pct(dist(u.price))); });
    h += `<section class="sec"><h2>${L("sec.levels")} <span>${L("sec.levels.sub", { c: esc(d.currency || "") })}</span></h2><dl class="facts">${facts}</dl></section>`;

    const p = d.position;
    if (p) {
      let pf2 = "";
      pf2 += fact(L("p.qty"), num(p.quantity, Number.isInteger(p.quantity) ? 0 : 3));
      pf2 += fact(L("p.cost"), price(p.cost_trade), esc(d.currency || ""));
      pf2 += fact(L("p.value"), eur(p.value_eur));
      pf2 += fact(L("p.pnl"), eur(p.pnl_eur, 0, true), pct(p.pnl_pct), dir(p.pnl_eur));
      pf2 += fact(L("p.weight"), pct(p.weight_pct, 1, false));
      pf2 += fact(L("p.stop"), price(p.stop_price), p.stop_dist_pct != null ? pct(-p.stop_dist_pct) : "", p.stop_dist_pct != null && p.stop_dist_pct <= 2 ? "down" : "");
      pf2 += fact(L("p.risk"), eur(p.risk_eur));
      h += `<section class="sec"><h2>${L("sec.position")}</h2><dl class="facts">${pf2}</dl>${p.stop_desc ? `<div class="facts-note">${L("p.stop_note", { d: esc(p.stop_desc) })}</div>` : ""}` +
        (d.sources.length ? `<div class="facts-note">${L("pos.from", { d: d.sources.map(esc).join(", ") })}</div>` : "") +
        (d.cockpit ? `<div class="btn-row" style="margin-top:10px"><button type="button" class="btn" data-pos-edit="${esc(d.ticker)}">${L("pos.edit")}</button></div>` : "") + `</section>`;
    }

    h += `<section class="sec"><h2>${L("sec.alerts")} <span>${d.alerts.length ? L("alerts.latest", { n: d.alerts.length }) : ""}</span></h2>` + (d.alerts.length
      ? `<ul class="mini-alerts">${d.alerts.map((a) => `<li data-sev="${a.severity}"><i></i><div>${esc(stripIcon(a.title))}<time>${ddhh.format(new Date(a.ts))}</time></div></li>`).join("")}</ul>`
      : `<div class="muted">${L("alerts.none_value")}</div>`) + `</section>`;

    const take = !d.in_portfolio ? `<button type="button" class="btn" data-pos-edit="${esc(d.ticker)}" data-ccy="${esc(d.currency || "")}">${L("pos.take")}</button>` : "";
    if (!d.tracked) {
      h += `<section class="sec"><div class="btn-row"><button type="button" class="btn primary" data-watch-add="${esc(d.ticker)}">${L("btn.watch_add")}</button>${take}</div></section>`;
    } else if (d.in_watchlist && !d.in_portfolio) {
      h += `<section class="sec"><div class="btn-row">${take}<button type="button" class="btn quiet" data-watch-remove="${esc(d.ticker)}">${L("btn.watch_remove")}</button></div></section>`;
    }
    h += `<div class="disclaimer">${esc(S.data.meta.disclaimer)} ${L("prices.note")}</div>`;
    return h;
  }

  // ------------------------------------------------------------------ Depot
  function renderDepot() {
    S.req++;
    S.detail = null;
    destroy("price");
    const d = S.data.depot;
    if (!d) {
      destroy("depot");
      $("#stage").innerHTML = `<div class="stage-empty"><h2>${L("dep.empty.title")}</h2>
        <p>${L("dep.empty.text")}</p>
        <div class="btn-row" style="justify-content:center"><button type="button" class="btn primary" data-act="import">${L("kpi.import")}</button><button type="button" class="btn" data-pos-add>${L("pos.add")}</button></div></div>`;
      $("#inspector").innerHTML = `<section class="sec"><h2>${L("dep.how")}</h2><div class="reasons"><ul>
        <li><i class="z">1</i><span>${L("dep.how.1")}</span></li>
        <li><i class="z">2</i><span>${L("dep.how.2")}</span></li>
        <li><i class="z">3</i><span>${L("dep.how.3", { n: S.data.meta.check_interval })}</span></li></ul></div></section>
        <div class="disclaimer">${esc(S.data.meta.disclaimer)}</div>`;
      return;
    }
    const pos = S.data.instruments.filter((i) => i.in_portfolio && i.position).sort((a, b) => b.position.weight_pct - a.position.weight_pct);
    const bm = S.data.meta.benchmark;
    const bench = bm.name;
    const c = palette();
    $("#stage").innerHTML = `
      <section class="stage-head">
        <div class="title">
          <button type="button" class="btn quiet back" data-back>${L("back")}</button>
          <h1>${L("dep.title")}</h1>
          <div class="sub"><span>${L("list.positions", { n: `<b>${pos.length}</b>` })}</span><span>${L("dep.cost", { v: `<b>${eur(d.total_cost)}</b>` })}</span><span><button type="button" class="btn quiet small-btn" data-pos-add>+ ${L("pos.add")}</button></span><span class="bench"><label for="bench-sel">${L("dep.vs.label")}</label><select id="bench-sel" class="inline-select" title="${esc(bm.label)}"><option value="${esc(bm.key)}">${esc(bench)}</option></select></span></div>
          <form class="bench-custom" id="bench-custom" hidden>
            <input id="bench-tk" required maxlength="20" spellcheck="false" autocomplete="off" placeholder="${esc(L("bm.custom.ph"))}" aria-label="${esc(L("bm.custom.symbol"))}">
            <input id="bench-nm" maxlength="60" autocomplete="off" placeholder="${esc(L("bm.custom.name"))}" aria-label="${esc(L("bm.custom.name"))}">
            <button type="submit" class="btn primary">${L("bm.custom.apply")}</button><button type="button" class="btn quiet" id="bench-cancel">${L("cancel")}</button>
          </form>
        </div>
        <div class="quote">
          <div class="px">${eur(d.total_value)}</div>
          <div class="chg ${dir(d.day_change)}">${arrow(d.day_change)} ${eur(d.day_change, 0, true)} (${pct(d.day_pct)})<span class="asof">${L("dep.today")}</span></div>
        </div>
        <div class="controls">
          <div class="seg" id="drange" role="group" aria-label="${L("range.aria")}">${["1M", "3M", "YTD", "1J"].map((r) => `<button type="button" data-drange="${r}" aria-pressed="${S.depotRange === r}">${L("range." + r)}</button>`).join("")}</div>
          <div class="toggles" aria-label="${L("dep.legend.aria")}">
            <span class="toggle" aria-pressed="true"><svg viewBox="0 0 18 8" aria-hidden="true"><line x1="0" y1="4" x2="18" y2="4" stroke="${c.accent}" stroke-width="2.2"/></svg>${L("dep.legend.depot")}</span>
            <span class="toggle" aria-pressed="true"><svg viewBox="0 0 18 8" aria-hidden="true"><line x1="0" y1="4" x2="18" y2="4" stroke="${c.ink2}" stroke-width="1.4"/></svg>${L("dep.legend.bench", { b: esc(bench) })}</span>
          </div>
        </div>
      </section>
      <div class="depot-body">
        <div class="depot-chart"><div class="chart" id="dchart"></div><div class="legend" id="dlg" style="top:6px"></div></div>
        <div class="table-wrap">${positionsTable(pos, d)}</div>
      </div>`;
    $("#inspector").innerHTML = inspectorDepot(d);
    buildDepotChart(d);
    fillBenchmarks();
  }

  // ------------------------------------------------------------------ Vergleichsindex
  async function settingsData(force) {
    if (force || !S.settings || S.settings._lang !== LANG) {
      S.settings = await api("/api/settings");
      S.settings._lang = LANG;
    }
    return S.settings;
  }
  async function fillBenchmarks() {
    const sel = $("#bench-sel");
    if (!sel) return;
    let st;
    try { st = await settingsData(); } catch { return; }
    if (!$("#bench-sel")) return;
    sel.innerHTML = benchOptions(st, S.data.meta.benchmark);
  }
  function benchOptions(st, cur) {
    const opt = (b, text) => `<option value="${esc(b.key)}"${b.key === cur.key ? " selected" : ""}>${esc(text)}</option>`;
    const etf = st.benchmarks.filter((b) => b.kind === "etf");
    const idx = st.benchmarks.filter((b) => b.kind !== "etf");
    return `<optgroup label="${esc(L("bm.group.etf"))}">${etf.map((b) => opt(b, b.name)).join("")}</optgroup>` +
      `<optgroup label="${esc(L("bm.group.index"))}">${idx.map((b) => opt(b, `${b.name} · ${b.kind === "total" ? L("bm.short.total") : L("bm.short.price")}`)).join("")}</optgroup>` +
      `<optgroup label="${esc(L("bm.group.custom"))}">` +
      (cur.key === "custom" ? `<option value="custom" selected>${esc(cur.name)}</option>` : "") +
      `<option value="custom-new">${esc(L("bm.custom.other"))}</option></optgroup>`;
  }
  async function setBenchmark(body) {
    const st = await post("/api/settings", { benchmark: body });
    S.settings = { ...st, _lang: LANG };
    await loadState(true);
    toast(L("bm.saved", { b: st.benchmark.name }));
  }
  document.addEventListener("change", async (e) => {
    if (e.target.id !== "bench-sel") return;
    const v = e.target.value;
    if (v === "custom-new") {
      $("#bench-custom").hidden = false;
      $("#bench-tk").focus();
      return;
    }
    if (v === "custom") return;
    try { await setBenchmark({ key: v }); } catch (err) { toast(err.message, true); fillBenchmarks(); }
  });
  document.addEventListener("submit", async (e) => {
    if (e.target.id !== "bench-custom") return;
    e.preventDefault();
    const btn = e.target.querySelector("button[type=submit]");
    btn.disabled = true;
    try {
      await setBenchmark({ ticker: $("#bench-tk").value.trim().toUpperCase(), name: $("#bench-nm").value.trim() || null });
    } catch (err) { toast(err.message, true); btn.disabled = false; }
  });
  document.addEventListener("click", (e) => {
    if (e.target.id !== "bench-cancel") return;
    $("#bench-custom").hidden = true;
    fillBenchmarks();
  });

  function positionsTable(pos, d) {
    const lim = d.limits.position;
    const scale = Math.max(lim * 1.25, ...pos.map((p) => p.position.weight_pct)) || 1;
    const rows = pos.map((i) => {
      const p = i.position;
      const over = p.weight_pct > lim && !(d.limits.etf_exempt && i.sector === "ETF");
      return `<tr data-sel="${esc(i.ticker)}" tabindex="0">
        <td><span class="n">${esc(i.ticker)}</span><span class="s">${esc(i.name)}</span></td>
        <td>${num(p.quantity, Number.isInteger(p.quantity) ? 0 : 3)}</td>
        <td>${price(i.last)} <span class="muted">${esc(i.currency || "")}</span></td>
        <td class="${dir(i.day_pct)}">${pct(i.day_pct)}</td>
        <td>${eur(p.value_eur)}</td>
        <td><span class="wbar${over ? " over" : ""}"><i><b style="width:${(p.weight_pct / scale) * 100}%"></b><span class="lim" style="left:${(lim / scale) * 100}%"></span></i>${pct(p.weight_pct, 1, false)}</span></td>
        <td class="${dir(p.pnl_eur)}">${eur(p.pnl_eur, 0, true)}</td>
        <td class="${dir(p.pnl_pct)}">${pct(p.pnl_pct)}</td>
        <td>${scoreChip(i.score)}</td>
        <td class="${p.stop_dist_pct != null && p.stop_dist_pct <= 2 ? "down" : ""}">${p.stop_dist_pct != null ? pct(-p.stop_dist_pct) : "–"}</td>
        <td>${eur(p.risk_eur)}</td></tr>`;
    }).join("");
    return `<table class="pos"><thead><tr><th>${L("th.holding")}</th><th>${L("th.qty")}</th><th>${L("th.price")}</th><th>${L("th.today")}</th><th>${L("th.value")}</th><th>${L("th.weight")}</th>
      <th>${L("th.pnl")}</th><th>${L("th.pnl_pct")}</th><th>${L("th.score")}</th><th title="${esc(L("th.to_stop.title"))}">${L("th.to_stop")}</th><th title="${esc(L("th.risk.title"))}">${L("th.risk")}</th></tr></thead><tbody>${rows}</tbody></table>`;
  }

  function buildDepotChart(d) {
    destroy("depot");
    const el = $("#dchart");
    if (!el || !d.series.length) return;
    const c = palette();
    const chart = LC.createChart(el, baseOptions(c, (p) => eur(p)));
    chart.applyOptions({ rightPriceScale: { scaleMargins: { top: 0.12, bottom: 0.06 } } });
    const v = chart.addSeries(LC.LineSeries, { color: c.accent, lineWidth: 2, title: L("dep.legend.depot"), priceLineVisible: false });
    const b = chart.addSeries(LC.LineSeries, { color: c.ink2, lineWidth: 1, title: S.data.meta.benchmark.name, priceLineVisible: false, crosshairMarkerVisible: false });
    const ctx = { chart, v, b, d };
    charts.depot = ctx;
    setDepotRange(ctx);
    chart.subscribeCrosshairMove((p) => depotLegend(ctx, tkey(p.time)));
  }
  function setDepotRange(ctx) {
    const s = ctx.d.series;
    const last = s[s.length - 1].time;
    const from = rangeStart(last, S.depotRange);
    const win = s.filter((p) => p.time >= from);
    // Beide Linien auf den Depotwert am Anfang des Zeitraums normieren -> ehrlicher Vergleich
    const v0 = win[0].value;
    const bStart = win.find((p) => p.benchmark != null);
    ctx.v.setData(win.map((p) => ({ time: p.time, value: p.value })));
    ctx.b.setData(bStart ? win.filter((p) => p.benchmark != null).map((p) => ({ time: p.time, value: (p.benchmark / bStart.benchmark) * v0 })) : []);
    ctx.win = win;
    ctx.bStart = bStart;
    ctx.chart.timeScale().fitContent();
    depotLegend(ctx, null);
  }
  function depotLegend(ctx, t) {
    const win = ctx.win;
    const p = (t && win.find((x) => x.time === t)) || win[win.length - 1];
    const dv = (p.value / win[0].value - 1) * 100;
    const db = ctx.bStart && p.benchmark != null ? (p.benchmark / ctx.bStart.benchmark - 1) * 100 : null;
    $("#dlg").innerHTML = `<span><b>${day(p.time)}</b></span><span>${L("dep.legend.depot")} <b>${eur(p.value)}</b> <span class="${dir(dv)}">${pct(dv)}</span></span>` +
      (db != null ? `<span>${esc(S.data.meta.benchmark.name)} <span class="${dir(db)}">${pct(db)}</span></span><span>${L("dep.diff")} <b class="${dir(dv - db)}">${pp(dv - db)}</b></span>` : "");
  }

  function inspectorDepot(d) {
    let h = `<section class="sec" id="lamp-detail"><h2>${L("sec.lamps")}</h2>` + d.lamps.map((l) => `
      <div class="hint-group" data-level="${l.level}" data-lamp="${l.key}"><i aria-hidden="true"></i><div>
        <h3>${esc(l.label)}</h3>
        ${l.hints.length ? l.hints.map((x) => `<p>${esc(x.text)}</p>${x.tickers.length ? `<div class="tks">${x.tickers.map((t) => `<button type="button" class="tk-chip" data-sel="${esc(t)}">${esc(t)}</button>`).join("")}</div>` : ""}`).join("")
          : `<p class="muted">${L("lamp.desc." + l.key)} ${L("lamp.calm")}</p>`}
      </div></div>`).join("") + `</section>`;

    const bm = S.data.meta.benchmark;
    const bench = bm.name;
    h += `<section class="sec"><h2>${L("sec.perf")} <span>${L("sec.perf.sub")}</span></h2><table class="perf"><thead><tr><th>${L("perf.period")}</th><th>${L("dep.legend.depot")}</th><th>${esc(bench)}</th><th>${L("dep.diff")}</th></tr></thead><tbody>` +
      d.perf.map((p) => {
        const diff = p.value != null && p.benchmark != null ? p.value - p.benchmark : null;
        return `<tr><td>${esc(p.label)}</td><td class="${dir(p.value)}">${pct(p.value)}</td><td class="${dir(p.benchmark)}">${pct(p.benchmark)}</td><td class="${dir(diff)}">${pp(diff)}</td></tr>`;
      }).join("") + `</tbody></table><p class="facts-note">${esc(L("bm.note." + bm.kind, { b: bm.name }))}</p></section>`;

    const lim = d.limits.sector;
    const scale = Math.max(lim * 1.2, ...d.sectors.map((s) => s.pct));
    h += `<section class="sec"><h2>${L("sec.sectors")} <span>${L("limit", { n: pct(lim, 0, false) })}</span></h2><div class="bars">` + d.sectors.map((s) => {
      const over = s.pct > lim && s.key !== "ETF";
      return `<div class="bar-row"><span title="${esc(s.name)}">${esc(s.name)}</span><span class="track"><b class="${over ? "over" : ""}" style="width:${(s.pct / scale) * 100}%"></b><span class="lim" style="left:${(lim / scale) * 100}%"></span></span><span class="v">${pct(s.pct, 0, false)}</span></div>`;
    }).join("") + `</div></section>`;

    h += `<section class="sec"><h2>${L("sec.risk")}</h2><dl class="facts">
      <dt>${L("r.to_stops")}</dt><dd>${eur(d.total_risk)}</dd><dd class="x">${pct(d.risk_pct, 1, false)}</dd>
      <dt>${L("r.dd")}</dt><dd class="${dir(d.drawdown_pct)}">${pct(d.drawdown_pct)}</dd><dd class="x">${L("limit", { n: pct(d.limits.drawdown, 0, false) })}</dd>
      <dt>${L("r.maxdd")}</dt><dd class="${dir(d.max_drawdown_1y)}">${pct(d.max_drawdown_1y)}</dd><dd class="x"></dd>
      <dt>${L("r.cost")}</dt><dd>${eur(d.total_cost)}</dd><dd class="x"></dd></dl></section>`;
    h += `<div class="disclaimer">${esc(S.data.meta.disclaimer)} ${L("dep.note")}</div>`;
    return h;
  }

  // ------------------------------------------------------------------ Alerts-Schublade
  async function openDrawer() {
    $("#scrim").hidden = false;
    $("#drawer").hidden = false;
    $$("#alert-range button").forEach((b) => b.setAttribute("aria-pressed", String(+b.dataset.days === S.alertDays)));
    $("#drawer-body").innerHTML = `<div class="empty-note">${L("loading")}</div>`;
    $("#drawer-close").focus();
    try {
      const { alerts } = await api(`/api/alerts?days=${S.alertDays}`);
      // Alerts aus Version 0.2.0 gibt es nur in einer Sprache – dann ein kurzer Hinweis darunter
      const old = alerts.some((a) => !a.translated) && S.data.meta.alert_lang !== LANG;
      $("#drawer-body").innerHTML = alerts.length ? alerts.map((a) => `
        <article class="alert" data-sev="${a.severity}"><i class="dot" aria-hidden="true"></i><div>
          <h3><span class="sr">${L("sev." + a.severity)}: </span>${esc(stripIcon(a.title))}</h3>
          <p>${esc(a.message)}</p>
          <div class="meta"><time>${ddhh.format(new Date(a.ts))}</time>${a.ticker ? `<button type="button" class="tk-chip" data-sel="${esc(a.ticker)}">${esc(a.ticker)}</button>` : ""}<span>${L(a.sent ? "alert.sent" : "alert.local")}</span></div>
        </div></article>`).join("") + (old ? `<div class="empty-note">${L("alerts.lang_note", { l: esc(S.data.meta.alert_lang) })}</div>` : "")
        : `<div class="empty-note">${L("alerts.none")}</div>`;
    } catch (e) {
      $("#drawer-body").innerHTML = `<div class="empty-note">${esc(e.message)}</div>`;
    }
  }
  function closeDrawer() { $("#scrim").hidden = true; $("#drawer").hidden = true; }

  // ------------------------------------------------------------------ Import
  const dlg = () => $("#import-dialog");
  function openImport() {
    closeMenu();
    $("#imp-body").innerHTML = `
      <label class="drop" id="drop">
        <strong>${L("imp.drop")}</strong>
        <span>${L("imp.choose")}</span>
        <input type="file" id="imp-file" accept=".csv,.txt,.xls,.xlsx,.html,.htm,.xml,.zip,.portfolio" class="sr">
      </label>
      <ol class="steps"><li>${L("imp.step1")}</li><li>${L("imp.step2")}</li><li>${L("imp.step3")}</li></ol>`;
    $("#imp-foot").innerHTML = `<span class="muted">${L("imp.local")}</span><button type="button" class="btn" data-close>${L("cancel")}</button>`;
    const drop = $("#drop");
    $("#imp-file").addEventListener("change", (e) => e.target.files[0] && uploadImport(e.target.files[0]));
    ["dragenter", "dragover"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.add("over"); }));
    ["dragleave", "drop"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.remove("over"); }));
    drop.addEventListener("drop", (e) => e.dataTransfer.files[0] && uploadImport(e.dataTransfer.files[0]));
    dlg().showModal();
  }
  async function uploadImport(file) {
    $("#imp-body").innerHTML = `<div class="empty-note">${L("imp.reading", { f: esc(file.name) })}</div>`;
    $("#imp-foot").innerHTML = "";
    const fd = new FormData();
    fd.append("file", file);
    let r;
    try { r = await api("/api/import/preview", { method: "POST", body: fd }); } catch (e) { return importError(e); }
    showImport(r);
  }
  function importError(e) {
    $("#imp-body").innerHTML = `<div class="warnbox">${esc(e.message)}</div><button type="button" class="btn" id="imp-again">${L("imp.again")}</button>`;
    $("#imp-foot").innerHTML = "";
    $("#imp-again").addEventListener("click", openImport);
  }
  function showImport(r) { return r.needs_mapping ? showMapping(r) : showPreview(r); }

  /** Spalten einmal zuordnen – die Zuordnung merkt sich PortWatcher je Dateiaufbau. */
  function showMapping(r, problem) {
    const opts = (sel) => `<option value="">${L("map.none")}</option>` +
      r.columns.map((c) => `<option value="${esc(c)}"${c === sel ? " selected" : ""}>${esc(c)}</option>`).join("");
    $("#imp-body").innerHTML =
      `<div class="warnbox">${esc(problem || r.message)}</div>
      <p class="muted">${L("map.intro")}</p>
      <div class="map-grid">${r.fields.map((f) => `<label for="map-${f}">${L("map." + f)}${["quantity"].includes(f) ? " *" : ""}</label>
        <select id="map-${f}" data-map="${f}">${opts(r.mapping[f])}</select>`).join("")}</div>
      <p class="muted small">${L("map.required")}</p>
      <div class="table-scroll"><table class="imp sample"><thead><tr>${r.columns.map((c) => `<th>${esc(c)}</th>`).join("")}</tr></thead>
      <tbody>${r.sample.map((row) => `<tr>${row.map((v) => `<td>${esc(v === "nan" ? "" : v)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
    $("#imp-foot").innerHTML = `<span class="muted">${esc(r.filename)}</span>
      <div class="btn-row"><button type="button" class="btn" data-close>${L("cancel")}</button><button type="button" class="btn primary" id="map-apply">${L("map.apply")}</button></div>`;
    $("#map-apply").addEventListener("click", (e) => busy(e.currentTarget, async () => {
      const mapping = {};
      $$("#imp-body select[data-map]").forEach((sel) => { if (sel.value) mapping[sel.dataset.map] = sel.value; });
      if (!mapping.quantity || !(mapping.isin || mapping.ticker)) { showMapping({ ...r, mapping }, L("map.required")); return; }
      let res;
      try { res = await post("/api/import/mapping", { upload_id: r.upload_id, mapping }); } catch (err) { return importError(err); }
      if (res.needs_mapping) { showMapping({ ...res, mapping }, L("map.required")); return; }
      S.importMapping = mapping;
      showPreview(res);
    }));
  }

  function showPreview(r) {
    const missing = r.positions.filter((p) => !p.ticker).length;
    const kind = `${L("imp.kind." + r.kind)}${r.broker ? " · " + esc(r.broker) : ""}`;
    $("#imp-body").innerHTML =
      `<div class="imp-head"><span class="chip">${kind}</span>
        <label class="imp-depot"><span>${L("imp.depot")}</span><input id="imp-depot" maxlength="40" list="imp-depots" value="${esc(r.depot)}" required></label>
        <datalist id="imp-depots">${r.depots.map((d) => `<option value="${esc(d.name)}">`).join("")}</datalist></div>
      <p class="muted small" id="imp-replaces"></p>` +
      r.warnings.map((w) => `<div class="warnbox">${esc(w)}</div>`).join("") +
      (missing ? `<div class="warnbox">${L("imp.missing", { n: missing })}</div>` : "") +
      `<div class="table-scroll"><table class="imp"><thead><tr><th>${L("imp.th.holding")}</th><th>${L("imp.th.isin")}</th><th class="r">${L("imp.th.qty")}</th><th class="r">${L("imp.th.cost")}</th><th>${L("imp.th.symbol")}</th></tr></thead><tbody>` +
      r.positions.map((p, i) => `<tr><td>${esc(p.name)}</td><td class="muted">${esc(p.isin || "–")}</td><td class="r">${num(p.quantity, Number.isInteger(p.quantity) ? 0 : 3)}</td>
        <td class="r">${p.cost_price == null ? "–" : price(p.cost_price) + " " + esc(p.cost_currency)}</td>
        <td><input data-key="${esc(p.key)}" value="${esc(p.ticker)}" list="cand${i}" class="${p.ticker ? "" : "missing"}" aria-label="${L("imp.symbol_for", { n: esc(p.name) })}">
        <datalist id="cand${i}">${p.candidates.map((c) => `<option value="${esc(c.symbol)}">${esc(exchange(c.exchange))}</option>`).join("")}</datalist></td></tr>`).join("") +
      `</tbody></table></div>`;
    const replaces = () => {
      const name = $("#imp-depot").value.trim().toLowerCase();
      const hit = r.depots.find((d) => d.name.toLowerCase() === name);
      $("#imp-replaces").textContent = hit ? L("imp.replaces", { d: hit.name }) : L("imp.new_depot");
    };
    $("#imp-depot").addEventListener("input", replaces);
    replaces();
    const skipped = !r.skipped_rows || r.kind !== "holdings" ? "" : r.skipped_rows === 1 ? L("imp.skipped1") : L("imp.skipped", { n: r.skipped_rows });
    $("#imp-foot").innerHTML = `<span class="muted">${L("imp.found", { n: r.positions.length })}${skipped}</span>
      <div class="btn-row"><button type="button" class="btn" data-close>${L("cancel")}</button><button type="button" class="btn primary" id="imp-commit">${L("imp.apply")}</button></div>`;
    $$("#imp-body input[data-key]").forEach((inp) => inp.addEventListener("input", () => inp.classList.toggle("missing", !inp.value.trim())));
    $("#imp-commit").addEventListener("click", (e) => busy(e.currentTarget, async () => {
      const tickers = {};
      $$("#imp-body input[data-key]").forEach((inp) => { tickers[inp.dataset.key] = inp.value.trim().toUpperCase(); });
      const depot = $("#imp-depot").value.trim() || r.depot;
      const res = await post("/api/import/commit", { upload_id: r.upload_id, tickers, depot, mapping: S.importMapping || null });
      S.importMapping = null;
      dlg().close();
      toast(L("imp.done", { n: res.count, d: res.depot }) + (res.unresolved.length ? L("imp.done_skipped", { l: res.unresolved.join(", ") }) : ""));
      await loadState(true);
      go("depot");
    }));
  }

  // ------------------------------------------------------------------ Einstellungen
  const setDlg = () => $("#settings-dialog");
  async function openSettings() {
    closeMenu();
    $("#set-body").innerHTML = `<div class="empty-note">${L("loading")}</div>`;
    $("#set-foot").innerHTML = "";
    if (!setDlg().open) setDlg().showModal();
    try {
      const [st, dp] = await Promise.all([settingsData(true), api("/api/depots")]);
      renderSettings(st, dp.depots);
    } catch (e) {
      $("#set-body").innerHTML = `<div class="warnbox">${esc(e.message)}</div>`;
    }
  }
  function tgSection(st) {
    const tg = st.telegram;
    if (tg.from_env) return `<div class="tg-state on"><i class="dot"></i>${L("set.tg.on_env")}</div>`;
    if (tg.configured) {
      return `<div class="tg-state on"><i class="dot"></i>${esc(L("set.tg.on", { bot: tg.bot || "bot", chat: tg.chat || "" }))}</div>
        <div class="inline-btns"><button type="button" class="btn" id="tg-test">${L("set.tg.test")}</button><button type="button" class="btn quiet danger" id="tg-off">${L("set.tg.disconnect")}</button></div>`;
    }
    let h = `<div class="tg-state"><i class="dot"></i>${L("set.tg.off")}</div><ol class="steps">
      <li>${L("set.tg.step1")}<div class="tg-row"><input id="tg-token" autocomplete="off" spellcheck="false" placeholder="123456789:ABC…" aria-label="${esc(L("set.tg.token"))}" value="">
        <button type="button" class="btn" id="tg-save">${L("set.tg.token_save")}</button></div></li>`;
    if (tg.has_token) {
      h += `<li>${esc(L("set.tg.step2", { bot: tg.bot || "bot" }))}<div class="tg-row"><button type="button" class="btn primary" id="tg-find">${L("set.tg.find")}</button></div><div id="tg-chats"></div></li>`;
    }
    return h + `</ol>`;
  }
  function renderSettings(st, depots) {
    const th = st.thresholds, lim = st.limits;
    const num_ = (k) => `<label for="th-${k}">${L("set.th." + k)}</label><input type="number" id="th-${k}" data-th="${k}" step="0.1" min="${lim[k][0]}" max="${lim[k][1]}" value="${th[k]}">`;
    const dl = depots.length ? `<ul class="depot-list">${depots.map((d) => `<li><div><div class="n">${esc(d.name)}</div>
        <div class="s">${L("set.depots.count", { n: d.count })}${d.imported_at ? " · " + L("set.depots.imported", { d: day(d.imported_at) }) : ""}${d.broker && d.broker !== d.name ? " · " + esc(d.broker) : ""}</div></div>
        <button type="button" class="btn quiet danger" data-depot-del="${esc(d.id)}" data-name="${esc(d.name)}">${L("set.depots.delete")}</button></li>`).join("")}</ul>`
      : `<p>${L("set.depots.none")}</p>`;
    $("#set-body").innerHTML = `
      <section class="set-sec"><h3>${L("set.tg")}</h3><div id="tg-box">${tgSection(st)}</div></section>
      <section class="set-sec"><h3>${L("set.alerts")}</h3><div class="form-grid">
        <label for="set-lang">${L("set.alert_lang")}</label>
        <select id="set-lang" ${st.alert_lang_locked ? "disabled" : ""}><option value="de" lang="de"${st.alert_lang === "de" ? " selected" : ""}>Deutsch</option><option value="en" lang="en"${st.alert_lang === "en" ? " selected" : ""}>English</option></select>
        ${st.alert_lang_locked ? `<span></span><span class="muted small">${L("set.alert_lang_locked")}</span>` : ""}
        <label for="set-interval">${L("set.interval")}</label><input type="number" id="set-interval" min="5" max="240" step="1" value="${st.check_interval}">
        <label for="set-time">${L("set.report_time")}</label><input type="time" id="set-time" value="${esc(st.report_time)}">
        <label class="check"><input type="checkbox" id="set-report"${st.daily_report ? " checked" : ""}> ${L("set.daily_report")}</label>
      </div></section>
      <section class="set-sec"><h3>${L("set.thresholds")}</h3><div class="form-grid">${Object.keys(th).map(num_).join("")}</div></section>
      <section class="set-sec"><h3>${L("set.bench")}</h3><div class="form-grid"><label for="set-bench">${L("dep.vs.label")}</label>
        <select id="set-bench">${benchOptions(st, st.benchmark).replace('<option value="custom-new">' + esc(L("bm.custom.other")) + "</option>", "")}</select></div>
        <p class="small" style="margin-top:8px">${esc(L("bm.note." + st.benchmark.kind, { b: st.benchmark.name }))}</p></section>
      <section class="set-sec"><h3>${L("set.depots")}</h3>${dl}
        <div class="inline-btns"><button type="button" class="btn" data-act="import">${L("set.depots.import")}</button><button type="button" class="btn" data-pos-add>${L("pos.add")}</button></div></section>
      <section class="set-sec"><h3>${L("set.where")}</h3><p>${L("set.where.text", { data: `<span class="path">${esc(st.paths.data)}</span>` })}</p>
        ${st.data_source === "demo" ? `<p>${L("set.demo")}</p>` : ""}</section>`;
    $("#set-foot").innerHTML = `<span class="muted small">PortWatcher ${esc(S.data?.meta?.version || "")}</span>
      <div class="btn-row"><button type="button" class="btn" data-close>${L("cancel")}</button><button type="button" class="btn primary" id="set-save">${L("set.save")}</button></div>`;
    wireTelegram(st);
    $("#set-save").addEventListener("click", (e) => busy(e.currentTarget, async () => {
      // Nur Geändertes speichern – was unverändert bleibt, darf weiter aus config.yaml kommen
      const body = {};
      const interval = +$("#set-interval").value, time = $("#set-time").value, rep = $("#set-report").checked;
      if (interval !== st.check_interval) body.check_interval = interval;
      if (time && time !== st.report_time) body.report_time = time;
      if (rep !== st.daily_report) body.daily_report = rep;
      if (!st.alert_lang_locked && $("#set-lang").value !== st.alert_lang) body.alert_lang = $("#set-lang").value;
      $$("#set-body [data-th]").forEach((inp) => {
        if (+inp.value !== st.thresholds[inp.dataset.th]) (body.thresholds ||= {})[inp.dataset.th] = +inp.value;
      });
      const bsel = $("#set-bench").value;
      if (bsel !== st.benchmark.key && bsel !== "custom") body.benchmark = { key: bsel };
      const res = await post("/api/settings", body);
      S.settings = { ...res, _lang: LANG };
      setDlg().close();
      toast(L("set.saved"));
      await loadState(true);
    }));
  }
  function wireTelegram(st) {
    const rerender = (s2) => { S.settings = { ...s2, _lang: LANG }; $("#tg-box").innerHTML = tgSection(s2); wireTelegram(s2); };
    $("#tg-save")?.addEventListener("click", (e) => busy(e.currentTarget, async () => {
      try { rerender(await post("/api/telegram/token", { token: $("#tg-token").value.trim() })); } catch (err) { toast(err.message, true); }
    }));
    $("#tg-find")?.addEventListener("click", (e) => busy(e.currentTarget, async () => {
      let r;
      try { r = await post("/api/telegram/find-chat"); } catch (err) { toast(err.message, true); return; }
      if (r.settings.telegram.configured) { rerender(r.settings); toast(L("set.tg.chat_saved")); return; }
      $("#tg-chats").innerHTML = !r.chats.length ? `<p class="small">${L("set.tg.none")}</p>`
        : `<p class="small">${L("set.tg.pick")}</p><div class="tg-row">${r.chats.map((c) => `<button type="button" class="btn" data-chat="${esc(c.id)}">${esc(c.name || c.id)}</button>`).join("")}</div>`;
      $$("#tg-chats [data-chat]").forEach((b) => b.addEventListener("click", () => busy(b, async () => {
        rerender(await post("/api/telegram/chat", { chat_id: b.dataset.chat }));
        toast(L("set.tg.chat_saved"));
      })));
    }));
    $("#tg-test")?.addEventListener("click", (e) => action("telegram", e.currentTarget));
    $("#tg-off")?.addEventListener("click", (e) => busy(e.currentTarget, async () => {
      rerender(await api("/api/telegram", { method: "DELETE" }));
    }));
  }
  document.addEventListener("click", async (e) => {
    const b = e.target.closest("[data-depot-del]");
    if (!b) return;
    await busy(b, async () => {
      const r = await api(`/api/depots/${encodeURIComponent(b.dataset.depotDel)}`, { method: "DELETE" });
      toast(L("set.depots.deleted", { d: b.dataset.name }));
      renderSettings(await settingsData(true), r.depots);
      await loadState(true);
    });
  });

  // ------------------------------------------------------------------ Positionen von Hand
  const posDlg = () => $("#pos-dialog");
  async function openPosition(opts = {}) {
    closeMenu();
    let pos = null;
    if (opts.ticker) {
      try { pos = (await api("/api/positions")).positions.find((p) => p.ticker === opts.ticker) || null; } catch { pos = null; }
    }
    const tk = pos?.ticker || opts.ticker || "";
    const ccy = pos?.cost_currency || opts.currency || "";
    $("#pos-title").textContent = L(pos ? "pos.edit_title" : "pos.add_title");
    $("#pos-body").innerHTML = `<div class="form-grid stack">
        <label for="pos-tk">${L("pos.symbol")}</label><input id="pos-tk" required maxlength="20" spellcheck="false" autocomplete="off" placeholder="${esc(L("pos.symbol.ph"))}" value="${esc(tk)}" ${tk ? "readonly" : ""} style="text-transform:uppercase">
        <label for="pos-qty">${L("pos.qty")}</label><input id="pos-qty" type="number" required min="0" step="any" value="${pos ? pos.quantity : ""}">
        <label for="pos-cost">${L("pos.cost")}</label><input id="pos-cost" type="number" min="0" step="any" value="${pos?.cost_price ?? ""}">
        <label for="pos-ccy">${L("pos.ccy")}</label><input id="pos-ccy" maxlength="3" spellcheck="false" placeholder="EUR" value="${esc(ccy)}" style="text-transform:uppercase">
        <label for="pos-name">${L("pos.name")}</label><input id="pos-name" maxlength="80" value="${esc(pos?.name || "")}">
      </div><p class="muted small" style="margin-top:12px">${L("pos.note")}</p>`;
    $("#pos-foot").innerHTML = `${pos ? `<button type="button" class="btn quiet danger" id="pos-del">${L("pos.delete")}</button>` : "<span></span>"}
      <div class="btn-row"><button type="button" class="btn" data-close>${L("cancel")}</button><button type="submit" class="btn primary" id="pos-save">${L("pos.save")}</button></div>`;
    $("#pos-form").onsubmit = (e) => {
      e.preventDefault();
      busy($("#pos-save"), async () => {
        const body = { ticker: $("#pos-tk").value.trim().toUpperCase(), quantity: +$("#pos-qty").value,
          cost_price: $("#pos-cost").value === "" ? null : +$("#pos-cost").value,
          cost_currency: $("#pos-ccy").value.trim().toUpperCase() || null, name: $("#pos-name").value.trim() || null };
        try {
          const r = pos ? await api(`/api/positions/${pos.id}`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
            : await post("/api/positions", body);
          posDlg().close();
          toast(L("pos.saved", { t: r.position.ticker }));
          await loadState(true);
        } catch (err) { toast(err.message, true); }
      });
    };
    $("#pos-del")?.addEventListener("click", (e) => busy(e.currentTarget, async () => {
      await api(`/api/positions/${pos.id}`, { method: "DELETE" });
      posDlg().close();
      toast(L("pos.deleted", { t: pos.ticker }));
      await loadState(true);
    }));
    if (setDlg().open) setDlg().close();
    posDlg().showModal();
    (tk ? $("#pos-qty") : $("#pos-tk")).focus();
  }
  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-pos-add], [data-pos-edit]");
    if (!b) return;
    openPosition(b.dataset.posEdit ? { ticker: b.dataset.posEdit, currency: b.dataset.ccy } : {});
  });

  // ------------------------------------------------------------------ Menü & Aktionen
  function closeMenu() { $("#menu").hidden = true; $("#btn-menu").setAttribute("aria-expanded", "false"); }
  async function action(act, btn) {
    closeMenu();
    if (act === "import") { if (setDlg().open) setDlg().close(); return openImport(); }
    if (act === "settings") return openSettings();
    if (act === "quit") {
      await post("/api/app/quit");
      document.body.innerHTML = `<div class="stage-empty" style="height:100vh"><h2>${L("app.stopped")}</h2><p>${L("app.stopped.text")}</p></div>`;
      return;
    }
    if (act === "check") {
      return busy(btn, async () => {
        toast(L("act.checking"));
        const r = await post("/api/check");
        toast(r.new ? L(r.telegram ? "act.new_tg" : "act.new_local", { n: r.new }) : L("act.none"));
        await loadState(true);
      });
    }
    if (act === "report") {
      return busy(btn, async () => {
        const r = await post("/api/report");
        toast(L(r.telegram ? "act.report_sent" : "act.report_local"));
      });
    }
    if (act === "telegram") {
      return busy(btn, async () => {
        const r = await post("/api/telegram/test");
        toast(L(!r.configured ? "act.tg_off" : r.ok ? "act.tg_ok" : "act.tg_fail"), !r.ok);
      });
    }
  }

  // ------------------------------------------------------------------ Darstellung
  function themeChoice() { try { return localStorage.getItem("pw-theme") || "system"; } catch { return "system"; } }
  function setTheme(t) {
    try { if (t === "system") localStorage.removeItem("pw-theme"); else localStorage.setItem("pw-theme", t); } catch { /* egal */ }
    if (t === "system") delete document.documentElement.dataset.theme; else document.documentElement.dataset.theme = t;
    markTheme();
    rebuildCharts();
  }
  function markTheme() { const t = themeChoice(); $$("#theme-seg button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.theme === t))); }
  function rebuildCharts() {
    if (S.sel === "depot") renderDepot();
    else if (S.detail) renderInstrument(S.detail);
  }
  window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => { if (themeChoice() === "system") rebuildCharts(); });

  // ------------------------------------------------------------------ Sprache umschalten
  /** Feste Texte in index.html: data-i18n (Text), data-i18n-html, data-i18n-attr="title:key;aria-label:key". */
  function applyStatic() {
    document.documentElement.lang = LANG;
    $$("[data-i18n]").forEach((el) => { el.textContent = L(el.dataset.i18n); });
    $$("[data-i18n-html]").forEach((el) => { el.innerHTML = L(el.dataset.i18nHtml); });
    $$("[data-i18n-attr]").forEach((el) => {
      el.dataset.i18nAttr.split(";").forEach((pair) => { const [a, k] = pair.split(":"); el.setAttribute(a.trim(), L(k.trim())); });
    });
    $$("#lang-seg button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.lang === LANG)));
  }
  async function setLang(l) {
    if (!LANGS.includes(l) || l === LANG) { applyStatic(); return; }
    LANG = l;
    keep.set("pw-lang", l);
    setLocale();
    applyStatic();
    $$("dialog[open]").forEach((dd) => dd.close());
    await loadState(true);
    if (!$("#drawer").hidden) openDrawer();
  }

  // ------------------------------------------------------------------ Ereignisse
  document.addEventListener("click", async (e) => {
    const t = e.target.closest("button, [data-sel], tr[data-sel]");
    const menu = $("#menu");
    if (!menu.hidden && !e.target.closest("#menu, #btn-menu")) closeMenu();
    if (!t) return;
    if (t.matches("[data-close]")) { t.closest("dialog")?.close(); return; }
    if (t.dataset.sel) { closeDrawer(); go(t.dataset.sel); return; }
    if (t.dataset.act) { action(t.dataset.act, t); return; }
    if (t.matches("[data-back]")) { location.hash = ""; return; }
    if (t.dataset.lamp && t.classList.contains("lamp")) {
      go("depot");
      requestAnimationFrame(() => {
        const g = $(`.hint-group[data-lamp="${t.dataset.lamp}"]`);
        if (g) { g.scrollIntoView({ block: "nearest" }); g.classList.remove("flash"); void g.offsetWidth; g.classList.add("flash"); }
      });
      return;
    }
    if (t.dataset.range) {
      S.range = t.dataset.range; keep.set("pw-range", S.range);
      $$("#range button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.range === S.range)));
      if (charts.price) applyRange(charts.price);
      return;
    }
    if (t.dataset.drange) {
      S.depotRange = t.dataset.drange; keep.set("pw-drange", S.depotRange);
      $$("#drange button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.drange === S.depotRange)));
      if (charts.depot) setDepotRange(charts.depot);
      return;
    }
    if (t.dataset.ovl) {
      const id = t.dataset.ovl;
      if (S.overlays.has(id)) S.overlays.delete(id); else S.overlays.add(id);
      keep.set("pw-ovl", [...S.overlays]);
      t.setAttribute("aria-pressed", String(S.overlays.has(id)));
      if (charts.price) applyOverlays(charts.price);
      return;
    }
    if (t.dataset.theme) { setTheme(t.dataset.theme); return; }
    if (t.dataset.lang) { setLang(t.dataset.lang); return; }
    if (t.dataset.days) {
      S.alertDays = +t.dataset.days; keep.set("pw-adays", S.alertDays);
      openDrawer();
      return;
    }
    if (t.dataset.watchAdd) {
      busy(t, async () => {
        await post("/api/watchlist", { ticker: t.dataset.watchAdd });
        toast(L("act.watch_added", { t: t.dataset.watchAdd }));
        S.query = ""; $("#search").value = "";
        await loadState(true);
      });
      return;
    }
    if (t.dataset.watchRemove) {
      busy(t, async () => {
        await api("/api/watchlist/" + encodeURIComponent(t.dataset.watchRemove), { method: "DELETE" });
        toast(L("act.watch_removed", { t: t.dataset.watchRemove }));
        await loadState(true);
        go("depot");
      });
      return;
    }
    if (t.id === "btn-refresh") {
      busy(t, async () => { await post("/api/refresh"); await loadState(true); toast(L("act.refreshed")); });
      return;
    }
    if (t.id === "btn-alerts") { openDrawer(); return; }
    if (t.id === "drawer-close") { closeDrawer(); return; }
    if (t.id === "btn-menu") {
      const open = menu.hidden;
      menu.hidden = !open;
      t.setAttribute("aria-expanded", String(open));
      if (open) { markTheme(); menu.querySelector("button").focus(); }
    }
  });
  $("#scrim").addEventListener("click", closeDrawer);
  document.addEventListener("keydown", (e) => {
    if (e.target.closest("tr[data-sel]") && e.key === "Enter") { go(e.target.closest("tr").dataset.sel); return; }
    const typing = /INPUT|TEXTAREA|SELECT/.test(e.target.tagName) && e.target.id !== "search";
    if (e.key === "Escape") { closeDrawer(); closeMenu(); return; }
    if (typing || dlg().open) return;
    if (e.key === "/" && e.target.id !== "search") { e.preventDefault(); $("#search").focus(); return; }
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      if (e.target.id !== "search" && e.target.closest(".stage, .inspector")) return;
      const rows = $$("#list .row");
      if (!rows.length) return;
      e.preventDefault();
      let i = rows.findIndex((r) => r.dataset.sel === S.sel);
      i = e.key === "ArrowDown" ? Math.min(rows.length - 1, i + 1) : Math.max(0, i - 1);
      go(rows[i].dataset.sel);
    }
  });
  $("#search").addEventListener("input", (e) => { S.query = e.target.value; renderList(); markSelection(); });
  $("#search").addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      const first = $("#list .row:not(.total)");
      if (first) go(first.dataset.sel);
    } else if (e.key === "Escape") { e.target.value = ""; S.query = ""; renderList(); markSelection(); e.target.blur(); }
  });
  $("#sort").value = S.sort;
  $("#sort").addEventListener("change", (e) => { S.sort = e.target.value; keep.set("pw-sort", S.sort); renderList(); markSelection(); });
  window.addEventListener("hashchange", route);

  // ------------------------------------------------------------------ Start
  applyStatic();
  const start = () => { loadState(); setInterval(() => { if (!document.hidden) loadState(); }, 60000); };
  (document.fonts && document.fonts.ready ? document.fonts.ready : Promise.resolve()).then(start, start);
})();
