/*
  NeuralMap: the 3D "brain" of your agency.

  - The Master Agent floats in the middle; the 8 specialist agents orbit it.
  - Hundreds of small "memory" neurons form a brain-shaped cloud, linked by
    thin strings. Sparks of light are always travelling through them.
  - When work moves between agents, call map.fire(from, to) and a bright
    pulse races along the glowing string between them.
  - Drag to spin it, scroll (or pinch) to zoom, click an agent to select it.

  Everything is drawn with plain canvas math, so it needs no extra libraries.
*/
(function () {
  const TAU = Math.PI * 2;
  const ORDER = ["lead_finder", "research", "design", "development", "qa", "sales", "account", "finance"];
  const CODES = { master: "AI", lead_finder: "LF", research: "RE", design: "DS", development: "DV", qa: "QC", sales: "SA", account: "AM", finance: "FI" };
  window.AGENT_CODES = CODES;

  const hexToRgb = (hex) => { const h = (hex || "#6366f1").replace("#", ""); return [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16)); };
  const rgba = (c, a) => `rgba(${c[0]},${c[1]},${c[2]},${Math.max(0, Math.min(1, a))})`;
  const mix = (a, b, t) => [0, 1, 2].map((i) => Math.round(a[i] + (b[i] - a[i]) * t));
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  function rng(seed) { let s = seed >>> 0; return () => ((s = (s * 1664525 + 1013904223) >>> 0) / 4294967296); }
  const add = (a, b) => [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
  const scale = (a, k) => [a[0] * k, a[1] * k, a[2] * k];
  const lerp3 = (a, b, t) => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t];
  const len = (a) => Math.hypot(a[0], a[1], a[2]);
  function qbez(a, c, b, t) { const u = 1 - t; return [u * u * a[0] + 2 * u * t * c[0] + t * t * b[0], u * u * a[1] + 2 * u * t * c[1] + t * t * b[1], u * u * a[2] + 2 * u * t * c[2] + t * t * b[2]]; }

  class NeuralMap {
    constructor(container, opts = {}) {
      this.container = container;
      this.compact = !!opts.compact;
      this.onSelect = opts.onSelect || null;
      this.selected = opts.selected || null;
      this.canvas = document.createElement("canvas");
      this.canvas.style.touchAction = "none";
      container.appendChild(this.canvas);
      this.ctx = this.canvas.getContext("2d");
      this.agents = {};
      this.links = [];
      this.memory = [];
      this.strands = [];
      this.sparks = [];
      this.pulses = [];
      this.ripples = [];
      this.t = 0;
      this.yaw = 0.5;
      this.pitch = -0.32;
      this.dist = this.compact ? 3.3 : 3.6;
      this.spin = 0.14;           // radians per second of gentle auto-rotation
      this.idleUntil = 0;
      this.running = true;
      this.reduced = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

      this.frame = this.frame.bind(this);
      this.ro = new ResizeObserver(() => this.resize());
      this.ro.observe(container);
      this.bindInput();
      this.buildMemory();
      this.setAgents(opts.agents || []);
      this.resize();
      requestAnimationFrame(this.frame);
    }

    destroy() { this.running = false; this.ro.disconnect(); this.canvas.remove(); }

    // ---------- data ----------
    setAgents(list) {
      for (const a of list) {
        const prev = this.agents[a.key];
        this.agents[a.key] = Object.assign(prev || { flash: 0 }, a, { rgb: hexToRgb(a.color) });
      }
      if (!this.links.length && list.length) this.buildLinks();
      this.layout();
    }

    layout() {
      const m = this.agents.master;
      if (m) m.p = [0, 0, 0];
      ORDER.forEach((k, i) => {
        const a = this.agents[k];
        if (!a) return;
        const ang = (i / ORDER.length) * TAU;
        a.p = [Math.cos(ang) * 1.25, Math.sin(ang * 2) * 0.22 + (i % 2 ? 0.18 : -0.18), Math.sin(ang) * 1.25];
      });
      this.tieAgents();
    }

    buildLinks() {
      this.links = [];
      for (const k of ORDER) this.links.push({ a: "master", b: k, heat: 0, lift: 0.35 });
      for (let i = 0; i < ORDER.length; i++) this.links.push({ a: ORDER[i], b: ORDER[(i + 1) % ORDER.length], heat: 0, out: 0.32 });
      this.links.push({ a: "qa", b: "development", heat: 0, out: -0.25, hidden: true });
    }

    buildMemory() {
      const rand = rng(11);
      const count = this.compact ? 110 : 260;
      this.memory = [];
      const palette = [[99, 102, 241], [6, 182, 212], [236, 72, 153], [139, 92, 246]];
      for (let i = 0; i < count; i++) {
        // two hemispheres, like a brain seen from above
        const side = rand() < 0.5 ? -1 : 1;
        let v;
        do { v = [rand() * 2 - 1, rand() * 2 - 1, rand() * 2 - 1]; } while (len(v) > 1);
        const r = Math.pow(len(v), 0.45) / (len(v) || 1);
        v = scale(v, r);
        const p = [side * 0.42 + v[0] * 0.95, v[1] * 0.78, v[2] * 1.25];
        // a fold down the middle
        if (Math.abs(p[0]) < 0.08) p[0] += side * 0.1;
        this.memory.push({ base: scale(p, 1.35), p: scale(p, 1.35), ph: rand() * TAU, amp: 0.02 + rand() * 0.04, r: 0.7 + rand() * 1.3, rgb: palette[Math.floor(rand() * palette.length)], glow: 0 });
      }
      this.strands = [];
      for (let i = 0; i < this.memory.length; i++) {
        const near = [];
        for (let j = 0; j < this.memory.length; j++) {
          if (i === j) continue;
          const d = len(add(this.memory[i].base, scale(this.memory[j].base, -1)));
          if (d < 0.5) near.push([d, j]);
        }
        near.sort((x, y) => x[0] - y[0]);
        for (const [, j] of near.slice(0, 3)) if (j > i) this.strands.push({ a: i, b: j });
      }
      this.sparks = [];
    }

    tieAgents() {
      this.strands = this.strands.filter((s) => !s.agent);
      for (const key in this.agents) {
        const ag = this.agents[key];
        if (!ag.p) continue;
        const near = this.memory.map((m, i) => [len(add(m.base, scale(ag.p, -1))), i]).sort((x, y) => x[0] - y[0]);
        for (const [, i] of near.slice(0, key === "master" ? 7 : 4)) this.strands.push({ a: i, agent: key });
      }
    }

    resize() {
      const r = this.container.getBoundingClientRect();
      if (!r.width || !r.height) return;
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      this.w = r.width; this.h = r.height;
      this.canvas.width = Math.round(r.width * dpr);
      this.canvas.height = Math.round(r.height * dpr);
      this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      this.focal = Math.min(this.w * 0.95, this.h * (this.compact ? 1.55 : 1.35));
    }

    // ---------- camera ----------
    project(p) {
      const cy = Math.cos(this.yaw), sy = Math.sin(this.yaw), cp = Math.cos(this.pitch), sp = Math.sin(this.pitch);
      const x1 = p[0] * cy - p[2] * sy, z1 = p[0] * sy + p[2] * cy;
      const y2 = p[1] * cp - z1 * sp, z2 = p[1] * sp + z1 * cp;
      const z = z2 + this.dist;
      const k = this.focal / Math.max(0.3, z);
      return { x: this.w / 2 + x1 * k, y: this.h / 2 + (this.compact ? 0 : 18) + y2 * k, z, k, fog: clamp(1.25 - (z - this.dist + 1.6) / 3.4, 0.25, 1) };
    }

    bindInput() {
      const c = this.canvas;
      let down = null;
      c.addEventListener("pointerdown", (e) => { down = { x: e.clientX, y: e.clientY, yaw: this.yaw, pitch: this.pitch, moved: false }; c.setPointerCapture(e.pointerId); });
      c.addEventListener("pointermove", (e) => {
        if (down) {
          const dx = e.clientX - down.x, dy = e.clientY - down.y;
          if (Math.abs(dx) + Math.abs(dy) > 4) down.moved = true;
          this.yaw = down.yaw + dx * 0.008;
          this.pitch = clamp(down.pitch + dy * 0.006, -1.2, 1.2);
          this.idleUntil = performance.now() + 4000;
          c.style.cursor = "grabbing";
        } else {
          this.hover = this.hit(e);
          c.style.cursor = this.hover && this.onSelect ? "pointer" : "grab";
        }
      });
      c.addEventListener("pointerup", (e) => {
        if (down && !down.moved) { const k = this.hit(e); if (k && this.onSelect) { this.selected = k; this.onSelect(k); } }
        down = null; c.style.cursor = "grab";
      });
      c.addEventListener("pointerleave", () => { this.hover = null; });
      if (!this.compact) {
        c.addEventListener("wheel", (e) => { e.preventDefault(); this.dist = clamp(this.dist + e.deltaY * 0.002, 2.4, 6); this.idleUntil = performance.now() + 4000; }, { passive: false });
      }
    }

    hit(e) {
      const r = this.canvas.getBoundingClientRect();
      const x = e.clientX - r.left, y = e.clientY - r.top;
      let best = null, bestZ = Infinity;
      for (const key in this.agents) {
        const a = this.agents[key];
        if (!a.s) continue;
        if (Math.hypot(a.s.x - x, a.s.y - y) < a.s.r + 8 && a.s.z < bestZ) { best = key; bestZ = a.s.z; }
      }
      return best;
    }

    // ---------- events ----------
    fire(from, to) {
      if (!this.agents[from] || !this.agents[to]) return;
      const find = (f, t) => this.links.find((l) => (l.a === f && l.b === t) || (l.a === t && l.b === f));
      const route = find(from, to) || from === "master" || to === "master" ? [[from, to]] : [[from, "master"], ["master", to]];
      route.forEach(([f, t], i) => {
        const link = find(f, t);
        if (link) this.pulses.push({ link, from: f, to: t, t: -i * 0.9, speed: 0.7 + Math.random() * 0.2, rgb: this.agents[f].rgb, rgb2: this.agents[t].rgb });
      });
      this.agents[from].flash = 1;
      for (let i = 0; i < 6; i++) this.spawnSpark(this.agents[from]);
    }

    spawnSpark(near) {
      if (!this.strands.length) return;
      let s;
      if (near) { const c = this.strands.filter((x) => x.agent === near.key); s = c[Math.floor(Math.random() * c.length)]; }
      s = s || this.strands[Math.floor(Math.random() * this.strands.length)];
      this.sparks.push({ s, t: 0, speed: 0.5 + Math.random() * 0.8, rev: !near && Math.random() < 0.5, bright: near ? 1 : 0.65 });
    }

    linkCurve(l) {
      const A = this.agents[l.a], B = this.agents[l.b];
      if (!A || !B || !A.p || !B.p) return null;
      const mid = lerp3(A.p, B.p, 0.5);
      let c;
      if (l.lift) c = add(mid, [0, l.lift * (l.b.length % 2 ? 1 : -1), 0]);
      else { const m = len(mid) || 1; c = add(mid, scale(mid, (l.out || 0) / m)); }
      const wob = this.reduced ? 0 : Math.sin(this.t * 0.7 + A.p[0] * 3) * 0.04;
      c = add(c, [0, wob, 0]);
      return { A, B, c };
    }

    // ---------- loop ----------
    frame(ts) {
      if (!this.running) return;
      requestAnimationFrame(this.frame);
      if (document.hidden || !this.w) return;
      const dt = Math.min(0.05, ((ts || 0) - (this.last || ts || 0)) / 1000) || 0.016;
      this.last = ts;
      if (!this.reduced) {
        this.t += dt;
        if (performance.now() > this.idleUntil) this.yaw += this.spin * dt;
      }
      this.update(dt);
      this.draw();
    }

    update(dt) {
      for (const m of this.memory) {
        const w = Math.sin(this.t * 0.8 + m.ph) * m.amp;
        m.p = [m.base[0] + w, m.base[1] + Math.cos(this.t * 0.6 + m.ph) * m.amp, m.base[2] - w];
        m.glow *= 0.94;
      }
      if (!this.reduced && this.sparks.length < (this.compact ? 14 : 34) && Math.random() < 0.6) this.spawnSpark();
      for (const sp of this.sparks) sp.t += dt * sp.speed;
      this.sparks = this.sparks.filter((sp) => {
        if (sp.t < 1) return true;
        if (!sp.s.agent) this.memory[sp.rev ? sp.s.a : sp.s.b].glow = 1;
        return false;
      });
      for (const p of this.pulses) { p.t += dt * p.speed; if (p.t >= 0) p.link.heat = Math.min(1, p.link.heat + dt * 3); }
      this.pulses = this.pulses.filter((p) => {
        if (p.t < 1) return true;
        const d = this.agents[p.to];
        d.flash = 1;
        this.ripples.push({ key: p.to, r: 0, a: 0.7, rgb: d.rgb });
        for (let i = 0; i < 4; i++) this.spawnSpark(d);
        return false;
      });
      for (const l of this.links) l.heat *= 0.985;
      for (const k in this.agents) this.agents[k].flash *= 0.94;
      for (const r of this.ripples) { r.r += dt * 55; r.a -= dt * 0.75; }
      this.ripples = this.ripples.filter((r) => r.a > 0);
    }

    draw() {
      const c = this.ctx;
      c.clearRect(0, 0, this.w, this.h);
      c.lineCap = "round";
      const P = this.memory.map((m) => this.project(m.p));
      for (const key in this.agents) { const a = this.agents[key]; if (a.p) a.s = this.project(a.p); }

      // orbit rings (futuristic guides)
      this.drawRing(1.25, 0, "rgba(99,102,241,.16)");
      if (!this.compact) this.drawRing(1.62, 0.5, "rgba(6,182,212,.1)");

      // memory strands
      c.lineWidth = this.compact ? 0.6 : 0.8;
      for (const s of this.strands) {
        const a = P[s.a];
        const b = s.agent ? this.agents[s.agent].s : P[s.b];
        if (!a || !b) continue;
        const m = this.memory[s.a];
        const glow = Math.max(m.glow, s.agent ? this.agents[s.agent].flash : this.memory[s.b].glow);
        const rgb = s.agent ? this.agents[s.agent].rgb : m.rgb;
        c.strokeStyle = rgba(rgb, ((s.agent ? 0.22 : 0.15) + glow * 0.4) * Math.min(a.fog, b.fog));
        c.beginPath(); c.moveTo(a.x, a.y); c.lineTo(b.x, b.y); c.stroke();
      }
      // memory neurons
      for (let i = 0; i < this.memory.length; i++) {
        const m = this.memory[i], p = P[i];
        const r = (m.r + m.glow * 2) * p.k / 260;
        c.fillStyle = rgba(m.rgb, (0.35 + m.glow * 0.6) * p.fog);
        c.beginPath(); c.arc(p.x, p.y, Math.max(0.6, r), 0, TAU); c.fill();
        if (m.glow > 0.15) { c.fillStyle = rgba(m.rgb, m.glow * 0.15 * p.fog); c.beginPath(); c.arc(p.x, p.y, r * 4 + 3, 0, TAU); c.fill(); }
      }
      // sparks
      for (const sp of this.sparks) {
        const a = this.memory[sp.s.a].p;
        const b = sp.s.agent ? this.agents[sp.s.agent].p : this.memory[sp.s.b].p;
        if (!b) continue;
        const [from, to] = sp.rev ? [b, a] : [a, b];
        const rgb = this.memory[sp.s.a].rgb;
        for (let k = 0; k < 4; k++) {
          const tt = sp.t - k * 0.05;
          if (tt < 0) break;
          const q = this.project(lerp3(from, to, tt));
          c.fillStyle = rgba(rgb, (0.75 - k * 0.17) * sp.bright * q.fog);
          c.beginPath(); c.arc(q.x, q.y, Math.max(0.6, (2.2 - k * 0.4) * q.k / 300), 0, TAU); c.fill();
        }
      }
      // agent links
      for (const l of this.links) {
        if (l.hidden && l.heat < 0.05) continue;
        const g = this.linkCurve(l);
        if (!g) continue;
        const pts = [];
        for (let i = 0; i <= 18; i++) pts.push(this.project(qbez(g.A.p, g.c, g.B.p, i / 18)));
        const sel = this.selected && (l.a === this.selected || l.b === this.selected);
        const active = g.A.status === "working" || g.B.status === "working";
        const base = (l.a === "master" ? 0.26 : 0.18) + (active ? 0.08 : 0) + (sel ? 0.25 : 0);
        const fog = (pts[0].fog + pts[18].fog) / 2;
        const grad = c.createLinearGradient(pts[0].x, pts[0].y, pts[18].x, pts[18].y);
        grad.addColorStop(0, rgba(g.A.rgb, (base + l.heat * 0.6) * fog));
        grad.addColorStop(1, rgba(g.B.rgb, (base + l.heat * 0.6) * fog));
        c.strokeStyle = grad;
        c.lineWidth = ((this.compact ? 1.1 : 1.6) + l.heat * (this.compact ? 2 : 3.5)) * (0.6 + fog * 0.5);
        if (l.heat > 0.05) { c.shadowColor = rgba(mix(g.A.rgb, g.B.rgb, 0.5), 0.6 * l.heat); c.shadowBlur = 16 * l.heat; }
        c.beginPath(); c.moveTo(pts[0].x, pts[0].y);
        for (let i = 1; i < pts.length; i++) c.lineTo(pts[i].x, pts[i].y);
        c.stroke();
        c.shadowBlur = 0;
      }
      // pulses
      for (const p of this.pulses) {
        if (p.t < 0) continue;
        const g = this.linkCurve(p.link);
        if (!g) continue;
        const forward = p.link.a === p.from;
        const tail = this.compact ? 9 : 16;
        const col = mix(p.rgb, p.rgb2, p.t);
        for (let k = tail; k >= 0; k--) {
          const tt = p.t - k * 0.013;
          if (tt < 0) continue;
          const q = this.project(qbez(g.A.p, g.c, g.B.p, forward ? tt : 1 - tt));
          const f = 1 - k / tail;
          c.fillStyle = rgba(col, f * 0.9 * q.fog);
          c.beginPath(); c.arc(q.x, q.y, ((this.compact ? 1.4 : 2.2) + f * (this.compact ? 2 : 3.4)) * q.k / 320, 0, TAU); c.fill();
        }
        const h = this.project(qbez(g.A.p, g.c, g.B.p, forward ? p.t : 1 - p.t));
        const R = (this.compact ? 12 : 22) * h.k / 320;
        const halo = c.createRadialGradient(h.x, h.y, 0, h.x, h.y, R);
        halo.addColorStop(0, "rgba(255,255,255,1)"); halo.addColorStop(0.25, rgba(col, 0.85)); halo.addColorStop(1, rgba(col, 0));
        c.fillStyle = halo; c.beginPath(); c.arc(h.x, h.y, R, 0, TAU); c.fill();
      }
      // agents, far ones first
      const list = Object.values(this.agents).filter((a) => a.s).sort((x, y) => y.s.z - x.s.z);
      for (const a of list) this.drawAgent(a);
      for (const r of this.ripples) {
        const a = this.agents[r.key];
        if (!a || !a.s) continue;
        c.strokeStyle = rgba(r.rgb, r.a);
        c.lineWidth = 2;
        c.beginPath(); c.arc(a.s.x, a.s.y, a.s.r + r.r, 0, TAU); c.stroke();
      }
    }

    drawRing(radius, tilt, color) {
      const c = this.ctx;
      c.strokeStyle = color; c.lineWidth = 1; c.setLineDash([3, 6]);
      c.beginPath();
      for (let i = 0; i <= 72; i++) {
        const a = (i / 72) * TAU;
        const q = this.project([Math.cos(a) * radius, Math.sin(a) * radius * Math.sin(tilt), Math.sin(a) * radius * Math.cos(tilt)]);
        i ? c.lineTo(q.x, q.y) : c.moveTo(q.x, q.y);
      }
      c.stroke(); c.setLineDash([]);
    }

    drawAgent(a) {
      const c = this.ctx, s = a.s;
      const hov = this.hover === a.key, sel = this.selected === a.key;
      const dim = a.status === "standby" || a.status === "paused";
      const baseR = (a.key === "master" ? (this.compact ? 22 : 36) : (this.compact ? 12 : 22)) * s.k / (this.focal / this.dist);
      const breathe = a.status === "working" && !this.reduced ? Math.sin(this.t * 3 + a.p[0] * 5) * 0.06 : 0;
      const r = baseR * (1 + breathe + (hov ? 0.12 : 0) + a.flash * 0.15);
      s.r = r;
      const fog = 0.55 + s.fog * 0.45;

      const aura = c.createRadialGradient(s.x, s.y, r * 0.5, s.x, s.y, r * (2.7 + a.flash));
      aura.addColorStop(0, rgba(a.rgb, ((dim ? 0.12 : 0.3) + a.flash * 0.3) * fog));
      aura.addColorStop(1, rgba(a.rgb, 0));
      c.fillStyle = aura; c.beginPath(); c.arc(s.x, s.y, r * (2.7 + a.flash), 0, TAU); c.fill();

      c.globalAlpha = fog;
      c.shadowColor = rgba(a.rgb, dim ? 0.2 : 0.55); c.shadowBlur = this.compact ? 8 : 18;
      const orb = c.createRadialGradient(s.x - r * 0.35, s.y - r * 0.4, r * 0.1, s.x, s.y, r);
      orb.addColorStop(0, "#fff");
      orb.addColorStop(0.35, rgba(mix(a.rgb, [255, 255, 255], 0.55), 1));
      orb.addColorStop(1, rgba(dim ? mix(a.rgb, [203, 213, 225], 0.5) : a.rgb, 1));
      c.fillStyle = orb; c.beginPath(); c.arc(s.x, s.y, r, 0, TAU); c.fill();
      c.shadowBlur = 0;

      const ringR = r + (this.compact ? 4 : 7);
      c.lineWidth = this.compact ? 1.5 : 2.2;
      if (a.status === "working") {
        c.strokeStyle = rgba(a.rgb, 0.9);
        const st = this.t * 2.2 + a.p[0] * 4;
        c.beginPath(); c.arc(s.x, s.y, ringR, st, st + TAU * 0.3); c.stroke();
        c.beginPath(); c.arc(s.x, s.y, ringR, st + Math.PI, st + Math.PI + TAU * 0.3); c.stroke();
      } else if (a.status === "awaiting_approval") {
        c.strokeStyle = `rgba(245,158,11,${0.55 + Math.sin(this.t * 4) * 0.35})`;
        c.setLineDash([3, 4]); c.beginPath(); c.arc(s.x, s.y, ringR, 0, TAU); c.stroke(); c.setLineDash([]);
      } else {
        c.strokeStyle = "rgba(148,163,184,.45)"; c.beginPath(); c.arc(s.x, s.y, ringR, 0, TAU); c.stroke();
      }
      if (sel) { c.strokeStyle = rgba(a.rgb, 0.55); c.lineWidth = 1; c.beginPath(); c.arc(s.x, s.y, ringR + 6, 0, TAU); c.stroke(); }

      c.fillStyle = dim ? "rgba(15,23,42,.6)" : "#fff";
      c.font = `700 ${Math.max(8, Math.round(r * (a.key === "master" ? 0.62 : 0.7)))}px "Space Grotesk", Inter, sans-serif`;
      c.textAlign = "center"; c.textBaseline = "middle";
      if (!dim) { c.shadowColor = rgba(a.rgb, 0.9); c.shadowBlur = 6; }
      c.fillText(CODES[a.key] || a.name.slice(0, 2).toUpperCase(), s.x, s.y + 1);
      c.shadowBlur = 0;

      if (!this.compact || hov) {
        const ly = s.y + ringR + (this.compact ? 12 : 16);
        c.font = `600 ${this.compact ? 11 : 13}px Inter, sans-serif`;
        c.fillStyle = "#0f172a";
        c.fillText(a.name, s.x, ly);
        if (!this.compact) {
          const label = { working: "Working", standby: "Standby", awaiting_approval: "Awaiting approval", paused: "Paused" }[a.status] || a.status;
          c.font = "500 11px Inter, sans-serif";
          c.fillStyle = a.status === "working" ? "#16a34a" : a.status === "awaiting_approval" ? "#b45309" : "#64748b";
          c.fillText(label, s.x, ly + 15);
        }
      }
      c.globalAlpha = 1;
    }
  }

  window.NeuralMap = NeuralMap;
})();
