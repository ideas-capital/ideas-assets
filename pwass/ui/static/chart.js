/* Gráfico interativo do IDEAS CAPITAL assets sobre Lightweight Charts v5 (Apache-2.0).
   Os dados chegam prontos do Python: aqui só se desenha. O logo da TradingView é a atribuição exigida. */
(function () {
  const D = JSON.parse(document.getElementById("dados").textContent), T = D.tema, L = LightweightCharts;
  const $ = (id) => document.getElementById(id);
  const KEY = "ideas-grafico-v1";
  let S = { tf: "1d", on: { mm: 1, vol: 1, sr: 1, plano: 1, rsi: 1 } };
  try { const s = JSON.parse(localStorage.getItem(KEY)); if (s && s.on) S = s; } catch (e) {}
  if (!D.tfs[S.tf]) S.tf = "1d";
  const save = () => { try { localStorage.setItem(KEY, JSON.stringify(S)); } catch (e) {} };
  const alpha = (hex, a) => { const n = parseInt(hex.slice(1), 16); return `rgba(${n >> 16},${(n >> 8) & 255},${n & 255},${a})`; };
  const fmt = (v, d) => v == null ? "—" : v.toLocaleString("pt-BR", { minimumFractionDigits: d ?? D.casas, maximumFractionDigits: d ?? D.casas });
  const OPTS = [["mm", "Médias 20/50/200"], ["ema", "EMA 9/21"], ["bb", "Bollinger"], ["vwap", "VWAP"], ["sr", "Suporte e resistência"], ["plano", "Entrada, stop e alvos"],
    ["fib", "Fibonacci"], ["ops", "Operações A/B"], ["vol", "Volume"], ["rsi", "RSI"], ["macd", "MACD"], ["atr", "ATR"]];

  /* Faixa de preço (suporte, resistência, zona de compra, invalidação) desenhada atrás dos candles */
  class Zone {
    constructor(o) { this.o = o; }
    attached(p) { this.p = p; }
    updateAllViews() {}
    autoscaleInfo() { return this.o.scale ? { priceRange: { minValue: this.o.min, maxValue: this.o.max } } : null; }
    paneViews() {
      const o = this.o, self = this;
      const geo = (s) => {
        const v = s.verticalPixelRatio, ser = self.p.series, a = ser.priceToCoordinate(o.max), b = o.min == null ? s.mediaSize.height : ser.priceToCoordinate(o.min);
        return a == null || b == null ? null : { y: Math.min(a, b) * v, ht: Math.max(Math.abs(b - a) * v, 2 * v) };
      };
      const view = (z, fn) => ({ zOrder: () => z, renderer: () => ({ draw: (t) => t.useBitmapCoordinateSpace((s) => { const g = geo(s); if (g) fn(s.context, s, g); }) }) });
      return [view("bottom", (c, s, g) => { c.fillStyle = alpha(o.color, o.a || .13); c.fillRect(0, g.y, s.bitmapSize.width, g.ht); }),
        view("top", (c, s, g) => {
          const h = s.horizontalPixelRatio, v = s.verticalPixelRatio;
          c.font = `${11 * v}px Inter, Segoe UI, sans-serif`; c.textBaseline = "bottom";
          const ty = Math.max(g.y - 2 * v, 14 * v), wd = c.measureText(o.label).width;
          let x = 8 * h;  // rótulos na mesma altura vão lado a lado, nunca um sobre o outro
          labels.forEach((q) => { if (q.k !== self && Math.abs(q.y - ty) < 13 * v && x < q.x + q.w + 12 * h && x + wd > q.x) x = q.x + q.w + 14 * h; });
          const i = labels.findIndex((q) => q.k === self); if (i >= 0) labels.splice(i, 1);
          labels.push({ k: self, y: ty, x, w: wd });
          c.fillStyle = alpha(T.panel, .72); c.fillRect(x - 3 * h, ty - 12 * v, wd + 6 * h, 13 * v);
          c.fillStyle = o.color; c.fillText(o.label, x, ty);
        })];
    }
  }

  let chart; const labels = [];
  function draw() {
    if (chart) chart.remove(); labels.length = 0;
    const F = D.tfs[S.tf], intr = F.intra, on = S.on, box = $("g");
    chart = L.createChart(box, { autoSize: true,
      layout: { background: { color: T.panel }, textColor: T.muted, fontFamily: "Inter, Segoe UI, sans-serif", fontSize: 11, panes: { separatorColor: T.border, separatorHoverColor: T.panel2 } },
      grid: { vertLines: { color: T.grid }, horzLines: { color: T.grid } }, crosshair: { mode: L.CrosshairMode.Normal },
      rightPriceScale: { borderColor: T.border }, timeScale: { borderColor: T.border, timeVisible: intr, rightOffset: 6 },
      localization: { locale: "pt-BR" } });
    const line = (arr, color, pane, w, extra) => {
      if (!arr) return null;
      const s = chart.addSeries(L.LineSeries, { color, lineWidth: w || 1, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false, ...(extra || {}) }, pane || 0);
      s.setData(F.t.map((t, i) => arr[i] == null ? { time: t } : { time: t, value: arr[i] })); return s;
    };
    const P = (d) => ({ type: "custom", formatter: (x) => fmt(x, d), minMove: Math.pow(10, -d) });
    const k = chart.addSeries(L.CandlestickSeries, { upColor: T.up, downColor: T.down, wickUpColor: T.up, wickDownColor: T.down, borderVisible: false,
      priceFormat: P(D.casas) });
    k.setData(F.t.map((t, i) => ({ time: t, open: F.o[i], high: F.h[i], low: F.l[i], close: F.c[i] })));
    const I = F.ind;
    if (on.mm) { line(I.mm20, T.mm20); line(I.mm50, T.mm50); line(I.mm200, T.mm200, 0, 2); }
    if (on.ema) { line(I.ema9, T.mm20, 0, 1, { lineStyle: 2 }); line(I.ema21, T.mm50, 0, 1, { lineStyle: 2 }); }
    if (on.bb) { line(I.bbs, T.bb); line(I.bbi, T.bb); }
    if (on.vwap && I.vwap) line(I.vwap, T.warn, 0, 2);
    if (on.sr) D.niveis.forEach((z) => k.attachPrimitive(new Zone({ min: z.min, max: z.max, color: z.tipo === "suporte" ? T.up : T.down, a: .10,
      label: `${z.tipo === "suporte" ? "Suporte" : "Resistência"} · força ${z.forca}` })));
    if (on.plano && D.plano) {
      const p = D.plano;
      if (p.zona) k.attachPrimitive(new Zone({ min: p.zona[0], max: p.zona[1], color: T.accent, a: .22, label: p.valido ? "Zona de compra" : "Região de interesse (condicional)", below: 1, scale: 1 }));
      k.attachPrimitive(new Zone({ min: null, max: p.stop, color: T.down, a: .05, label: "Invalidação", below: 0 }));
      [["entrada", "Entrada", T.accent, 0], ["stop", "Stop", T.down, 0], ["alvo1", "Alvo 1", T.up, 2], ["alvo2", "Alvo 2", T.up, 2]].forEach(([f, n, c, st]) =>
        k.createPriceLine({ price: p[f], color: c, lineWidth: 1, lineStyle: st, axisLabelVisible: true, title: n }));
    }
    if (on.fib && D.fib) Object.entries(D.fib).forEach(([f, v]) => k.createPriceLine({ price: v, color: T.warn, lineWidth: 1, lineStyle: 1, axisLabelVisible: false, title: `${(f * 100).toLocaleString("pt-BR")}%` }));
    if (on.ops && S.tf === "1d") {
      const m = [], t0 = F.t[0];
      D.ops.forEach((o) => { if (o.e >= t0) { m.push({ time: o.e, position: "belowBar", color: T.accent, shape: "arrowUp", text: o.s });
        m.push({ time: o.x, position: "aboveBar", color: o.r > 0 ? T.up : T.down, shape: "arrowDown", text: `${o.r > 0 ? "+" : ""}${fmt(o.r, 1)}R` }); } });
      m.sort((a, b) => a.time < b.time ? -1 : a.time > b.time ? 1 : 0); L.createSeriesMarkers(k, m);
    }
    let pane = 1; const heights = [];
    if (on.vol && F.v.some((x) => x > 0)) {
      const v = chart.addSeries(L.HistogramSeries, { priceFormat: { type: "custom", minMove: 1, formatter: (x) => x >= 1e6 ? fmt(x / 1e6, 0) + " mi" : x >= 1e3 ? fmt(x / 1e3, 0) + " mil" : fmt(x, 0) }, priceLineVisible: false, lastValueVisible: false }, pane);
      v.setData(F.t.map((t, i) => ({ time: t, value: F.v[i], color: alpha(F.c[i] >= F.o[i] ? T.up : T.down, .45) }))); line(I.vm, T.muted, pane); heights.push(.13); pane++;
    }
    const guide = (s, v) => s && s.createPriceLine({ price: v, color: T.border, lineWidth: 1, lineStyle: 2, axisLabelVisible: true, title: "" });
    if (on.rsi) { const r = line(I.rsi, T.rsi, pane, 1.5, { priceFormat: P(0) }); guide(r, 70); guide(r, 30); heights.push(.16); pane++; }
    if (on.macd) {
      const h = chart.addSeries(L.HistogramSeries, { priceFormat: P(D.casas), priceLineVisible: false, lastValueVisible: false }, pane);
      h.setData(F.t.map((t, i) => I.mh[i] == null ? { time: t } : { time: t, value: I.mh[i], color: alpha(I.mh[i] >= 0 ? T.up : T.down, .6) }));
      line(I.ml, T.mm20, pane); line(I.ms, T.mm50, pane); heights.push(.16); pane++;
    }
    if (on.atr) { line(I.atr, T.warn, pane, 1.5, { priceFormat: P(D.casas) }); heights.push(.12); pane++; }
    const ps = chart.panes(), rest = heights.reduce((a, b) => a + b, 0);
    ps[0].setStretchFactor(1 - rest); heights.forEach((h, i) => ps[i + 1] && ps[i + 1].setStretchFactor(h));
    const n = F.t.length; chart.timeScale().setVisibleLogicalRange({ from: Math.max(0, n - (box.clientWidth < 600 ? 70 : 160)), to: n + 5 });
    const show = (i) => {
      if (i == null || i < 0 || i >= n) i = n - 1;
      const ch = i ? F.c[i] / F.c[i - 1] - 1 : 0, p = [`A ${fmt(F.o[i])}`, `Máx ${fmt(F.h[i])}`, `Mín ${fmt(F.l[i])}`, `F ${fmt(F.c[i])}`];
      $("leg").textContent = `${D.simbolo} · ${F.nome} · ${F.rot[i]}   ${p.join("   ")}   ${ch >= 0 ? "+" : ""}${fmt(ch * 100, 2)}%` + (I.rsi[i] != null ? `   RSI ${fmt(I.rsi[i], 0)}` : "");
    };
    show(null);
    const idx = new Map(F.t.map((t, i) => [typeof t === "object" ? JSON.stringify(t) : t, i]));
    chart.subscribeCrosshairMove((e) => show(e.time == null ? null : idx.get(typeof e.time === "object" ? JSON.stringify(e.time) : e.time)));
  }

  Object.entries(D.tfs).forEach(([id, f]) => {
    const b = document.createElement("button"); b.textContent = f.nome; b.dataset.tf = id; b.type = "button";
    b.onclick = () => { S.tf = id; save(); sync(); draw(); }; $("tfs").appendChild(b);
  });
  OPTS.forEach(([id, n]) => {
    if ((id === "plano" && !D.plano) || (id === "fib" && !D.fib) || (id === "ops" && !D.ops.length)) return;
    const b = document.createElement("button"); b.textContent = n; b.dataset.op = id; b.type = "button";
    b.onclick = () => { S.on[id] = S.on[id] ? 0 : 1; save(); sync(); draw(); }; $("ops").appendChild(b);
  });
  function sync() {
    document.querySelectorAll("[data-tf]").forEach((b) => b.setAttribute("aria-pressed", b.dataset.tf === S.tf));
    document.querySelectorAll("[data-op]").forEach((b) => { b.setAttribute("aria-pressed", !!S.on[b.dataset.op]);
      if (b.dataset.op === "vwap") b.hidden = !D.tfs[S.tf].intra; if (b.dataset.op === "ops") b.hidden = S.tf !== "1d"; });
  }
  $("fit").onclick = () => chart.timeScale().fitContent();
  sync(); draw();
})();
