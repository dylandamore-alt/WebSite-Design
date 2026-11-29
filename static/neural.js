/*
  NeuralMap: the animated "strings of memory" view of your agents.

  - The Master Agent sits in the middle, the 8 specialist agents around it.
  - Hundreds of tiny "memory" neurons drift in the background, linked by thin
    strands, like a brain. Sparks of light are always travelling along them.
  - When work moves from one agent to another, call map.fire(from, to) and a
    bright pulse races along the glowing string between them.
*/
(function () {
  const TAU = Math.PI * 2;
  const ORDER = ["lead_finder", "research", "design", "development", "qa", "sales", "account", "finance"];

  function hexToRgb(hex) {
    const h = hex.replace("#", "");
    return [parseInt(h.slice(0, 2), 16), parseInt(h.slice(2, 4), 16), parseInt(h.slice(4, 6), 16)];
  }
  const rgba = (rgb, a) => `rgba(${rgb[0]},${rgb[1]},${rgb[2]},${a})`;
  function mix(a, b, t) { return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t].map(Math.round); }

  // seeded random so the brain looks the same each time you open it
  function rng(seed) {
    let s = seed >>> 0;
    return () => ((s = (s * 1664525 + 1013904223) >>> 0) / 4294967296);
  }

  // short codes shown inside each agent's orb
  const CODES = { master: "AI", lead_finder: "LF", research: "RE", design: "DS", development: "DV", qa: "QC", sales: "SA", account: "AM", finance: "FI" };
  window.AGENT_CODES = CODES;
  const initials = (a) => CODES[a.key] || a.name.slice(0, 2).toUpperCase();

  class NeuralMap {
    constructor(container, opts = {}) {
      this.container = container;
      this.compact = !!opts.compact;
      this.onSelect = opts.onSelect || null;
      this.canvas = document.createElement("canvas");
      container.appendChild(this.canvas);
      this.ctx = this.canvas.getContext("2d");
      this.agents = {};
      this.links = [];
      this.memory = [];
      this.strands = [];
      this.sparks = [];
      this.pulses = [];
      this.ripples = [];
      this.hover = null;
      this.selected = opts.selected || null;
      this.t = 0;
      this.running = true;
      this.reduced = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

      this.resize = this.resize.bind(this);
      this.frame = this.frame.bind(this);
      this.ro = new ResizeObserver(this.resize);
      this.ro.observe(container);
      this.canvas.addEventListener("mousemove", (e) => this.onMove(e));
      this.canvas.addEventListener("mouseleave", () => { this.hover = null; this.canvas.style.cursor = ""; });
      this.canvas.addEventListener("click", (e) => this.onClick(e));
      this.setAgents(opts.agents || []);
      this.resize();
      requestAnimationFrame(this.frame);
    }

    destroy() {
      this.running = false;
      this.ro.disconnect();
      this.canvas.remove();
    }

    setAgents(list) {
      for (const a of list) {
        const prev = this.agents[a.key];
        this.agents[a.key] = Object.assign(prev || { x: 0, y: 0, flash: 0, energy: 0 }, a, { rgb: hexToRgb(a.color) });
      }
      if (!this.links.length && list.length) this.buildLinks();
      this.layout();
    }

    buildLinks() {
      this.links = [];
      for (const k of ORDER) this.links.push({ a: "master", b: k, heat: 0, bend: 0.12 });
      for (let i = 0; i < ORDER.length; i++) {
        this.links.push({ a: ORDER[i], b: ORDER[(i + 1) % ORDER.length], heat: 0, bend: -0.22 });
      }
      this.links.push({ a: "qa", b: "development", heat: 0, bend: 0.5, hidden: true });
    }

    resize() {
      const r = this.container.getBoundingClientRect();
      if (!r.width || !r.height) return;
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      this.w = r.width; this.h = r.height; this.dpr = dpr;
      this.canvas.width = Math.round(r.width * dpr);
      this.canvas.height = Math.round(r.height * dpr);
      this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      this.layout();
      this.buildMemory();
    }

    layout() {
      if (!this.w) return;
      const cx = this.w / 2, cy = this.h / 2 + (this.compact ? 0 : 24);
      const rx = Math.min(this.w * 0.38, this.compact ? this.w * 0.4 : 420);
      const ry = Math.min(this.h * (this.compact ? 0.36 : 0.3), 240);
      const m = this.agents.master;
      if (m) { m.x = cx; m.y = cy; m.r = this.compact ? 20 : 34; }
      ORDER.forEach((k, i) => {
        const a = this.agents[k];
        if (!a) return;
        const ang = -Math.PI / 2 + (i / ORDER.length) * TAU;
        a.ang = ang;
        a.x = cx + Math.cos(ang) * rx;
        a.y = cy + Math.sin(ang) * ry;
        a.r = this.compact ? 12 : 22;
      });
    }

    buildMemory() {
      const rand = rng(7);
      const count = this.compact ? 70 : Math.min(220, Math.round((this.w * this.h) / 4200));
      this.memory = [];
      const cx = this.w / 2, cy = this.h / 2;
      for (let i = 0; i < count; i++) {
        // brain-ish blob: two lobes, denser toward the middle
        const lobe = rand() < 0.5 ? -1 : 1;
        const ang = rand() * TAU;
        const rad = Math.pow(rand(), 0.7);
        const x = cx + lobe * this.w * 0.12 + Math.cos(ang) * rad * this.w * 0.42;
        const y = cy + Math.sin(ang) * rad * this.h * 0.44;
        const palette = [[99, 102, 241], [6, 182, 212], [236, 72, 153], [139, 92, 246]];
        this.memory.push({
          ax: x, ay: y, x, y,
          ph: rand() * TAU, sp: 0.2 + rand() * 0.5, amp: 4 + rand() * 10,
          r: 0.8 + rand() * 1.8, rgb: palette[Math.floor(rand() * palette.length)], glow: 0,
        });
      }
      // connect each memory neuron to its nearest neighbours
      this.strands = [];
      const maxD = this.compact ? 70 : 110;
      for (let i = 0; i < this.memory.length; i++) {
        const a = this.memory[i];
        const near = [];
        for (let j = 0; j < this.memory.length; j++) {
          if (i === j) continue;
          const b = this.memory[j];
          const d = Math.hypot(a.ax - b.ax, a.ay - b.ay);
          if (d < maxD) near.push([d, j]);
        }
        near.sort((p, q) => p[0] - q[0]);
        for (const [, j] of near.slice(0, 3)) {
          if (j > i || !near.some(([, k]) => k === i)) this.strands.push({ a: i, b: j, bend: (rand() - 0.5) * 0.6 });
        }
      }
      // tie agents into the web
      for (const key in this.agents) {
        const ag = this.agents[key];
        const near = this.memory.map((m, i) => [Math.hypot(m.ax - ag.x, m.ay - ag.y), i]).sort((p, q) => p[0] - q[0]);
        for (const [, i] of near.slice(0, key === "master" ? 6 : 4)) this.strands.push({ a: i, agent: key, bend: (rand() - 0.5) * 0.5 });
      }
      this.sparks = [];
    }

    // ---- geometry helpers ----
    ctrl(x1, y1, x2, y2, bend, wob) {
      const mx = (x1 + x2) / 2, my = (y1 + y2) / 2;
      const dx = x2 - x1, dy = y2 - y1;
      const k = bend + wob;
      return [mx - dy * k, my + dx * k];
    }
    qpt(x1, y1, cx, cy, x2, y2, t) {
      const u = 1 - t;
      return [u * u * x1 + 2 * u * t * cx + t * t * x2, u * u * y1 + 2 * u * t * cy + t * t * y2];
    }
    linkGeom(l) {
      const A = this.agents[l.a], B = this.agents[l.b];
      if (!A || !B) return null;
      const wob = this.reduced ? 0 : Math.sin(this.t * 0.6 + (A.x + B.y) * 0.01) * 0.03;
      const [cx, cy] = this.ctrl(A.x, A.y, B.x, B.y, l.bend, wob);
      return { A, B, cx, cy };
    }
    strandEnds(s) {
      const a = this.memory[s.a];
      const b = s.agent ? this.agents[s.agent] : this.memory[s.b];
      return a && b ? [a, b] : null;
    }

    // ---- events ----
    fire(from, to) {
      if (!this.agents[from] || !this.agents[to]) return;
      let route = [[from, to]];
      const direct = this.links.find((l) => (l.a === from && l.b === to) || (l.a === to && l.b === from));
      if (!direct && from !== "master" && to !== "master") route = [[from, "master"], ["master", to]];
      route.forEach(([f, t], i) => {
        const link = this.links.find((l) => (l.a === f && l.b === t) || (l.a === t && l.b === f));
        if (!link) return;
        this.pulses.push({ link, from: f, to: t, t: -i * 0.9, speed: 0.75 + Math.random() * 0.2, rgb: this.agents[f].rgb, rgb2: this.agents[t].rgb });
      });
      this.agents[from].flash = 1;
      // burst of sparks in the memory web near the sender
      for (let i = 0; i < 6; i++) this.spawnSpark(true, this.agents[from]);
    }

    spawnSpark(burst, near) {
      if (!this.strands.length) return;
      let s;
      if (near) {
        const cands = this.strands.filter((x) => x.agent === near.key);
        s = cands[Math.floor(Math.random() * cands.length)];
      }
      s = s || this.strands[Math.floor(Math.random() * this.strands.length)];
      this.sparks.push({ s, t: 0, speed: 0.4 + Math.random() * 0.8, rev: !near && Math.random() < 0.5, bright: burst ? 1 : 0.6 });
    }

    hit(e) {
      const r = this.canvas.getBoundingClientRect();
      const x = e.clientX - r.left, y = e.clientY - r.top;
      for (const key in this.agents) {
        const a = this.agents[key];
        if (Math.hypot(a.x - x, a.y - y) < a.r + 10) return key;
      }
      return null;
    }
    onMove(e) {
      this.hover = this.hit(e);
      this.canvas.style.cursor = this.hover && this.onSelect ? "pointer" : "";
    }
    onClick(e) {
      const k = this.hit(e);
      if (k && this.onSelect) { this.selected = k; this.onSelect(k); }
    }

    // ---- drawing ----
    frame(ts) {
      if (!this.running) return;
      requestAnimationFrame(this.frame);
      if (document.hidden || !this.w) return;
      const dt = Math.min(0.05, ((ts || 0) - (this.last || ts || 0)) / 1000) || 0.016;
      this.last = ts;
      this.t += this.reduced ? 0 : dt;
      this.update(dt);
      this.draw();
    }

    update(dt) {
      for (const m of this.memory) {
        m.x = m.ax + Math.cos(this.t * m.sp + m.ph) * m.amp;
        m.y = m.ay + Math.sin(this.t * m.sp * 1.3 + m.ph) * m.amp * 0.7;
        m.glow *= 0.94;
      }
      // keep a steady flow of sparks along the memory strings
      const target = this.compact ? 10 : 28;
      if (!this.reduced && this.sparks.length < target && Math.random() < 0.5) this.spawnSpark(false);
      for (const sp of this.sparks) sp.t += dt * sp.speed;
      this.sparks = this.sparks.filter((sp) => {
        if (sp.t < 1) return true;
        const end = sp.s.agent ? null : this.memory[sp.rev ? sp.s.a : sp.s.b];
        if (end) end.glow = 1;
        return false;
      });

      for (const p of this.pulses) p.t += dt * p.speed;
      this.pulses = this.pulses.filter((p) => {
        if (p.t >= 0) p.link.heat = Math.min(1, p.link.heat + dt * 3);
        if (p.t < 1) return true;
        const dest = this.agents[p.to];
        dest.flash = 1;
        dest.energy = 1;
        this.ripples.push({ x: dest.x, y: dest.y, r: dest.r, a: 0.6, rgb: dest.rgb });
        for (let i = 0; i < 4; i++) this.spawnSpark(true, dest);
        return false;
      });
      for (const l of this.links) l.heat *= 0.985;
      for (const k in this.agents) { this.agents[k].flash *= 0.94; this.agents[k].energy *= 0.99; }
      for (const r of this.ripples) { r.r += dt * 60; r.a -= dt * 0.7; }
      this.ripples = this.ripples.filter((r) => r.a > 0);
    }

    draw() {
      const c = this.ctx;
      c.clearRect(0, 0, this.w, this.h);
      c.lineCap = "round";

      // 1. memory strands (thin, faint)
      c.lineWidth = this.compact ? 0.6 : 0.8;
      for (const s of this.strands) {
        const ends = this.strandEnds(s);
        if (!ends) continue;
        const [a, b] = ends;
        const [cx, cy] = this.ctrl(a.x, a.y, b.x, b.y, s.bend, 0);
        const glow = Math.max(a.glow || 0, s.agent ? this.agents[s.agent].flash : b.glow || 0);
        const rgb = s.agent ? this.agents[s.agent].rgb : a.rgb;
        c.strokeStyle = rgba(rgb, (s.agent ? 0.22 : 0.13) + glow * 0.35);
        c.beginPath(); c.moveTo(a.x, a.y); c.quadraticCurveTo(cx, cy, b.x, b.y); c.stroke();
      }

      // 2. memory neurons
      for (const m of this.memory) {
        c.fillStyle = rgba(m.rgb, 0.35 + m.glow * 0.6);
        c.beginPath(); c.arc(m.x, m.y, m.r + m.glow * 2, 0, TAU); c.fill();
        if (m.glow > 0.1) {
          c.fillStyle = rgba(m.rgb, m.glow * 0.15);
          c.beginPath(); c.arc(m.x, m.y, 8 * m.glow + 3, 0, TAU); c.fill();
        }
      }

      // 3. sparks travelling through memory
      for (const sp of this.sparks) {
        const ends = this.strandEnds(sp.s);
        if (!ends) continue;
        let [a, b] = ends;
        if (sp.rev) [a, b] = [b, a];
        const bend = sp.rev ? -sp.s.bend : sp.s.bend;
        const [cx, cy] = this.ctrl(a.x, a.y, b.x, b.y, bend, 0);
        const rgb = a.rgb || b.rgb;
        for (let k = 0; k < 5; k++) {
          const tt = sp.t - k * 0.04;
          if (tt < 0) break;
          const [x, y] = this.qpt(a.x, a.y, cx, cy, b.x, b.y, tt);
          c.fillStyle = rgba(rgb, (0.7 - k * 0.13) * sp.bright);
          c.beginPath(); c.arc(x, y, (this.compact ? 1.4 : 1.9) - k * 0.25, 0, TAU); c.fill();
        }
      }

      // 4. agent links (glowing strings)
      for (const l of this.links) {
        const g = this.linkGeom(l);
        if (!g) continue;
        const { A, B, cx, cy } = g;
        const active = A.status === "working" || B.status === "working";
        if (l.hidden && l.heat < 0.05) continue;
        const sel = this.selected && (l.a === this.selected || l.b === this.selected);
        const base = (l.a === "master" ? 0.22 : 0.16) + (active ? 0.08 : 0) + (sel ? 0.2 : 0);
        const grad = c.createLinearGradient(A.x, A.y, B.x, B.y);
        grad.addColorStop(0, rgba(A.rgb, base + l.heat * 0.6));
        grad.addColorStop(1, rgba(B.rgb, base + l.heat * 0.6));
        c.strokeStyle = grad;
        c.lineWidth = (this.compact ? 1.2 : 1.8) + l.heat * (this.compact ? 2 : 3.5);
        if (l.heat > 0.05) { c.shadowColor = rgba(mix(A.rgb, B.rgb, 0.5), 0.6 * l.heat); c.shadowBlur = 16 * l.heat; }
        c.beginPath(); c.moveTo(A.x, A.y); c.quadraticCurveTo(cx, cy, B.x, B.y); c.stroke();
        c.shadowBlur = 0;
        // a second, finer "double helix" strand for depth
        if (!this.compact) {
          const [cx2, cy2] = this.ctrl(A.x, A.y, B.x, B.y, l.bend * -0.4, Math.sin(this.t * 0.9 + A.x) * 0.04);
          c.strokeStyle = rgba(mix(A.rgb, B.rgb, 0.5), 0.08 + l.heat * 0.25);
          c.lineWidth = 1;
          c.setLineDash([2, 6]);
          c.lineDashOffset = -this.t * 20;
          c.beginPath(); c.moveTo(A.x, A.y); c.quadraticCurveTo(cx2, cy2, B.x, B.y); c.stroke();
          c.setLineDash([]);
        }
      }

      // 5. pulses (work moving between agents)
      for (const p of this.pulses) {
        if (p.t < 0) continue;
        const g = this.linkGeom(p.link);
        if (!g) continue;
        let { A, B, cx, cy } = g;
        let t = p.t;
        if (p.link.a !== p.from) t = 1 - t; // travelling the other way
        const dir = p.link.a === p.from ? -1 : 1;
        const tail = this.compact ? 10 : 18;
        for (let k = tail; k >= 0; k--) {
          const tt = t + dir * k * 0.012;
          if (tt < 0 || tt > 1) continue;
          const [x, y] = this.qpt(A.x, A.y, cx, cy, B.x, B.y, tt);
          const col = mix(p.rgb, p.rgb2, p.t);
          const f = 1 - k / tail;
          c.fillStyle = rgba(col, f * 0.9);
          c.beginPath(); c.arc(x, y, (this.compact ? 1.5 : 2.5) + f * (this.compact ? 2 : 3.5), 0, TAU); c.fill();
        }
        const [hx, hy] = this.qpt(A.x, A.y, cx, cy, B.x, B.y, t);
        const col = mix(p.rgb, p.rgb2, p.t);
        const halo = c.createRadialGradient(hx, hy, 0, hx, hy, this.compact ? 12 : 22);
        halo.addColorStop(0, "rgba(255,255,255,1)");
        halo.addColorStop(0.25, rgba(col, 0.8));
        halo.addColorStop(1, rgba(col, 0));
        c.fillStyle = halo;
        c.beginPath(); c.arc(hx, hy, this.compact ? 12 : 22, 0, TAU); c.fill();
      }

      // 6. ripples
      for (const r of this.ripples) {
        c.strokeStyle = rgba(r.rgb, r.a);
        c.lineWidth = 2;
        c.beginPath(); c.arc(r.x, r.y, r.r, 0, TAU); c.stroke();
      }

      // 7. agent nodes
      for (const key in this.agents) this.drawAgent(this.agents[key]);
    }

    drawAgent(a) {
      const c = this.ctx;
      const hov = this.hover === a.key, sel = this.selected === a.key;
      const breathe = a.status === "working" ? Math.sin(this.t * 3 + a.x) * 0.06 : 0;
      const r = a.r * (1 + breathe + (hov ? 0.12 : 0) + a.flash * 0.15);
      const dim = a.status === "standby" || a.status === "paused";

      // outer aura
      const aura = c.createRadialGradient(a.x, a.y, r * 0.5, a.x, a.y, r * (2.6 + a.flash));
      aura.addColorStop(0, rgba(a.rgb, (dim ? 0.12 : 0.28) + a.flash * 0.3));
      aura.addColorStop(1, rgba(a.rgb, 0));
      c.fillStyle = aura;
      c.beginPath(); c.arc(a.x, a.y, r * (2.6 + a.flash), 0, TAU); c.fill();

      // glass orb
      c.shadowColor = rgba(a.rgb, dim ? 0.2 : 0.55);
      c.shadowBlur = this.compact ? 8 : 18;
      const orb = c.createRadialGradient(a.x - r * 0.35, a.y - r * 0.4, r * 0.1, a.x, a.y, r);
      const light = mix(a.rgb, [255, 255, 255], 0.55);
      orb.addColorStop(0, rgba([255, 255, 255], 1));
      orb.addColorStop(0.35, rgba(light, 1));
      orb.addColorStop(1, rgba(dim ? mix(a.rgb, [203, 213, 225], 0.5) : a.rgb, 1));
      c.fillStyle = orb;
      c.beginPath(); c.arc(a.x, a.y, r, 0, TAU); c.fill();
      c.shadowBlur = 0;

      // status ring
      const ringR = r + (this.compact ? 4 : 7);
      c.lineWidth = this.compact ? 1.5 : 2.2;
      if (a.status === "working") {
        c.strokeStyle = rgba(a.rgb, 0.9);
        const start = this.t * 2.2 + a.x;
        c.beginPath(); c.arc(a.x, a.y, ringR, start, start + TAU * 0.3); c.stroke();
        c.beginPath(); c.arc(a.x, a.y, ringR, start + Math.PI, start + Math.PI + TAU * 0.3); c.stroke();
      } else if (a.status === "awaiting_approval") {
        c.strokeStyle = `rgba(245,158,11,${0.55 + Math.sin(this.t * 4) * 0.35})`;
        c.setLineDash([3, 4]);
        c.beginPath(); c.arc(a.x, a.y, ringR, 0, TAU); c.stroke();
        c.setLineDash([]);
      } else {
        c.strokeStyle = "rgba(148,163,184,.45)";
        c.beginPath(); c.arc(a.x, a.y, ringR, 0, TAU); c.stroke();
      }
      if (sel) {
        c.strokeStyle = rgba(a.rgb, 0.5);
        c.lineWidth = 1;
        c.beginPath(); c.arc(a.x, a.y, ringR + 6, 0, TAU); c.stroke();
      }

      // initials
      c.fillStyle = dim ? "rgba(15,23,42,.6)" : "#fff";
      c.font = `700 ${Math.round(r * (a.key === "master" ? 0.62 : 0.7))}px "Space Grotesk", Inter, sans-serif`;
      c.textAlign = "center"; c.textBaseline = "middle";
      if (!dim) { c.shadowColor = rgba(a.rgb, 0.9); c.shadowBlur = 6; }
      c.fillText(initials(a), a.x, a.y + 1);
      c.shadowBlur = 0;

      // label
      if (!this.compact || hov) {
        const ly = a.y + ringR + (this.compact ? 12 : 18);
        c.font = `600 ${this.compact ? 11 : 13}px Inter, sans-serif`;
        c.fillStyle = "#0f172a";
        c.fillText(a.name, a.x, ly);
        if (!this.compact) {
          const label = { working: "Working", standby: "Standby", awaiting_approval: "Awaiting approval", paused: "Paused" }[a.status] || a.status;
          c.font = "500 11px Inter, sans-serif";
          c.fillStyle = a.status === "working" ? "#16a34a" : a.status === "awaiting_approval" ? "#b45309" : "#64748b";
          c.fillText(label, a.x, ly + 16);
        }
      }
    }
  }

  window.NeuralMap = NeuralMap;
})();
