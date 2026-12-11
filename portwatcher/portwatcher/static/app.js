/* PortWatcher – Cockpit-UI (ohne Build-Schritt). Daten kommen von /api/*. */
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

  // ------------------------------------------------------------------ Zahlen & Daten (deutsch)
  const NF = {};
  const nf = (d) => NF[d] || (NF[d] = new Intl.NumberFormat("de-DE", { minimumFractionDigits: d, maximumFractionDigits: d }));
  function num(x, d = 2, sign = false) {
    if (x === null || x === undefined || Number.isNaN(x)) return "–";
    const s = nf(d).format(Math.abs(x));
    if (Math.abs(x) < 0.5 * 10 ** -d) return s;
    return (x < 0 ? "−" : sign ? "+" : "") + s;
  }
  const pct = (x, d = 1, sign = true) => (x == null ? "–" : num(x, d, sign) + " %");
  const eur = (x, d = 0, sign = false) => (x == null ? "–" : num(x, d, sign) + " €");
  const pdec = (p) => (p == null ? 2 : Math.abs(p) < 1 ? 4 : Math.abs(p) >= 10000 ? 0 : 2);
  const price = (p) => num(p, pdec(p));
  const dir = (x) => (x > 0 ? "up" : x < 0 ? "down" : "");
  const arrow = (x) => (x > 0 ? "↑" : x < 0 ? "↓" : "");
  const day = (s) => { if (!s) return "–"; const [y, m, d] = s.slice(0, 10).split("-"); return `${d}.${m}.${y}`; };
  const hhmm = new Intl.DateTimeFormat("de-DE", { hour: "2-digit", minute: "2-digit" });
  const ddhh = new Intl.DateTimeFormat("de-DE", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
  const isoDay = (d) => d.toISOString().slice(0, 10);
  // Zeitstempel aus dem Chart (String, BusinessDay oder Unix) -> "YYYY-MM-DD"
  const tkey = (t) => (t == null ? null : typeof t === "string" ? t : typeof t === "number" ? isoDay(new Date(t * 1000))
    : `${t.year}-${String(t.month).padStart(2, "0")}-${String(t.day).padStart(2, "0")}`);
  const EXCHANGES = { NMS: "NASDAQ", NGM: "NASDAQ", NCM: "NASDAQ", NYQ: "NYSE", ASE: "NYSE American", GER: "Xetra", FRA: "Frankfurt",
    VIE: "Wiener Börse", AMS: "Euronext Amsterdam", PAR: "Euronext Paris", MIL: "Borsa Italiana", LSE: "London", EBS: "SIX Swiss" };
  const ROLE = { portfolio: "Im Depot", watchlist: "Watchlist", both: "Depot und Watchlist" };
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
    try { r = await fetch(path, opts); } catch { throw new Error("PortWatcher ist nicht erreichbar. Läuft der Dienst noch?"); }
    let body = null;
    try { body = await r.json(); } catch { /* kein JSON */ }
    if (!r.ok) {
      const det = body && body.detail;
      throw new Error(typeof det === "string" ? det : `Anfrage fehlgeschlagen (${r.status}).`);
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
      const p1 = (d.perf.find((p) => p.label === "1J") || {});
      $("#kpis").innerHTML =
        k("Depotwert", eur(d.total_value)) +
        k("Heute", `<span class="${dir(d.day_change)}">${eur(d.day_change, 0, true)}</span>`, `<span class="${dir(d.day_pct)}">${pct(d.day_pct)}</span>`) +
        k("Seit Einstand", `<span class="${dir(d.pnl)}">${eur(d.pnl, 0, true)}</span>`, `<span class="${dir(d.pnl_pct)}">${pct(d.pnl_pct)}</span>`, "opt2") +
        k("1 Jahr", `<span class="${dir(p1.value)}">${pct(p1.value)}</span>`, p1.benchmark != null ? `${esc(meta.benchmark)} ${pct(p1.benchmark)}` : "", "opt") +
        k("Risiko bis Stops", eur(d.total_risk), d.risk_pct != null ? pct(d.risk_pct, 1, false) : "", "opt");
      $("#lamps").hidden = false;
      $("#lamps").innerHTML = d.lamps.map((l) => {
        const tip = l.hints.length ? l.hints.map((h) => h.text + (h.tickers.length ? " " + h.tickers.join(", ") : "")).join("\n") : "Keine Auffälligkeiten";
        const state = { ok: "ruhig", info: "Hinweis", warn: "Warnung" }[l.level];
        return `<button type="button" class="lamp" data-lamp="${l.key}" data-level="${l.level}" title="${esc(tip)}" aria-label="${esc(l.label)}: ${state}"><i></i><span>${esc(l.label)}</span></button>`;
      }).join("");
    } else {
      $("#kpis").innerHTML = `<div class="kpi-empty">Noch kein Depot. <button type="button" data-act="import">Depotbestand importieren</button></div>`;
      $("#lamps").hidden = true;
    }
    const when = meta.last_fetch ? hhmm.format(new Date(meta.last_fetch)) : null;
    $("#status").innerHTML =
      (meta.data_source === "demo" ? `<span class="chip demo" title="Synthetische Kurse. Für echte Kurse in .env PORTWATCHER_DATA_SOURCE=yfinance setzen.">Demo-Daten</span>` : "") +
      (when ? `<span class="when">Stand ${when}</span>` : "");
    const n = S.data.alerts_24h;
    $("#alert-count").hidden = !n;
    $("#alert-count").textContent = n > 99 ? "99+" : n;
    $("#tg-state").textContent = meta.telegram ? "eingerichtet" : "nicht eingerichtet";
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
  const scoreChip = (s) => (s ? `<span class="score" data-s="${s}" title="Score ${s} von 5">${s}</span>` : "");

  function sorted(arr, group) {
    const by = {
      weight: (a, b) => (b.position?.weight_pct ?? -1) - (a.position?.weight_pct ?? -1) || (b.score || 0) - (a.score || 0),
      score: (a, b) => (b.score || 0) - (a.score || 0) || a.ticker.localeCompare(b.ticker),
      move: (a, b) => Math.abs(b.day_pct || 0) - Math.abs(a.day_pct || 0),
      name: (a, b) => (a.name || a.ticker).localeCompare(b.name || b.ticker, "de"),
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
      <span class="ch ${dir(it.day_pct)}">${nodata ? `<span class="muted">keine Daten</span>` : pct(it.day_pct)}</span>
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
        <span class="tk">Depot gesamt</span>
        <span class="nm">${depot ? `${port.length} Positionen` : "Noch nicht importiert"}</span>
        <span class="px">${depot ? eur(depot.total_value) : ""}</span>
        <span class="ch ${depot ? dir(depot.day_pct) : ""}">${depot ? pct(depot.day_pct) : ""}</span>
        <span class="sc"></span></button>`;
    }
    const up = S.query.trim().toUpperCase();
    const offer = up && TICKER_RE.test(up) && !instruments.some((i) => i.ticker === up);
    if (offer) {
      html += `<button type="button" class="row action" role="option" data-sel="${esc(up)}" aria-selected="false">
        <span class="tk">${esc(up)} öffnen</span><span class="nm">Chart ansehen und vormerken</span>
        <span class="sp"></span><span class="px"></span><span class="ch"></span><span class="sc"></span></button>`;
    }
    const loading = meta.warming && !instruments.some((i) => i.has_data);
    if (port.length) html += `<div class="group-head">Depot <span>${port.length}</span></div>` + port.map(rowHtml).join("");
    if (watch.length) html += `<div class="group-head">Watchlist <span>${watch.length}</span></div>` + watch.map(rowHtml).join("");
    if (loading) html += `<div class="empty-note">Kurse werden geladen …</div>` + `<div class="skeleton"></div>`.repeat(5);
    else if (!port.length && !watch.length && !offer) {
      html += q ? `<div class="empty-note">Kein Wert passt zu „${esc(S.query)}“. Gib ein Symbol ein, z.B. MSFT oder SAP.DE.</div>`
        : `<div class="empty-note">Noch nichts zu beobachten. Gib oben ein Symbol ein oder importiere deinen Depotbestand.</div>`;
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
      timeScale: { borderVisible: false, rightOffset: 6, minBarSpacing: 1.2 },
      crosshair: {
        mode: LC.CrosshairMode.Normal,
        vertLine: { color: c.muted, width: 1, style: LC.LineStyle.Solid, labelBackgroundColor: c.ink2 },
        horzLine: { color: c.muted, width: 1, style: LC.LineStyle.Solid, labelBackgroundColor: c.ink2 },
      },
      localization: { locale: "de-DE", dateFormat: "dd.MM.yyyy", priceFormatter: formatter || ((p) => num(p, pdec(p))) },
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
      $("#stage").innerHTML = `<div class="stage-empty"><p>Lade ${esc(t)} …</p></div>`;
      $("#inspector").innerHTML = "";
    }
    let d;
    try { d = await api("/api/instrument/" + encodeURIComponent(t)); } catch (e) {
      if (req !== S.req) return;
      destroy("price");
      $("#stage").innerHTML = `<div class="stage-empty"><h2>${esc(t)} nicht gefunden</h2><p>${esc(e.message)}</p>
        <button type="button" class="btn" data-sel="depot">Zum Depot</button></div>`;
      return;
    }
    if (req !== S.req) return;
    S.detail = d;
    renderInstrument(d);
  }

  const OVL = [
    ["sma20", "SMA 20", (c) => `<line x1="0" y1="4" x2="18" y2="4" stroke="${c.ink2}" stroke-width="1.2"/>`],
    ["ema20", "EMA 20", (c) => `<line x1="0" y1="4" x2="18" y2="4" stroke="${c.ink2}" stroke-width="1.2" stroke-dasharray="3 2"/>`],
    ["sma50", "SMA 50", (c) => `<line x1="0" y1="4" x2="18" y2="4" stroke="${c.accent}" stroke-width="2.2"/>`],
    ["sma200", "SMA 200", (c) => `<line x1="0" y1="4" x2="18" y2="4" stroke="${c.ink}" stroke-width="2.2"/>`],
    ["bollinger", "Bollinger", (c) => `<line x1="0" y1="1.5" x2="18" y2="1.5" stroke="${c.muted}" stroke-dasharray="1 2"/><line x1="0" y1="6.5" x2="18" y2="6.5" stroke="${c.muted}" stroke-dasharray="1 2"/>`],
    ["levels", "Unterstützung/Widerstand", (c) => `<line x1="0" y1="4" x2="18" y2="4" stroke="${c.muted}" stroke-dasharray="4 3"/>`],
    ["signals", "Signale", (c) => `<path d="M3 7 6 2 9 7Z" fill="${c.up}"/><path d="M11 1h6l-3 5Z" fill="${c.down}"/>`],
  ];

  function renderInstrument(d) {
    const prev = charts.price;
    const keepRange = prev && prev.d.ticker === d.ticker ? prev.chart.timeScale().getVisibleLogicalRange() : null;
    const c = palette();
    const role = d.tracked ? ROLE[d.role] : "Nicht beobachtet";
    const ex = EXCHANGES[d.exchange] || d.exchange || "";
    $("#stage").innerHTML = `
      <section class="stage-head">
        <div class="title">
          <button type="button" class="btn quiet back" data-back>‹ Übersicht</button>
          <h1>${esc(d.name)}</h1>
          <div class="sub"><b>${esc(d.ticker)}</b>${ex ? `<span>${esc(ex)}</span>` : ""}<span>${esc(d.currency || "")}</span>${d.sector ? `<span>${esc(d.sector)}</span>` : ""}<span class="tag">${role}</span></div>
        </div>
        <div class="quote">
          <div class="px">${price(d.last)}<small>${esc(d.currency || "")}</small></div>
          <div class="chg ${dir(d.day_pct)}">${arrow(d.day_pct)} ${num(d.day_abs, pdec(d.last), true)} (${pct(d.day_pct)})<span class="asof">Stand ${day(d.date)}</span></div>
        </div>
        <div class="controls">
          <div class="seg" id="range" role="group" aria-label="Zeitraum">${["3M", "6M", "1J", "2J", "Max"].map((r) => `<button type="button" data-range="${r}" aria-pressed="${S.range === r}">${r}</button>`).join("")}</div>
          <div class="toggles" id="ovl" role="group" aria-label="Einblendungen">${OVL.map(([id, label, sw]) =>
            `<button type="button" class="toggle" data-ovl="${id}" aria-pressed="${S.overlays.has(id)}"><svg viewBox="0 0 18 8" aria-hidden="true">${sw(c)}</svg>${label}</button>`).join("")}</div>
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
      $("#lg0").innerHTML = `<span><b>${day(k.time)}</b></span><span>Eröffnung <b>${price(k.open)}</b></span><span>Hoch <b>${price(k.high)}</b></span>` +
        `<span>Tief <b>${price(k.low)}</b></span><span>Schluss <b>${price(k.close)}</b> <span class="${dir(ch)}">${pct(ch)}</span></span>${ev}`;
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
      sup.forEach((l) => add({ ...st, price: l.price, title: "Unterstützung" }));
      res.forEach((l) => add({ ...st, price: l.price, title: "Widerstand" }));
    }
    const pos = d.position;
    if (pos && pos.stop_price) add({ price: pos.stop_price, color: c.down, lineStyle: LC.LineStyle.LargeDashed, title: "Stop" });
    if (pos && pos.cost_trade) add({ price: pos.cost_trade, color: c.ink2, lineStyle: LC.LineStyle.Dotted, title: "Einstand" });
    d.user_levels.forEach((u) => add({ price: u.price, color: c.caution, lineStyle: LC.LineStyle.Dashed, title: u.side === "below" ? "Marke darunter" : "Marke darüber" }));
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
  const SHORT_CAT = { levels: "Chartmarken" };
  function inspectorInstrument(d) {
    const s = d.score;
    const pf = d.role !== "watchlist";
    const scaleL = pf ? "Ausstieg prüfen" : "Kein Einstieg";
    const scaleR = pf ? "Aufstocken möglich" : "Einstieg prüfen";
    let h = `<section class="sec"><h2>Einschätzung <span>Stand ${day(d.date)}</span></h2>
      <div class="verdict"><div class="big">${s.score}<small>/5</small></div><div class="lbl">${esc(s.label)}</div><div class="act">${esc(s.hint)}</div></div>
      <div class="meter" data-s="${s.score}" role="img" aria-label="Score ${s.score} von 5"><i></i><i></i><i></i><i></i><i></i></div>
      <div class="meter-scale"><span>${scaleL}</span><span>${scaleR}</span></div></section>`;

    h += `<section class="sec"><h2>Zusammensetzung <span>Teilwert −1 bis +1</span></h2><div class="comp">` +
      CAT_ORDER.filter((k) => s.components[k] !== undefined).map((k) => {
        const v = s.components[k];
        const w = Math.min(Math.abs(v), 1) * 50;
        return `<span class="cl">${esc(SHORT_CAT[k] || s.categories[k])}<span class="w">${Math.round((s.weights[k] || 0) * 100)}&nbsp;%</span></span>
          <span class="dbar" aria-hidden="true" title="${num(v, 2, true)}"><b class="${v >= 0 ? "pos" : "neg"}" style="width:${w}%"></b></span>
          <span class="val ${dir(v)}">${num(v, 2, true)}</span>`;
      }).join("") + `</div></section>`;

    const groups = [...CAT_ORDER, "events"].map((k) => {
      const items = s.reasons.filter((r) => r.category === k);
      if (!items.length) return "";
      const title = k === "events" ? "Heute" : s.categories[k];
      return `<div><h3>${esc(title)}</h3><ul>${items.map((r) =>
        `<li><i class="${r.sign > 0 ? "p" : r.sign < 0 ? "n" : "z"}" aria-hidden="true">${r.sign > 0 ? "↑" : r.sign < 0 ? "↓" : "·"}</i><span>${esc(r.text)}</span></li>`).join("")}</ul></div>`;
    }).join("");
    h += `<section class="sec"><h2>Begründung</h2><div class="reasons">${groups}</div></section>`;

    const st = d.stats, nr = d.nearest;
    const dist = (v) => (v == null || d.last == null ? null : (v / d.last - 1) * 100);
    const fact = (label, value, x = "", cls = "") => `<dt>${label}</dt><dd class="${cls}">${value}</dd><dd class="x">${x}</dd>`;
    const rsiTxt = st.rsi == null ? "" : st.rsi >= d.rsi_bounds[1] ? "überkauft" : st.rsi <= d.rsi_bounds[0] ? "überverkauft" : "neutral";
    let facts = "";
    if (nr.resistance) facts += fact("Nächster Widerstand", price(nr.resistance.price), pct(nr.resistance.dist_pct));
    if (nr.support) facts += fact("Nächste Unterstützung", price(nr.support.price), pct(nr.support.dist_pct));
    facts += fact("52-Wochen-Hoch", price(st.high_52w), pct(dist(st.high_52w)));
    facts += fact("52-Wochen-Tief", price(st.low_52w), pct(dist(st.low_52w)));
    if (st.sma_200) facts += fact("200-Tage-Linie", price(st.sma_200), pct(dist(st.sma_200)));
    facts += fact("RSI 14", num(st.rsi, 1), rsiTxt);
    facts += fact("ATR 14", pct(st.atr_pct, 1, false), "pro Tag");
    d.user_levels.forEach((u) => { facts += fact(esc(u.note || (u.side === "below" ? "Deine Marke darunter" : "Deine Marke darüber")), price(u.price), pct(dist(u.price))); });
    h += `<section class="sec"><h2>Marken <span>in ${esc(d.currency || "")}</span></h2><dl class="facts">${facts}</dl></section>`;

    const p = d.position;
    if (p) {
      let pf2 = "";
      pf2 += fact("Stück", num(p.quantity, Number.isInteger(p.quantity) ? 0 : 3));
      pf2 += fact("Einstand", price(p.cost_trade), esc(d.currency || ""));
      pf2 += fact("Kurswert", eur(p.value_eur));
      pf2 += fact("Gewinn/Verlust", eur(p.pnl_eur, 0, true), pct(p.pnl_pct), dir(p.pnl_eur));
      pf2 += fact("Gewicht im Depot", pct(p.weight_pct, 1, false));
      pf2 += fact("Stop", price(p.stop_price), p.stop_dist_pct != null ? pct(-p.stop_dist_pct) : "", p.stop_dist_pct != null && p.stop_dist_pct <= 2 ? "down" : "");
      pf2 += fact("Risiko bis Stop", eur(p.risk_eur));
      h += `<section class="sec"><h2>Position</h2><dl class="facts">${pf2}</dl>${p.stop_desc ? `<div class="facts-note">Stop: ${esc(p.stop_desc)}</div>` : ""}</section>`;
    }

    h += `<section class="sec"><h2>Alerts <span>${d.alerts.length ? "letzte " + d.alerts.length : ""}</span></h2>` + (d.alerts.length
      ? `<ul class="mini-alerts">${d.alerts.map((a) => `<li data-sev="${a.severity}"><i></i><div>${esc(stripIcon(a.title))}<time>${ddhh.format(new Date(a.ts))}</time></div></li>`).join("")}</ul>`
      : `<div class="muted">Noch keine Alerts für diesen Wert.</div>`) + `</section>`;

    if (!d.tracked) {
      h += `<section class="sec"><div class="btn-row"><button type="button" class="btn primary" data-watch-add="${esc(d.ticker)}">Zur Watchlist hinzufügen</button></div></section>`;
    } else if (d.in_watchlist && !d.in_portfolio) {
      h += `<section class="sec"><div class="btn-row"><button type="button" class="btn quiet" data-watch-remove="${esc(d.ticker)}">Von der Watchlist entfernen</button></div></section>`;
    }
    h += `<div class="disclaimer">${esc(S.data.meta.disclaimer)} Kurse von Yahoo Finance, ca. 15 Minuten verzögert.</div>`;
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
      $("#stage").innerHTML = `<div class="stage-empty"><h2>Noch kein Depot</h2>
        <p>Exportiere in flatex unter Depot → Depotbestand die Liste als CSV oder Excel und lade sie hier hoch. Die Watchlist links funktioniert auch ohne Depot.</p>
        <button type="button" class="btn primary" data-act="import">Depotbestand importieren</button></div>`;
      $("#inspector").innerHTML = `<section class="sec"><h2>So funktioniert es</h2><div class="reasons"><ul>
        <li><i class="z">1</i><span>Depotbestand aus flatex exportieren.</span></li>
        <li><i class="z">2</i><span>Hier hochladen und die erkannten Symbole prüfen.</span></li>
        <li><i class="z">3</i><span>PortWatcher prüft die Positionen alle ${S.data.meta.check_interval} Minuten während der Handelszeiten.</span></li></ul></div></section>
        <div class="disclaimer">${esc(S.data.meta.disclaimer)}</div>`;
      return;
    }
    const pos = S.data.instruments.filter((i) => i.in_portfolio && i.position).sort((a, b) => b.position.weight_pct - a.position.weight_pct);
    const bench = S.data.meta.benchmark || "Benchmark";
    const c = palette();
    $("#stage").innerHTML = `
      <section class="stage-head">
        <div class="title">
          <button type="button" class="btn quiet back" data-back>‹ Übersicht</button>
          <h1>Depot</h1>
          <div class="sub"><span><b>${pos.length}</b> Positionen</span><span>Einstand <b>${eur(d.total_cost)}</b></span><span>Vergleich mit <b>${esc(bench)}</b></span></div>
        </div>
        <div class="quote">
          <div class="px">${eur(d.total_value)}</div>
          <div class="chg ${dir(d.day_change)}">${arrow(d.day_change)} ${eur(d.day_change, 0, true)} (${pct(d.day_pct)})<span class="asof">heute</span></div>
        </div>
        <div class="controls">
          <div class="seg" id="drange" role="group" aria-label="Zeitraum">${["1M", "3M", "YTD", "1J"].map((r) => `<button type="button" data-drange="${r}" aria-pressed="${S.depotRange === r}">${r === "YTD" ? "Seit Jahresbeginn" : r}</button>`).join("")}</div>
          <div class="toggles" aria-label="Legende">
            <span class="toggle" aria-pressed="true"><svg viewBox="0 0 18 8" aria-hidden="true"><line x1="0" y1="4" x2="18" y2="4" stroke="${c.accent}" stroke-width="2.2"/></svg>Depot</span>
            <span class="toggle" aria-pressed="true"><svg viewBox="0 0 18 8" aria-hidden="true"><line x1="0" y1="4" x2="18" y2="4" stroke="${c.ink2}" stroke-width="1.4"/></svg>${esc(bench)}, gleicher Startwert</span>
          </div>
        </div>
      </section>
      <div class="depot-body">
        <div class="depot-chart"><div class="chart" id="dchart"></div><div class="legend" id="dlg" style="top:6px"></div></div>
        <div class="table-wrap">${positionsTable(pos, d)}</div>
      </div>`;
    $("#inspector").innerHTML = inspectorDepot(d);
    buildDepotChart(d);
  }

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
    return `<table class="pos"><thead><tr><th>Wert</th><th>Stück</th><th>Kurs</th><th>Heute</th><th>Kurswert</th><th>Gewicht</th>
      <th>Gewinn/Verlust</th><th>in %</th><th>Score</th><th title="Abstand vom Kurs zum Stop">Bis Stop</th><th title="Verlust, wenn der Kurs bis zum Stop fällt">Risiko</th></tr></thead><tbody>${rows}</tbody></table>`;
  }

  function buildDepotChart(d) {
    destroy("depot");
    const el = $("#dchart");
    if (!el || !d.series.length) return;
    const c = palette();
    const chart = LC.createChart(el, baseOptions(c, (p) => num(p, 0) + " €"));
    chart.applyOptions({ rightPriceScale: { scaleMargins: { top: 0.12, bottom: 0.06 } } });
    const v = chart.addSeries(LC.LineSeries, { color: c.accent, lineWidth: 2, title: "Depot", priceLineVisible: false });
    const b = chart.addSeries(LC.LineSeries, { color: c.ink2, lineWidth: 1, title: S.data.meta.benchmark || "Benchmark", priceLineVisible: false, crosshairMarkerVisible: false });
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
    $("#dlg").innerHTML = `<span><b>${day(p.time)}</b></span><span>Depot <b>${eur(p.value)}</b> <span class="${dir(dv)}">${pct(dv)}</span></span>` +
      (db != null ? `<span>${esc(S.data.meta.benchmark)} <span class="${dir(db)}">${pct(db)}</span></span><span>Differenz <b class="${dir(dv - db)}">${num(dv - db, 1, true)} Pp.</b></span>` : "");
  }

  const LAMP_TEXT = {
    drawdown: "Abstand zum 52-Wochen-Hoch und Vergleich mit der Benchmark.",
    concentration: "Einzelpositionen und Sektoren über ihrer Gewichtungsgrenze.",
    trend: "Positionen unter der 200-Tage-Linie.",
    score: "Positionen mit Score 1 oder 2.",
    stop: "Kurse nahe am Stop und Positionen ohne Stop.",
  };
  function inspectorDepot(d) {
    let h = `<section class="sec" id="lamp-detail"><h2>Kontrollleuchten</h2>` + d.lamps.map((l) => `
      <div class="hint-group" data-level="${l.level}" data-lamp="${l.key}"><i aria-hidden="true"></i><div>
        <h3>${esc(l.label)}</h3>
        ${l.hints.length ? l.hints.map((x) => `<p>${esc(x.text)}</p>${x.tickers.length ? `<div class="tks">${x.tickers.map((t) => `<button type="button" class="tk-chip" data-sel="${esc(t)}">${esc(t)}</button>`).join("")}</div>` : ""}`).join("")
          : `<p class="muted">${LAMP_TEXT[l.key]} Nichts auffällig.</p>`}
      </div></div>`).join("") + `</section>`;

    const bench = S.data.meta.benchmark || "Benchmark";
    h += `<section class="sec"><h2>Performance <span>heutige Positionen</span></h2><table class="perf"><thead><tr><th>Zeitraum</th><th>Depot</th><th>${esc(bench)}</th><th>Differenz</th></tr></thead><tbody>` +
      d.perf.map((p) => {
        const diff = p.value != null && p.benchmark != null ? p.value - p.benchmark : null;
        const label = { "1M": "1 Monat", "3M": "3 Monate", YTD: "Seit Jahresbeginn", "1J": "1 Jahr" }[p.label] || p.label;
        return `<tr><td>${label}</td><td class="${dir(p.value)}">${pct(p.value)}</td><td class="${dir(p.benchmark)}">${pct(p.benchmark)}</td><td class="${dir(diff)}">${diff == null ? "–" : num(diff, 1, true) + " Pp."}</td></tr>`;
      }).join("") + `</tbody></table></section>`;

    const lim = d.limits.sector;
    const scale = Math.max(lim * 1.2, ...d.sectors.map((s) => s.pct));
    h += `<section class="sec"><h2>Sektoren <span>Grenze ${num(lim, 0)}&nbsp;%</span></h2><div class="bars">` + d.sectors.map((s) => {
      const over = s.pct > lim && s.name !== "ETF";
      return `<div class="bar-row"><span title="${esc(s.name)}">${esc(s.name)}</span><span class="track"><b class="${over ? "over" : ""}" style="width:${(s.pct / scale) * 100}%"></b><span class="lim" style="left:${(lim / scale) * 100}%"></span></span><span class="v">${pct(s.pct, 0, false)}</span></div>`;
    }).join("") + `</div></section>`;

    h += `<section class="sec"><h2>Risiko</h2><dl class="facts">
      <dt>Verlust bis zu den Stops</dt><dd>${eur(d.total_risk)}</dd><dd class="x">${pct(d.risk_pct, 1, false)}</dd>
      <dt>Abstand zum 52-Wochen-Hoch</dt><dd class="${dir(d.drawdown_pct)}">${pct(d.drawdown_pct)}</dd><dd class="x">Grenze ${num(d.limits.drawdown, 0)}&nbsp;%</dd>
      <dt>Größter Rückgang, 12 Monate</dt><dd class="${dir(d.max_drawdown_1y)}">${pct(d.max_drawdown_1y)}</dd><dd class="x"></dd>
      <dt>Einstand gesamt</dt><dd>${eur(d.total_cost)}</dd><dd class="x"></dd></dl></section>`;
    h += `<div class="disclaimer">${esc(S.data.meta.disclaimer)} Der Wertverlauf rechnet die heutigen Stückzahlen zurück; frühere Käufe und Verkäufe fließen nicht ein.</div>`;
    return h;
  }

  // ------------------------------------------------------------------ Alerts-Schublade
  async function openDrawer() {
    $("#scrim").hidden = false;
    $("#drawer").hidden = false;
    $$("#alert-range button").forEach((b) => b.setAttribute("aria-pressed", String(+b.dataset.days === S.alertDays)));
    $("#drawer-body").innerHTML = `<div class="empty-note">Lade …</div>`;
    $("#drawer-close").focus();
    try {
      const { alerts } = await api(`/api/alerts?days=${S.alertDays}`);
      $("#drawer-body").innerHTML = alerts.length ? alerts.map((a) => `
        <article class="alert" data-sev="${a.severity}"><i class="dot" aria-hidden="true"></i><div>
          <h3><span class="sr">${{ high: "Dringend", warn: "Warnung", info: "Info" }[a.severity] || ""}: </span>${esc(stripIcon(a.title))}</h3>
          <p>${esc(a.message)}</p>
          <div class="meta"><time>${ddhh.format(new Date(a.ts))}</time>${a.ticker ? `<button type="button" class="tk-chip" data-sel="${esc(a.ticker)}">${esc(a.ticker)}</button>` : ""}<span>${a.sent ? "per Telegram gesendet" : "nur hier"}</span></div>
        </div></article>`).join("")
        : `<div class="empty-note">Keine Alerts in diesem Zeitraum. Schwellen und Regeln stehen in config/config.yaml.</div>`;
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
        <strong>Depotbestand hierher ziehen</strong>
        <span>oder <u>Datei auswählen</u> (CSV, XLS oder XLSX)</span>
        <input type="file" id="imp-file" accept=".csv,.txt,.xls,.xlsx,.html,.htm" class="sr">
      </label>
      <ol class="steps"><li>In flatex: Depot → Depotbestand → Export.</li><li>Datei hier hochladen, erkannte Symbole prüfen.</li>
      <li>Der Import ersetzt nur zuvor importierte Positionen. Manuelle Einträge in config/portfolio.yaml bleiben.</li></ol>`;
    $("#imp-foot").innerHTML = `<span class="muted">Die Datei bleibt auf deinem Rechner.</span><button type="button" class="btn" data-close>Abbrechen</button>`;
    const drop = $("#drop");
    $("#imp-file").addEventListener("change", (e) => e.target.files[0] && uploadImport(e.target.files[0]));
    ["dragenter", "dragover"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.add("over"); }));
    ["dragleave", "drop"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.remove("over"); }));
    drop.addEventListener("drop", (e) => e.dataTransfer.files[0] && uploadImport(e.dataTransfer.files[0]));
    dlg().showModal();
  }
  async function uploadImport(file) {
    $("#imp-body").innerHTML = `<div class="empty-note">Lese ${esc(file.name)} und suche die Symbole …</div>`;
    const fd = new FormData();
    fd.append("file", file);
    let r;
    try { r = await api("/api/import/preview", { method: "POST", body: fd }); } catch (e) {
      $("#imp-body").innerHTML = `<div class="warnbox">${esc(e.message)}</div><button type="button" class="btn" id="imp-again">Andere Datei wählen</button>`;
      $("#imp-again").addEventListener("click", openImport);
      return;
    }
    const missing = r.positions.filter((p) => !p.ticker).length;
    $("#imp-body").innerHTML =
      r.warnings.map((w) => `<div class="warnbox">${esc(w)}</div>`).join("") +
      (missing ? `<div class="warnbox">Für ${missing} ISIN${missing > 1 ? "s" : ""} wurde kein Symbol gefunden. Trag das Yahoo-Symbol ein (z.B. SAP.DE) oder lass das Feld leer, um die Position zu überspringen.</div>` : "") +
      `<table class="imp"><thead><tr><th>Wert</th><th>ISIN</th><th class="r">Stück</th><th class="r">Einstand</th><th>Symbol</th></tr></thead><tbody>` +
      r.positions.map((p, i) => `<tr><td>${esc(p.name)}</td><td class="muted">${esc(p.isin)}</td><td class="r">${num(p.quantity, Number.isInteger(p.quantity) ? 0 : 3)}</td>
        <td class="r">${p.cost_price == null ? "–" : price(p.cost_price) + " " + esc(p.cost_currency)}</td>
        <td><input data-isin="${esc(p.isin)}" value="${esc(p.ticker)}" list="cand${i}" class="${p.ticker ? "" : "missing"}" aria-label="Symbol für ${esc(p.name)}">
        <datalist id="cand${i}">${p.candidates.map((c) => `<option value="${esc(c.symbol)}">${esc(EXCHANGES[c.exchange] || c.exchange || "")}</option>`).join("")}</datalist></td></tr>`).join("") +
      `</tbody></table>`;
    $("#imp-foot").innerHTML = `<span class="muted">${r.positions.length} Positionen erkannt${r.skipped_rows ? `, ${r.skipped_rows} ${r.skipped_rows === 1 ? "Zeile" : "Zeilen"} übersprungen (z.B. Summen)` : ""}</span>
      <div class="btn-row"><button type="button" class="btn" data-close>Abbrechen</button><button type="button" class="btn primary" id="imp-commit">Import übernehmen</button></div>`;
    $$("#imp-body input[data-isin]").forEach((inp) => inp.addEventListener("input", () => inp.classList.toggle("missing", !inp.value.trim())));
    $("#imp-commit").addEventListener("click", (e) => busy(e.currentTarget, async () => {
      const tickers = {};
      $$("#imp-body input[data-isin]").forEach((inp) => { tickers[inp.dataset.isin] = inp.value.trim().toUpperCase(); });
      const res = await post("/api/import/commit", { upload_id: r.upload_id, tickers });
      dlg().close();
      toast(`${res.count} Positionen importiert.` + (res.unresolved.length ? ` Ohne Symbol übersprungen: ${res.unresolved.join(", ")}.` : ""));
      await loadState(true);
      go("depot");
    }));
  }

  // ------------------------------------------------------------------ Menü & Aktionen
  function closeMenu() { $("#menu").hidden = true; $("#btn-menu").setAttribute("aria-expanded", "false"); }
  async function action(act, btn) {
    closeMenu();
    if (act === "import") return openImport();
    if (act === "check") {
      return busy(btn, async () => {
        toast("Prüfe alle Werte …");
        const r = await post("/api/check");
        toast(r.new ? `${r.new} neue Alert${r.new > 1 ? "s" : ""}${r.telegram ? ", per Telegram gesendet." : ". Telegram ist nicht eingerichtet."}` : "Keine neuen Alerts.");
        await loadState(true);
      });
    }
    if (act === "report") {
      return busy(btn, async () => {
        const r = await post("/api/report");
        toast(r.telegram ? "Tagesreport gesendet." : "Telegram ist nicht eingerichtet. Der Report steht nur im Log.");
      });
    }
    if (act === "telegram") {
      return busy(btn, async () => {
        const r = await post("/api/telegram/test");
        toast(!r.configured ? "Telegram ist nicht eingerichtet. Token und Chat-ID gehören in .env (siehe README)." : r.ok ? "Testnachricht gesendet." : "Senden fehlgeschlagen. Token und Chat-ID prüfen.", !r.ok);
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

  // ------------------------------------------------------------------ Ereignisse
  document.addEventListener("click", async (e) => {
    const t = e.target.closest("button, [data-sel], tr[data-sel]");
    const menu = $("#menu");
    if (!menu.hidden && !e.target.closest("#menu, #btn-menu")) closeMenu();
    if (!t) return;
    if (t.matches("[data-close]")) { dlg().close(); return; }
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
    if (t.dataset.days) {
      S.alertDays = +t.dataset.days; keep.set("pw-adays", S.alertDays);
      openDrawer();
      return;
    }
    if (t.dataset.watchAdd) {
      busy(t, async () => {
        await post("/api/watchlist", { ticker: t.dataset.watchAdd });
        toast(`${t.dataset.watchAdd} steht jetzt auf der Watchlist.`);
        S.query = ""; $("#search").value = "";
        await loadState(true);
      });
      return;
    }
    if (t.dataset.watchRemove) {
      busy(t, async () => {
        await api("/api/watchlist/" + encodeURIComponent(t.dataset.watchRemove), { method: "DELETE" });
        toast(`${t.dataset.watchRemove} von der Watchlist entfernt.`);
        await loadState(true);
        go("depot");
      });
      return;
    }
    if (t.id === "btn-refresh") {
      busy(t, async () => { await post("/api/refresh"); await loadState(true); toast("Kurse aktualisiert."); });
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
  const start = () => { loadState(); setInterval(() => { if (!document.hidden) loadState(); }, 60000); };
  (document.fonts && document.fonts.ready ? document.fonts.ready : Promise.resolve()).then(start, start);
})();
