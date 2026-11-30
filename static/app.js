/* WebTheory Command Center: the dashboard in your browser.
   Talks to app.py through small JSON requests (/api/...). */
(function () {
  "use strict";

  // ---------- tiny helpers ----------
  const $ = (sel, el = document) => el.querySelector(sel);
  const $$ = (sel, el = document) => Array.from(el.querySelectorAll(sel));
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const money = (n, cents = false) => "$" + Number(n || 0).toLocaleString("en-US", { minimumFractionDigits: cents ? 2 : 0, maximumFractionDigits: cents ? 2 : 0 });
  const num = (n) => Number(n || 0).toLocaleString("en-US");

  async function api(method, path, body) {
    const res = await fetch("/api/" + path, {
      method,
      headers: body ? { "Content-Type": "application/json" } : {},
      body: body ? JSON.stringify(body) : undefined,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || "Something went wrong");
    return data;
  }

  function timeAgo(iso) {
    if (!iso) return "";
    const s = (Date.now() - new Date(iso).getTime()) / 1000;
    if (s < 45) return "just now";
    if (s < 3600) return Math.round(s / 60) + "m ago";
    if (s < 86400) return Math.round(s / 3600) + "h ago";
    if (s < 86400 * 30) return Math.round(s / 86400) + "d ago";
    return new Date(iso).toLocaleDateString("en-US", { month: "short", day: "numeric" });
  }
  const shortDate = (d) => new Date(d + (d.length === 10 ? "T12:00:00" : "")).toLocaleDateString("en-US", { month: "short", day: "numeric" });

  function toast(msg) {
    const t = $("#toast");
    t.textContent = msg;
    t.classList.add("show");
    clearTimeout(toast._t);
    toast._t = setTimeout(() => t.classList.remove("show"), 2600);
  }

  const STAGES = [
    ["discovered", "Discovered"], ["qualified", "Qualified"], ["demo", "Demo created"],
    ["contacted", "Contacted"], ["converted", "Converted"],
  ];
  const STAGE_LABEL = Object.fromEntries(STAGES);
  const STATUS_LABEL = { working: "Working", standby: "Standby", awaiting_approval: "Awaiting approval", paused: "Paused" };
  const SITE_STATUS = { draft: "Draft", in_review: "In review", ready: "Ready to show", live: "Live" };
  const badge = (cls, label) => `<span class="badge ${esc(cls)}">${esc(label)}</span>`;
  function agentInitials(a) { return (window.AGENT_CODES || {})[a.key] || a.name.slice(0, 2).toUpperCase(); }

  // ---------- global state ----------
  const state = {
    agents: [],
    agentsByKey: {},
    lastEventId: 0,
    live: true,
    maps: [],           // NeuralMap instances on screen
    feeds: [],          // feed containers on screen
    selectedAgent: "master",
    leadFilter: { stage: "", q: "" },
  };
  try { state.live = localStorage.getItem("acc-live") !== "off"; } catch (e) { /* storage unavailable */ }

  function setAgents(list) {
    state.agents = list;
    state.agentsByKey = Object.fromEntries(list.map((a) => [a.key, a]));
    state.maps.forEach((m) => m.setAgents(list));
  }

  function clearScreen() {
    state.maps.forEach((m) => m.destroy());
    state.maps = [];
    state.feeds = [];
  }

  // ---------- router ----------
  const routes = { overview: renderOverview, leads: renderLeads, websites: renderWebsites, map: renderMap, sales: renderSales, agents: renderAgents, finances: renderFinances };
  async function route() {
    const tab = (location.hash.replace("#", "") || "overview").split("?")[0];
    const agentKey = tab.startsWith("agent/") ? tab.slice(6) : null;
    const fn = agentKey ? (view) => renderAgentPage(view, agentKey) : routes[tab] || renderOverview;
    const activeTab = agentKey ? "agents" : routes[tab] ? tab : "overview";
    $$("#tabs a").forEach((a) => a.classList.toggle("active", a.dataset.tab === activeTab));
    clearScreen();
    const view = $("#view");
    view.innerHTML = "";
    try {
      await fn(view);
    } catch (e) {
      view.innerHTML = `<div class="card empty">Could not load this page: ${esc(e.message)}.<br>Is <code>python3 app.py</code> still running in Terminal?</div>`;
    }
    window.scrollTo(0, 0);
  }
  window.addEventListener("hashchange", () => { closeDrawer(); state.mapView = null; route(); });

  // ---------- live feed + simulation ----------
  function feedItem(ev) {
    const f = state.agentsByKey[ev.from_agent] || { name: ev.from_agent, color: "#94a3b8" };
    const t = state.agentsByKey[ev.to_agent] || { name: ev.to_agent, color: "#94a3b8" };
    return `<div class="feed-item">
      <div class="who"><i style="background:${esc(f.color)}"></i>${esc(f.name.replace(" Agent", ""))}<span class="muted">→</span><i style="background:${esc(t.color)}"></i>${esc(t.name.replace(" Agent", ""))}</div>
      <div class="msg">${esc(ev.message)}</div>
      <div class="time" data-ts="${esc(ev.created_at)}">${timeAgo(ev.created_at)}</div>
    </div>`;
  }
  function mountFeed(el, events) {
    el.innerHTML = events.length ? events.map(feedItem).join("") : `<div class="empty">No activity yet</div>`;
    state.feeds.push(el);
  }
  function pushEvents(events) {
    if (!events.length) return;
    events.sort((a, b) => a.id - b.id);
    for (const ev of events) {
      state.lastEventId = Math.max(state.lastEventId, ev.id);
      state.maps.forEach((m) => m.fire(ev.from_agent, ev.to_agent));
      state.feeds.forEach((f) => {
        $(".empty", f)?.remove();
        f.insertAdjacentHTML("afterbegin", feedItem(ev));
        while (f.children.length > 30) f.lastElementChild.remove();
      });
    }
  }

  async function tick() {
    try {
      if (state.live && !document.hidden) await api("POST", "agents/simulate");
      const evs = await api("GET", "events?after=" + state.lastEventId);
      pushEvents(evs);
      if (evs.length) {
        setAgents(await api("GET", "agents"));
        refreshAgentWidgets();
      }
      $$(".time[data-ts]").forEach((el) => (el.textContent = timeAgo(el.dataset.ts)));
    } catch (e) { /* server might be restarting */ }
  }
  setInterval(tick, 3500);

  const livePill = $("#livePill");
  function paintLive() { livePill.classList.toggle("off", !state.live); livePill.lastChild.textContent = state.live ? "Live" : "Paused"; }
  livePill.addEventListener("click", () => setLive(!state.live));
  function setLive(on) {
    state.live = on;
    try { localStorage.setItem("acc-live", on ? "on" : "off"); } catch (e) { /* ignore */ }
    paintLive();
    $$("[data-live-toggle]").forEach((b) => (b.textContent = on ? "Pause simulation" : "Start simulation"));
    toast(on ? "Live agent simulation on" : "Simulation paused");
  }
  paintLive();

  // widgets that show agent status and need refreshing when it changes
  let refreshAgentWidgets = () => {};

  // ---------- drawer & modal ----------
  function openDrawer(html) {
    const d = $("#drawer");
    $(".drawer-panel", d).innerHTML = html;
    d.classList.add("open");
    d.setAttribute("aria-hidden", "false");
    return $(".drawer-panel", d);
  }
  function closeDrawer() { $("#drawer").classList.remove("open"); $("#drawer").setAttribute("aria-hidden", "true"); }
  function openModal(html) {
    const m = $("#modal");
    $(".modal-card", m).innerHTML = html;
    m.classList.add("open");
    m.setAttribute("aria-hidden", "false");
    return $(".modal-card", m);
  }
  function closeModal() { $("#modal").classList.remove("open"); $("#modal").setAttribute("aria-hidden", "true"); }

  // A pop-up form built from a list of fields. Used by every "Edit" button.
  // field: { name, label, type: text|textarea|select|number|date|color|range, value, options: [[value,label]], half: true }
  function formModal({ title, intro, fields, submit = "Save", onSubmit, onDelete }) {
    const input = (f) => {
      const v = f.value ?? "";
      if (f.type === "textarea") return `<textarea class="input" name="${f.name}" rows="${f.rows || 4}">${esc(v)}</textarea>`;
      if (f.type === "select") return `<select class="input" name="${f.name}">${f.options.map(([k, l]) => `<option value="${esc(k)}" ${String(k) === String(v) ? "selected" : ""}>${esc(l)}</option>`).join("")}</select>`;
      if (f.type === "range") return `<div class="range"><input type="range" name="${f.name}" min="0" max="100" value="${esc(v)}" oninput="this.nextElementSibling.textContent=this.value+'%'"><b>${esc(v)}%</b></div>`;
      return `<input class="input" name="${f.name}" type="${f.type || "text"}" value="${esc(v)}" ${f.required ? "required" : ""} ${f.type === "number" ? 'step="0.01" min="0"' : ""} placeholder="${esc(f.placeholder || "")}">`;
    };
    const rows = [];
    for (let i = 0; i < fields.length; i++) {
      const f = fields[i], g = fields[i + 1];
      const cell = (x) => `<label>${esc(x.label)}${input(x)}</label>`;
      if (f.half && g && g.half) { rows.push(`<div class="pair">${cell(f)}${cell(g)}</div>`); i++; }
      else rows.push(cell(f));
    }
    const card = openModal(`
      <h2 style="margin-bottom:${intro ? 6 : 16}px">${esc(title)}</h2>
      ${intro ? `<p class="muted" style="margin:0 0 16px">${esc(intro)}</p>` : ""}
      <form class="form" id="genericForm">
        ${rows.join("")}
        <div class="toolbar" style="justify-content:flex-end">
          ${onDelete ? `<button type="button" class="btn danger" id="formDelete" style="margin-right:auto">🗑 Delete</button>` : ""}
          <button type="button" class="btn" data-close>Cancel</button><button class="btn primary">${esc(submit)}</button>
        </div>
      </form>`);
    $("#genericForm", card).addEventListener("submit", async (e) => {
      e.preventDefault();
      const data = Object.fromEntries(new FormData(e.target));
      try { await onSubmit(data); closeModal(); } catch (err) { toast(err.message); }
    });
    if (onDelete) confirmButton($("#formDelete", card), async () => { await onDelete(); closeModal(); });
    return card;
  }

  // A delete button that asks "Sure?" first, so nothing is removed by accident.
  function confirmButton(btn, action) {
    const label = btn.innerHTML;
    btn.addEventListener("click", async (e) => {
      e.stopPropagation();
      if (btn.dataset.sure !== "1") {
        btn.dataset.sure = "1"; btn.textContent = "Click again to delete";
        setTimeout(() => { btn.dataset.sure = ""; btn.innerHTML = label; }, 3000);
        return;
      }
      try { await action(); } catch (err) { toast(err.message); }
    });
  }
  const editBtn = (attr, id, text = "✏️ Edit") => `<button class="btn small" ${attr}="${id}" title="Edit">${text}</button>`;
  const delBtn = (attr, id) => `<button class="btn small danger" ${attr}="${id}" title="Delete">🗑</button>`;
  document.addEventListener("click", (e) => {
    if (e.target.matches("#drawer [data-close], #drawer [data-close] *")) closeDrawer();
    if (e.target.matches("#modal [data-close], #modal [data-close] *")) closeModal();
  });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") { closeDrawer(); closeModal(); } });

  // ======================================================================
  // OVERVIEW
  // ======================================================================
  async function renderOverview(view) {
    const s = await api("GET", "summary");
    setAgents(s.agents);
    if (!state.lastEventId && s.events.length) state.lastEventId = Math.max(...s.events.map((e) => e.id));
    const k = s.kpis;
    const hour = new Date().getHours();
    const hello = hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";
    const revDelta = k.revenue_last ? Math.round(((k.revenue - k.revenue_last) / k.revenue_last) * 100) : 0;
    const maxP = s.pipeline[0].count || 1;

    view.innerHTML = `
      <div class="page-head">
        <div><h1>${hello}, Dylan</h1><p>Here's what your agency is doing today, ${new Date().toLocaleDateString("en-US", { weekday: "long", month: "long", day: "numeric" })}. Click any number to open and edit it.${areaNote()}</p></div>
        <div class="toolbar">
          ${k.pending_approvals ? `<a class="btn" href="#sales">Review approvals <span class="badge pending">${k.pending_approvals}</span></a>` : ""}
          <button class="btn glow" id="findLeads">Find new leads</button>
        </div>
      </div>
      <div class="grid kpis">
        ${kpi("Leads discovered", num(k.leads), `<b>+${k.new_leads_week}</b> this week`, "#0ea5e9", "🔎", "#leads")}
        ${kpi("Qualified businesses", num(k.qualified), `${Math.round((k.qualified / (k.leads || 1)) * 100)}% of all leads`, "#14b8a6", "✅", "#leads?stage=qualified")}
        ${kpi("Websites built", num(k.websites), "Previews on this Mac", "#8b5cf6", "🖥️", "#websites")}
        ${kpi("Monthly revenue", money(k.revenue), `${revDelta >= 0 ? "<b>+" + revDelta + "%</b>" : revDelta + "%"} vs last month`, "#ec4899", "💸", "#finances")}
      </div>
      <div class="grid two" style="margin-top:18px">
        <section class="card">
          <div class="card-head"><div><h2>Agent activity</h2><div class="sub">Strings light up when work moves between agents</div></div><a class="btn small" href="#agents">Open workspace</a></div>
          <div class="mini-neural workspace" id="miniMap" style="min-height:0"></div>
          <div class="agent-list" id="agentList"></div>
        </section>
        <div class="grid" style="align-content:start">
          <section class="card">
            <div class="card-head"><div><h2>Sales pipeline</h2><div class="sub">Every business that reached each step</div></div><a class="btn small" href="#sales">Open</a></div>
            <div class="funnel">
              ${s.pipeline.map((p, i) => `
                <div class="funnel-row">
                  <div class="lbl">${esc(p.label)}${i ? `<div class="conv">${Math.round((p.count / (s.pipeline[i - 1].count || 1)) * 100)}% of previous</div>` : ""}</div>
                  <div class="funnel-track"><div class="funnel-bar" style="width:0" data-w="${(p.count / maxP) * 100}"></div></div>
                  <div class="cnt">${num(p.count)}</div>
                </div>`).join("")}
            </div>
          </section>
          <section class="card">
            <div class="card-head"><h2>Live feed</h2><span class="sub">Handoffs between agents</span></div>
            <div class="feed" id="feed"></div>
          </section>
        </div>
      </div>`;

    requestAnimationFrame(() => $$(".funnel-bar", view).forEach((b) => (b.style.width = b.dataset.w + "%")));
    state.maps.push(new NeuralMap($("#miniMap"), { agents: s.agents, compact: true, onSelect: (key) => { location.hash = "agent/" + key; } }));
    mountFeed($("#feed"), s.events);

    const paintList = () => {
      $("#agentList").innerHTML = state.agents.map((a) => `
        <div class="agent-row" data-key="${esc(a.key)}">
          <div class="agent-dot ${a.status === "working" ? "on" : ""}" style="background:${esc(a.color)};color:${esc(a.color)}"><span style="color:#fff">${esc(agentInitials(a))}</span></div>
          <div style="min-width:0"><div class="name">${esc(a.name)}</div><div class="task">${esc(a.task || a.role)}</div></div>
          ${badge(a.status, STATUS_LABEL[a.status] || a.status)}
        </div>`).join("");
      $$(".agent-row", view).forEach((r) => r.addEventListener("click", () => { location.hash = "agent/" + r.dataset.key; }));
    };
    paintList();
    refreshAgentWidgets = () => { if ($("#agentList")) paintList(); };

    $("#findLeads").addEventListener("click", (e) => findLeads(e.currentTarget));
  }

  function kpi(label, value, delta, accent, icon, href) {
    const tag = href ? "a" : "div";
    return `<${tag} class="card kpi ${href ? "kpi-link" : ""}" ${href ? `href="${href}" title="Open ${esc(label.toLowerCase())} to edit"` : ""} style="--accent:${accent}">
      <div class="label"><span class="ic" aria-hidden="true">${icon}</span>${esc(label)}</div>
      <div class="value">${value}</div>
      <div class="delta">${delta}</div>
    </${tag}>`;
  }

  // ======================================================================
  // LEADS (CRM)
  // ======================================================================
  async function renderLeads(view) {
    const all = await api("GET", "leads");
    const counts = { "": all.length };
    all.forEach((l) => (counts[l.stage] = (counts[l.stage] || 0) + 1));
    const hashStage = new URLSearchParams(location.hash.split("?")[1] || "").get("stage");
    if (hashStage) state.leadFilter.stage = hashStage;

    view.innerHTML = `
      <div class="page-head">
        <div><h1>Leads</h1><p>Your CRM: every business the agents found, and where it stands.${areaNote()}</p></div>
        <button class="btn primary" id="addLead">+ Add lead</button>
      </div>
      <div class="card">
        <div class="card-head" style="flex-wrap:wrap">
          <div class="chips" id="stageChips">
            ${[["", "All"], ...STAGES].map(([k, l]) => `<button class="chip ${state.leadFilter.stage === k ? "active" : ""}" data-stage="${k}">${l}<span class="n">${counts[k] || 0}</span></button>`).join("")}
          </div>
          <button class="chip email ${state.emailOnly ? "active" : ""}" id="leadEmailOnly" title="Show only businesses with an email (or still being looked up)">✉️ With email only<span class="n">${all.filter((l) => l.email).length}</span></button>
          <input class="input" id="leadSearch" placeholder="Search name, city, type…" value="${esc(state.leadFilter.q)}" style="width:240px">
        </div>
        <div class="table-wrap"><table>
          <thead><tr><th>Business</th><th class="hide-sm">City</th><th class="hide-sm">Contact</th><th>Stage</th><th class="hide-sm">Rating</th><th class="hide-sm">Added</th><th class="num">Actions</th></tr></thead>
          <tbody id="leadRows"></tbody>
        </table></div>
      </div>`;

    const paint = () => {
      const q = state.leadFilter.q.toLowerCase();
      const list = all.filter((l) => (!state.leadFilter.stage || l.stage === state.leadFilter.stage) && keepForEmail(l) &&
        (!q || [l.business, l.city, l.category, l.contact_name].some((v) => (v || "").toLowerCase().includes(q))));
      $("#leadRows").innerHTML = list.length ? list.map((l) => `
        <tr class="clickable" data-id="${l.id}">
          <td><div class="strong">${esc(l.business)}</div><div class="sub">${esc(l.category)} ${kindTag(l)}</div></td>
          <td class="hide-sm">${esc(l.city)}${l.distance != null ? `<div class="sub">${miles(l.distance)} away</div>` : ""}</td>
          <td class="hide-sm"><div>${esc(l.contact_name)}</div><div class="sub">${esc(l.phone)}</div>${emailTag(l)}</td>
          <td>${badge(l.stage, STAGE_LABEL[l.stage])}</td>
          <td class="hide-sm">${l.rating ? "★ " + l.rating : "–"}</td>
          <td class="hide-sm muted">${timeAgo(l.created_at)}</td>
          <td class="num"><div class="row-actions">${editBtn("data-edit-lead", l.id)}${delBtn("data-del-lead", l.id)}</div></td>
        </tr>`).join("") : `<tr><td colspan="7" class="empty">No leads match</td></tr>`;
      $$("#leadRows tr[data-id]").forEach((tr) => tr.addEventListener("click", () => showLead(+tr.dataset.id, () => route())));
      $$("[data-edit-lead]").forEach((b) => b.addEventListener("click", (e) => {
        e.stopPropagation();
        leadForm(all.find((l) => l.id === +b.dataset.editLead), () => route());
      }));
      $$("[data-del-lead]").forEach((b) => confirmButton(b, async () => {
        await api("DELETE", "leads/" + b.dataset.delLead); toast("Lead deleted"); route();
      }));
    };
    paint();

    $$("#stageChips .chip").forEach((c) => c.addEventListener("click", () => {
      state.leadFilter.stage = c.dataset.stage;
      $$("#stageChips .chip").forEach((x) => x.classList.toggle("active", x === c));
      paint();
    }));
    $("#leadSearch").addEventListener("input", (e) => { state.leadFilter.q = e.target.value; paint(); });
    $("#leadEmailOnly").addEventListener("click", (e) => { setEmailOnly(!state.emailOnly); e.currentTarget.classList.toggle("active", state.emailOnly); paint(); });
    $("#addLead").addEventListener("click", () => leadForm(null, () => route()));
  }

  function leadForm(lead, done, preset) {
    const l = lead || preset || {};
    const card = openModal(`
      <h2 style="margin-bottom:16px">${lead ? "Edit lead" : "Add a lead"}</h2>${!lead && preset && preset.lat != null ? `<p class="muted" style="margin:-8px 0 14px">📍 It goes where you clicked on the map.</p>` : ""}
      <form class="form" id="leadForm">
        <label>Business name<input class="input" name="business" required value="${esc(l.business)}"></label>
        <div class="pair">
          <label>Type of business<input class="input" name="category" value="${esc(l.category)}" placeholder="Bakery, Plumbing…"></label>
          <label>City<input class="input" name="city" value="${esc(l.city)}"></label>
        </div>
        <div class="pair">
          <label>Contact name<input class="input" name="contact_name" value="${esc(l.contact_name)}"></label>
          <label>Phone<input class="input" name="phone" value="${esc(l.phone)}"></label>
        </div>
        <div class="pair">
          <label>Email<input class="input" name="email" type="email" value="${esc(l.email)}"></label>
          <label>Stage<select class="input" name="stage">${STAGES.map(([k, v]) => `<option value="${k}" ${l.stage === k ? "selected" : ""}>${v}</option>`).join("")}</select></label>
        </div>
        <label>Address<input class="input" name="address" value="${esc(l.address)}"></label>
        <div class="pair">
          <label>Rating (stars)<input class="input" name="rating" type="number" step="0.1" min="0" max="5" value="${esc(l.rating)}"></label>
          <label>Monthly fee $ (if a customer)<input class="input" name="monthly_fee" type="number" step="1" min="0" value="${esc(l.monthly_fee || 0)}"></label>
        </div>
        <label>Where it was found<input class="input" name="source" value="${esc(l.source)}"></label>
        <label>Notes (private, only you see these)<textarea class="input" name="notes">${esc(l.notes)}</textarea></label>
        <h3 style="font-size:14px;margin:8px 0 -4px">Shown on their website</h3>
        <p class="muted" style="margin:0;font-size:12px">Leave any of these empty and the website uses a good default for this type of business.</p>
        <label>About the business<textarea class="input" name="description" rows="3" placeholder="A short story about the business, in their words">${esc(l.description)}</textarea></label>
        <label>Services (one per line, like "Leak repair - Fast fixes for any leak")<textarea class="input" name="services" rows="4">${esc(l.services)}</textarea></label>
        <label>Opening hours (one line per day, like "Mon: 8:00-17:00" or "Sun: Closed")<textarea class="input" name="hours" rows="7" placeholder="Mon: 9:00-17:00&#10;Tue: 9:00-17:00&#10;…&#10;Sun: Closed">${esc(l.hours)}</textarea></label>
        <div class="toolbar" style="justify-content:flex-end"><button type="button" class="btn" data-close>Cancel</button><button class="btn primary">${lead ? "Save" : "Add lead"}</button></div>
      </form>`);
    $("#leadForm", card).addEventListener("submit", async (e) => {
      e.preventDefault();
      const data = Object.fromEntries(new FormData(e.target));
      data.rating = data.rating === "" ? null : +data.rating;
      data.monthly_fee = +data.monthly_fee || 0;
      try {
        if (lead) await api("PUT", "leads/" + lead.id, data);
        else await api("POST", "leads", preset && preset.lat != null ? { ...data, lat: preset.lat, lng: preset.lng } : data);
        closeModal();
        toast(lead ? "Lead saved" : "Lead added");
        done && done();
      } catch (err) { toast(err.message); }
    });
  }


  // ---------- business info (from the map listing + the Research Agent) ----------
  // Email status: we can only reach businesses by email, so this shows everywhere.
  state.emailOnly = true;
  try { state.emailOnly = localStorage.getItem("acc-email-only") !== "off"; } catch (e) { /* storage unavailable */ }
  const setEmailOnly = (on) => { state.emailOnly = on; try { localStorage.setItem("acc-email-only", on ? "on" : "off"); } catch (e) { /* ignore */ } };
  const lookingForEmail = (l) => !l.email && ["queued", "running"].includes(l.research_status);
  const keepForEmail = (l) => !state.emailOnly || !!l.email || lookingForEmail(l);
  const emailTag = (l) => l.email ? `<span class="em yes" title="${esc(l.email)}">✉️ ${esc(l.email)}</span>`
    : lookingForEmail(l) ? `<span class="em wait">🔍 finding email…</span>`
    : `<span class="em no">no email yet</span>`;
  const RESEARCH_LABEL = { queued: "⏳ Waiting for the Research Agent", running: "🔍 Research Agent is looking this up…", done: "✓ Researched", failed: "⚠️ Research didn't work last time", paused: "⏸ Research paused (Claude Pro limit)" };
  function leadDetails(l) { try { return JSON.parse(l.details || "{}") || {}; } catch (e) { return {}; } }
  // What kind of prospect this is: no website, Facebook only, or an outdated website.
  const KIND = { no_website: ["No website", "k-none"], social_only: ["Facebook only", "k-social"], outdated_site: ["Outdated site", "k-old"],
    has_good_site: ["Has a good site", "k-good"], has_site: ["May have a site", "k-good"] };
  const leadKind = (l) => { const d = leadDetails(l); return d.kind || (d.web_research?.website ? "has_site" : l.osm_id ? "no_website" : null); };
  const kindTag = (l) => { const k = KIND[leadKind(l)]; return k ? `<span class="kind ${k[1]}">${k[0]}</span>` : ""; };
  const leadSite = (l) => { const d = leadDetails(l); return d.website || d.web_research?.website || ""; };
  const emailSource = (l) => { const d = leadDetails(l); return d.web_research?.email_source || d.email_source || ""; };
  const linkOut = (url, label) => url ? `<a href="${esc(/^https?:/i.test(url) ? url : "https://" + url)}" target="_blank" rel="noopener">${esc(label || url)}</a>` : "";
  function businessInfo(l) {
    const d = leadDetails(l), w = d.web_research || {}, m = d.map_listing || {};
    const st = l.research_status || "";
    const row = (k, v) => v ? `<dt>${k}</dt><dd>${v}</dd>` : "";
    const social = [w.facebook && linkOut(w.facebook, "Facebook"), w.instagram && linkOut(w.instagram, "Instagram"), w.yelp && linkOut(w.yelp, "Yelp"), w.google_maps && linkOut(w.google_maps, "Google Maps")].filter(Boolean).join(" · ");
    const mapExtras = ["cuisine", "opening_hours", "description", "operator", "wheelchair", "delivery", "takeaway", "outdoor_seating", "payment:credit_cards", "addr:postcode"]
      .filter((k) => m[k]).map((k) => `${k.replace(/[_:]/g, " ").replace("addr ", "")}: ${m[k]}`).join(" · ");
    const busy = ["queued", "running"].includes(st);
    return `
      <div class="biz-info">
        <div class="biz-head"><h3>Business info</h3>
          <span class="muted">${esc(RESEARCH_LABEL[st] || "Not researched yet")}</span>
          ${busy ? "" : `<button class="btn small ${st === "done" ? "" : "glow"}" id="researchLead">🔍 ${st === "done" ? "Research again" : "Research this business"}</button>`}</div>
        ${(() => { const k = leadKind(l), site = leadSite(l);
          if (k === "outdated_site") return `<div class="biz-warn old">🕰️ Their website is out of date: ${esc((d.site_problems || []).join(", "))}. ${linkOut(site, "See their site")}</div>`;
          if (k === "social_only") return `<div class="biz-warn social">📱 Only a social media page, no real website${site ? ": " + linkOut(site) : ""}</div>`;
          if (k === "has_good_site") return `<div class="biz-warn">⚠️ It already has a working, modern website: ${linkOut(site)}. Probably not a prospect.</div>`;
          if (site) return `<div class="biz-warn">⚠️ It already seems to have a website: ${linkOut(site)}</div>`;
          return ""; })()}
        <dl class="kv">
          ${row("Owner", esc(w.owner || ""))}
          ${row("Reviews", (l.rating ? "★ " + esc(l.rating) : "") + (w.review_count ? ` from ${esc(w.review_count)} reviews` : "") + (w.review_summary ? `<div class="muted">${esc(w.review_summary)}</div>` : ""))}
          ${row("Online", social)}
          ${row("Founded", esc(w.year_founded || ""))}
          ${row("Team size", esc(w.employees || ""))}
          ${row("About", esc(l.description || ""))}
          ${row("Services", l.services ? esc(l.services).replace(/\n/g, "<br>") : "")}
          ${row("Hours", l.hours ? esc(l.hours).replace(/\n/g, "<br>") : "")}
          ${row("Map listing", esc(mapExtras))}
        </dl>
        ${w.sales_notes ? `<div class="biz-pitch"><b>Sales angle:</b> ${esc(w.sales_notes)}</div>` : ""}
        ${Array.isArray(w.sources) && w.sources.length ? `<div class="biz-src">Sources: ${w.sources.slice(0, 6).map((u, i) => linkOut(u, String(i + 1))).join(" ")}${w.confidence ? ` · confidence: ${esc(w.confidence)}` : ""}</div>` : ""}
        ${!busy && st !== "done" ? `<p class="muted" style="font-size:12px;margin:6px 0 0">The Research Agent searches the web for the owner, phone, email, hours, services, reviews and social pages. It uses your Claude Pro limits.</p>` : ""}
      </div>`;
  }
  // Check back until a lead's research has finished, then run done().
  function waitForResearch(id, done) {
    clearInterval(waitForResearch["t" + id]);
    waitForResearch["t" + id] = setInterval(async () => {
      try {
        const l = await api("GET", "leads/" + id);
        if (!["queued", "running"].includes(l.research_status)) { clearInterval(waitForResearch["t" + id]); done(l); }
      } catch (e) { clearInterval(waitForResearch["t" + id]); }
    }, 5000);
  }

  async function showLead(id, onChange) {
    const l = await api("GET", "leads/" + id);
    const site = l.websites[0];
    const panel = openDrawer(`
      <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:10px">
        <div><h2 style="font-size:22px">${esc(l.business)}</h2><div class="muted">${esc(l.category)} · ${esc(l.city)} ${kindTag(l)}</div></div>
        <button class="btn ghost" data-close aria-label="Close">✕</button>
      </div>
      <div class="toolbar" style="margin:16px 0">
        <select class="input" id="stageSel">${STAGES.map(([k, v]) => `<option value="${k}" ${l.stage === k ? "selected" : ""}>${v}</option>`).join("")}</select>
        ${site ? `<a class="btn" href="/preview/${site.id}" target="_blank">Open website preview ↗</a>` : `<button class="btn glow" id="makeSite">Create demo website</button>`}
        <button class="btn" id="editLead">Edit</button>
        <button class="btn" id="askPay">💳 Request payment</button>
      </div>
      <dl class="kv">
        <dt>Contact</dt><dd>${esc(l.contact_name || "–")}</dd>
        <dt>Phone</dt><dd>${esc(l.phone || "–")}</dd>
        <dt>Email</dt><dd>${l.email ? `<a href="mailto:${esc(l.email)}">${esc(l.email)}</a>${emailSource(l) ? ` <span class="muted" style="font-size:12px">(found on ${/^https?:/i.test(emailSource(l)) ? linkOut(emailSource(l), (emailSource(l).match(/\/\/(?:www\.)?([^/]+)/) || [])[1] || "source") : esc(emailSource(l))})</span>` : ""}` : lookingForEmail(l) ? "<span class='muted'>🔍 The Research Agent is looking for it…</span>" : "<span class='muted'>Not found yet. Click <b>Research again</b> below to keep looking.</span>"}</dd>
        <dt>Address</dt><dd>${esc(l.address || "–")}</dd>
        <dt>Rating</dt><dd>${l.rating ? "★ " + l.rating : "–"}</dd>
        <dt>Found on</dt><dd>${esc(l.source || "–")}</dd>
        ${l.monthly_fee ? `<dt>Plan</dt><dd>${money(l.monthly_fee)}/month</dd>` : ""}
      </dl>
      ${l.notes ? `<p style="background:var(--bg);padding:12px;border-radius:10px">${esc(l.notes)}</p>` : ""}
      ${businessInfo(l)}
      <h3 style="font-size:15px;margin:22px 0 8px">Activity</h3>
      <form id="noteForm" class="toolbar" style="margin-bottom:12px"><input class="input" name="text" placeholder="Add a note or a call summary…" style="flex:1"><button class="btn primary">Add</button></form>
      <div class="timeline">${l.activities.map((a) => `<div class="tl ${esc(a.kind)}"><div class="d"></div><div><div>${esc(a.text)}</div><div class="when">${timeAgo(a.created_at)} · <button class="link" data-edit-note="${a.id}">Edit</button> · <button class="link danger" data-del-note="${a.id}">Delete</button></div></div></div>`).join("")}</div>
      <div style="margin-top:22px"><button class="btn small danger" id="delLead">Delete lead</button></div>`);

    $("#stageSel", panel).addEventListener("change", async (e) => {
      await api("PUT", "leads/" + id, { stage: e.target.value });
      toast("Moved to " + STAGE_LABEL[e.target.value]);
      showLead(id, onChange); onChange && onChange();
    });
    $("#makeSite", panel)?.addEventListener("click", async () => {
      await api("POST", "websites", { lead_id: id });
      toast("Demo website created");
      tick(); showLead(id, onChange); onChange && onChange();
    });
    $("#askPay", panel).addEventListener("click", () => requestPayment(l, () => showLead(id, onChange)));
    $("#researchLead", panel)?.addEventListener("click", async () => {
      await api("POST", "research", { ids: [id] });
      toast("Research Agent is looking it up. This takes about a minute.");
      tick(); showLead(id, onChange);
      waitForResearch(id, () => { if ($("#drawer").classList.contains("open")) showLead(id, onChange); onChange && onChange(); });
    });
    if (["queued", "running"].includes(l.research_status)) waitForResearch(id, () => { if ($("#drawer").classList.contains("open")) showLead(id, onChange); });
    $("#editLead", panel).addEventListener("click", () => leadForm(l, () => { showLead(id, onChange); onChange && onChange(); }));
    $$("[data-edit-note]", panel).forEach((b) => b.addEventListener("click", () => {
      const a = l.activities.find((x) => x.id === +b.dataset.editNote);
      formModal({ title: "Edit note", fields: [{ name: "text", label: "Note", type: "textarea", value: a.text }],
        onSubmit: async (d) => { await api("PUT", "activities/" + a.id, d); toast("Note saved"); showLead(id, onChange); } });
    }));
    $$("[data-del-note]", panel).forEach((b) => confirmButton(b, async () => {
      await api("DELETE", "activities/" + b.dataset.delNote); toast("Note deleted"); showLead(id, onChange);
    }));
    $("#noteForm", panel).addEventListener("submit", async (e) => {
      e.preventDefault();
      const text = e.target.text.value.trim();
      if (!text) return;
      await api("POST", `leads/${id}/activities`, { text });
      showLead(id, onChange);
    });
    $("#delLead", panel).addEventListener("click", async (e) => {
      if (e.target.dataset.sure !== "1") { e.target.dataset.sure = "1"; e.target.textContent = "Click again to delete for good"; return; }
      await api("DELETE", "leads/" + id);
      closeDrawer(); toast("Lead deleted"); onChange && onChange();
    });
  }

  // ======================================================================
  // WEBSITES
  // ======================================================================
  const DESIGN_LABEL = { queued: "⏳ Waiting for the Design Agent", running: "✨ Design Agent is tailoring it…", done: "✨ Tailored to this business",
    failed: "⚠️ Tailoring didn't work last time", paused: "⏸ Tailoring paused (Claude Pro limit)" };
  const designFlags = (s) => {
    let n = null; try { n = JSON.parse(s.design_check || "{}").findings?.length ?? null; } catch (e) { /* no check yet */ }
    return "✨ Designed with Impeccable" + (n === null ? "" : n === 0 ? " · design check passed" : ` · ${n} design flag${n === 1 ? "" : "s"} to look at`);
  };
  async function renderWebsites(view) {
    const sites = await api("GET", "websites");
    view.innerHTML = `
      <div class="page-head">
        <div><h1>Websites</h1><p>Demo sites for your leads. They run only on this Mac until you publish them.${areaNote()}</p></div>
        <button class="btn primary" id="newSite">+ New website</button>
      </div>
      <div class="grid sites">
        ${sites.length ? sites.map((s) => `
          <article class="card site-card">
            <a class="site-thumb" href="/preview/${s.id}" target="_blank" title="Open preview">
              <div class="browser"><i></i><i></i><i></i></div>
              <iframe src="/preview/${s.id}" loading="lazy" tabindex="-1" title="${esc(s.name)} preview"></iframe>
            </a>
            <div class="site-body">
              <div class="row"><div><div style="font-weight:600">${esc(s.name)}</div><div class="muted" style="font-size:12px">${esc(s.category || "")} · ${esc(s.city || "")}</div></div>${badge(s.status, SITE_STATUS[s.status] || s.status)}</div>
              <div class="row muted" style="font-size:12px"><span>${s.built_dir ? "Custom design" : `<span class="swatch" style="background:${esc(s.color)}"></span> ${esc(s.template)} template`}</span><span>${s.qa_score ? "QA score " + s.qa_score : "Not tested yet"}</span></div>
              <div class="design-st ${esc(s.design_status || "")}">${esc(s.built_dir && s.design_status === "done" ? designFlags(s) : DESIGN_LABEL[s.design_status] || (s.content ? DESIGN_LABEL.done : "Standard template"))}</div>
              <div class="toolbar">
                <a class="btn small" href="/preview/${s.id}" target="_blank">Preview ↗</a>
                ${editBtn("data-edit-site", s.id)}
                ${s.status === "draft" || s.status === "in_review" ? `<button class="btn small" data-qa="${s.id}">Run QA</button>` : ""}
                ${s.lead_id && !["queued", "running"].includes(s.design_status) ? `<button class="btn small" data-tailor="${s.id}">✨ ${s.built_dir ? "Redesign" : "Design it for this business"}</button>` : ""}
                <span style="margin-left:auto">${delBtn("data-del-site", s.id)}</span>
              </div>
            </div>
          </article>`).join("") : `<div class="card empty">No websites yet. Create one from a qualified lead.</div>`}
      </div>`;

    const COLORS = ["#6366f1", "#0ea5e9", "#14b8a6", "#ec4899", "#f97316", "#22c55e", "#8b5cf6", "#ef4444"];
    $$("[data-tailor]", view).forEach((b) => b.addEventListener("click", async () => {
      await api("POST", "design", { ids: [+b.dataset.tailor] });
      toast("The Design Agent is designing it with Impeccable. This uses your Claude Pro limits and can take 10 to 20 minutes."); route();
    }));
    $$("[data-edit-site]", view).forEach((b) => b.addEventListener("click", () => {
      const s = sites.find((x) => x.id === +b.dataset.editSite);
      formModal({
        title: "Edit website", intro: "Changes show up in the preview right away.",
        fields: [
          { name: "name", label: "Website name", value: s.name, required: true },
          { name: "tagline", label: "Tagline (the line under the name)", value: s.tagline },
          { name: "template", label: "Template", type: "select", value: s.template, options: [["classic", "Classic"], ["bold", "Bold"], ["minimal", "Minimal"]], half: true },
          { name: "color", label: "Main color", type: "color", value: s.color, half: true },
          { name: "status", label: "Status", type: "select", value: s.status, options: Object.entries(SITE_STATUS), half: true },
          { name: "qa_score", label: "QA score (0 to 100)", type: "number", value: s.qa_score ?? "", half: true },
        ],
        onSubmit: async (d) => { d.qa_score = d.qa_score === "" ? null : Math.round(+d.qa_score); await api("PUT", "websites/" + s.id, d); toast("Website saved"); route(); },
        onDelete: async () => { await api("DELETE", "websites/" + s.id); toast("Website deleted"); route(); },
      });
    }));
    $$("[data-del-site]", view).forEach((b) => confirmButton(b, async () => {
      await api("DELETE", "websites/" + b.dataset.delSite); toast("Website deleted"); route();
    }));
    $$("[data-qa]", view).forEach((b) => b.addEventListener("click", async () => {
      b.disabled = true; b.textContent = "Testing…";
      await api("PUT", "agents/qa", { status: "working", task: "Testing a demo website" });
      await new Promise((r) => setTimeout(r, 900));
      await api("PUT", "websites/" + b.dataset.qa, { status: "ready", qa_score: 88 + Math.floor(Math.random() * 12) });
      toast("Quality Control checked the site: ready to show");
      tick(); route();
    }));
    $("#newSite").addEventListener("click", async () => {
      const leads = (await api("GET", "leads")).filter((l) => !l.website_id && l.stage !== "discovered");
      const card = openModal(`
        <h2 style="margin-bottom:6px">New demo website</h2>
        <p class="muted" style="margin:0 0 16px">The Design and Development Agents build it from the lead's details.</p>
        <form class="form" id="siteForm">
          <label>For which business?<select class="input" name="lead_id" required>${leads.map((l) => `<option value="${l.id}">${esc(l.business)} (${esc(l.city)})</option>`).join("")}</select></label>
          <div class="pair">
            <label>Template<select class="input" name="template"><option value="classic">Classic</option><option value="bold">Bold</option><option value="minimal">Minimal</option></select></label>
            <label>Main color<input class="input" type="color" name="color" value="${COLORS[Math.floor(Math.random() * COLORS.length)]}"></label>
          </div>
          <label>Tagline (optional)<input class="input" name="tagline" placeholder="Leave empty for a suggested one"></label>
          <div class="toolbar" style="justify-content:flex-end"><button type="button" class="btn" data-close>Cancel</button><button class="btn glow">Build it</button></div>
        </form>`);
      $("#siteForm", card).addEventListener("submit", async (e) => {
        e.preventDefault();
        const data = Object.fromEntries(new FormData(e.target));
        data.lead_id = +data.lead_id;
        if (!data.tagline) delete data.tagline;
        await api("POST", "websites", data);
        closeModal(); toast("Website created"); tick(); route();
      });
    });
  }

  // ======================================================================
  // SALES
  // ======================================================================
  async function renderSales(view) {
    const [leads, drafts] = await Promise.all([api("GET", "leads"), api("GET", "drafts")]);
    const pending = drafts.filter((d) => d.status === "pending");
    const by = Object.fromEntries(STAGES.map(([k]) => [k, []]));
    leads.forEach((l) => by[l.stage] && by[l.stage].push(l));
    const LIMIT = 12;

    view.innerHTML = `
      <div class="page-head">
        <div><h1>Sales</h1><p>Drag a business card to move it along the pipeline. Click a card to edit it.</p></div>
        <div class="toolbar"><button class="btn glow" id="pitchAll">🪄 Build sites + draft emails</button><button class="btn" id="newDraft">✉️ New email draft</button><a class="btn primary" href="#leads">+ Add lead</a></div>
      </div>
      <section class="card" style="margin-bottom:18px">
        <div class="card-head"><div><h2>Outreach waiting for your approval</h2><div class="sub">Nothing is ever sent for you. <b>Open in Gmail</b> puts the email in your Gmail as a draft; you press Send yourself.</div></div>${pending.length ? badge("pending", pending.length + " pending") : badge("approved", "All clear")}</div>
        <div id="drafts">${pending.length ? pending.map(draftHtml).join("") : `<div class="empty">No drafts waiting. The Sales Agent will add new ones here.</div>`}</div>
      </section>
      <div class="kanban">
        ${STAGES.map(([k, label]) => `
          <div class="lane" data-stage="${k}">
            <div class="lane-head">${label}<span class="n">${by[k].length}</span></div>
            ${by[k].slice(0, LIMIT).map((l) => `
              <div class="lead-card" draggable="true" data-id="${l.id}">
                <div class="b">${esc(l.business)}</div>
                <div class="m">${esc(l.category)} · ${esc(l.city)}</div>
              </div>`).join("")}
            ${by[k].length > LIMIT ? `<a class="more" href="#leads?stage=${k}">+ ${by[k].length - LIMIT} more</a>` : ""}
          </div>`).join("")}
      </div>`;

    // drag & drop between lanes
    let dragId = null;
    $$(".lead-card", view).forEach((c) => {
      c.addEventListener("dragstart", (e) => { dragId = c.dataset.id; c.classList.add("dragging"); e.dataTransfer.effectAllowed = "move"; });
      c.addEventListener("dragend", () => c.classList.remove("dragging"));
      c.addEventListener("click", () => showLead(+c.dataset.id, () => route()));
    });
    $$(".lane", view).forEach((lane) => {
      lane.addEventListener("dragover", (e) => { e.preventDefault(); lane.classList.add("over"); });
      lane.addEventListener("dragleave", () => lane.classList.remove("over"));
      lane.addEventListener("drop", async (e) => {
        e.preventDefault(); lane.classList.remove("over");
        if (!dragId) return;
        await api("PUT", "leads/" + dragId, { stage: lane.dataset.stage });
        toast("Moved to " + STAGE_LABEL[lane.dataset.stage]);
        route();
      });
    });

    $$("[data-approve]", view).forEach((b) => b.addEventListener("click", async () => {
      const d = drafts.find((x) => x.id === +b.dataset.approve);
      const gmail = b.dataset.how === "gmail";
      // Open the window first (browsers block pop-ups opened after waiting), then record the approval.
      if (gmail) window.open(gmailLink(d), "_blank", "noopener");
      await api("PUT", "drafts/" + d.id, { status: "approved" });
      if (!gmail) window.location.href = `mailto:${encodeURIComponent(d.email || "")}?subject=${encodeURIComponent(d.subject)}&body=${encodeURIComponent(d.body)}`;
      toast(gmail ? "Opened in Gmail. Close the message there and it's saved in your Drafts, or press Send." : "Approved. The email opened as a draft in your mail app.");
      tick(); setTimeout(route, 400);
    }));
    $("#pitchAll").addEventListener("click", async (ev) => {
      const btn = ev.currentTarget; btn.disabled = true; btn.textContent = "Building…";
      try { const r = await api("POST", "pitch"); toast(r.sites || r.drafts ? `Built ${r.sites} demo sites and wrote ${r.drafts} email drafts` : "Every lead with an email already has a site and a draft"); route(); }
      catch (e) { toast(e.message); btn.disabled = false; btn.textContent = "🪄 Build sites + draft emails"; }
    });
    $$("[data-reject]", view).forEach((b) => b.addEventListener("click", async () => {
      await api("PUT", "drafts/" + b.dataset.reject, { status: "rejected" });
      toast("Draft rejected"); route();
    }));
    const draftFields = (d = {}) => [
      { name: "lead_id", label: "To which business?", type: "select", value: d.lead_id || "", options: [["", "Not linked"], ...leads.filter((l) => l.stage !== "discovered").map((l) => [l.id, `${l.business} (${l.city})`])] },
      { name: "subject", label: "Subject", value: d.subject, required: true },
      { name: "body", label: "Message", type: "textarea", rows: 10, value: d.body },
    ];
    $("#newDraft").addEventListener("click", () => formModal({
      title: "New email draft", intro: "It waits here for your approval. Nothing is sent automatically.", submit: "Save draft",
      fields: draftFields({ body: "Hi ,\n\n\n\nBest,\nDylan" }),
      onSubmit: async (d) => { d.lead_id = d.lead_id ? +d.lead_id : null; await api("POST", "drafts", d); toast("Draft saved"); route(); },
    }));
    $$("[data-edit-draft]", view).forEach((b) => b.addEventListener("click", () => {
      const d = drafts.find((x) => x.id === +b.dataset.editDraft);
      formModal({ title: "Edit email draft", fields: draftFields(d).slice(1),
        onSubmit: async (v) => { await api("PUT", "drafts/" + d.id, v); toast("Draft saved"); route(); },
        onDelete: async () => { await api("DELETE", "drafts/" + d.id); toast("Draft deleted"); route(); } });
    }));
    $$("[data-del-draft]", view).forEach((b) => confirmButton(b, async () => {
      await api("DELETE", "drafts/" + b.dataset.delDraft); toast("Draft deleted"); route();
    }));
    $$("[data-copy]", view).forEach((b) => b.addEventListener("click", async () => {
      const d = drafts.find((x) => x.id === +b.dataset.copy);
      try { await navigator.clipboard.writeText(`Subject: ${d.subject}\n\n${d.body}`); toast("Copied to clipboard"); } catch (e) { toast("Could not copy"); }
    }));
  }

  const gmailLink = (d) => "https://mail.google.com/mail/?view=cm&fs=1&to=" + encodeURIComponent(d.email || "") +
    "&su=" + encodeURIComponent(d.subject) + "&body=" + encodeURIComponent(d.body);
  function draftHtml(d) {
    return `<div class="draft">
      <div style="display:flex;justify-content:space-between;gap:10px;flex-wrap:wrap"><div><b>${esc(d.subject)}</b><div class="muted" style="font-size:12px">To ${esc(d.contact_name || "")} ${d.email ? "&lt;" + esc(d.email) + "&gt;" : ""} · ${esc(d.business || "")}</div></div>${badge("pending", "Awaiting approval")}</div>
      <pre>${esc(d.body)}</pre>
      ${d.website_id ? `<div class="muted" style="font-size:13px;margin:-4px 0 8px">🌐 Demo website: <a href="/preview/${d.website_id}" target="_blank">open the demo ↗</a></div>` : ""}
      <div class="toolbar"><button class="btn primary small" data-approve="${d.id}" data-how="gmail">✉️ Open in Gmail</button><button class="btn small" data-approve="${d.id}" data-how="mail">Open in Mail app</button><button class="btn small" data-edit-draft="${d.id}">✏️ Edit</button><button class="btn small" data-copy="${d.id}">Copy text</button><button class="btn small" data-reject="${d.id}">Reject</button>${delBtn("data-del-draft", d.id)}</div>
    </div>`;
  }

  // ======================================================================
  // AGENTS (futuristic workspace)
  // ======================================================================
  async function renderAgents(view) {
    const [agents, events] = await Promise.all([api("GET", "agents"), api("GET", "events")]);
    setAgents(agents);
    if (events.length) state.lastEventId = Math.max(state.lastEventId, ...events.map((e) => e.id));

    view.innerHTML = `
      <div class="page-head">
        <div><h1>Agents</h1><p>Your AI team's 3D neural workspace. Drag to spin it, scroll to zoom, click an agent to select it.</p></div>
        <div class="toolbar"><button class="btn" data-live-toggle>${state.live ? "Pause simulation" : "Start simulation"}</button></div>
      </div>
      <div class="grid" style="grid-template-columns:minmax(0,1fr) 360px" id="agentsGrid">
        <div>
        <section class="workspace" id="bigMap">
          <div class="ws-hud">
            <div class="ws-title glass" style="padding:10px 14px"><div class="k">Neural workspace</div><div class="t">Master Agent network</div></div>
            <div class="ws-stats" id="wsStats"></div>
          </div>
          <div class="ws-controls"><button class="btn small glow" id="pulseBtn">Send a task ⚡</button></div>
        </section>
          <div class="ws-legend">
            <span><i style="background:#16a34a"></i>Working (spinning ring)</span>
            <span><i style="background:#f59e0b"></i>Awaiting approval (dashed)</span>
            <span><i style="background:#94a3b8"></i>Standby</span>
            <span><i style="background:linear-gradient(90deg,#6366f1,#ec4899)"></i>Pulse = work handed off</span>
          </div>
        </div>
        <div class="ws-side">
          <section class="card agent-detail" id="agentDetail"></section>
          <section class="card"><div class="card-head"><h2>Memory stream</h2><span class="sub">Live handoffs</span></div><div class="feed" id="agentFeed" style="max-height:300px"></div></section>
        </div>
      </div>`;

    const fit = () => { const g = $("#agentsGrid"); if (g) g.style.gridTemplateColumns = window.innerWidth < 1100 ? "1fr" : "minmax(0,1fr) 360px"; };
    fit(); window.addEventListener("resize", fit);

    const map = new NeuralMap($("#bigMap"), {
      agents, selected: state.selectedAgent,
      onSelect: (key) => { state.selectedAgent = key; paintDetail(); },
    });
    state.maps.push(map);
    mountFeed($("#agentFeed"), events.slice(0, 20));

    function paintStats() {
      const working = state.agents.filter((a) => a.status === "working").length;
      const waiting = state.agents.filter((a) => a.status === "awaiting_approval").length;
      const done = state.agents.reduce((s, a) => s + (a.tasks_done || 0), 0);
      $("#wsStats").innerHTML = `
        <div class="ws-stat glass"><b>${working}</b><span>Working</span></div>
        <div class="ws-stat glass"><b>${waiting}</b><span>Need you</span></div>
        <div class="ws-stat glass"><b>${num(done)}</b><span>Tasks done</span></div>`;
    }

    function paintDetail() {
      const a = state.agentsByKey[state.selectedAgent] || state.agents[0];
      map.selected = a.key;
      const el = $("#agentDetail");
      if (!el) return;
      el.innerHTML = `
        <div class="top">
          <div class="big-dot" style="background:${esc(a.color)};--c:${esc(a.color)}55">${esc(agentInitials(a))}</div>
          <div><h2 style="font-size:18px">${esc(a.name)}</h2><div class="muted" style="font-size:13px">${esc(a.role)}</div></div>
        </div>
        <dl class="kv">
          <dt>Status</dt><dd>${badge(a.status, STATUS_LABEL[a.status] || a.status)}</dd>
          <dt>Doing now</dt><dd>${esc(a.task || "Waiting for the Master Agent")}</dd>
          <dt>Tasks done</dt><dd>${num(a.tasks_done)}</dd>
          <dt>Last active</dt><dd>${timeAgo(a.updated_at)}</dd>
        </dl>
        <div class="muted" style="font-size:12px">Progress</div>
        <div class="progress"><div style="width:${a.status === "standby" ? 0 : a.progress || 0}%"></div></div>
        <div class="toolbar" style="margin-top:14px">
          ${a.status === "working" ? `<button class="btn small" data-set="standby">Put on standby</button>` : `<button class="btn small primary" data-set="working">Activate</button>`}
          <button class="btn small" id="editAgent">✏️ Quick edit</button>
          <a class="btn small glow" href="#agent/${esc(a.key)}">Open agent ›</a>
          ${a.status === "awaiting_approval" ? `<a class="btn small" href="#sales">Review drafts</a>` : ""}
        </div>
        <div class="chips" style="margin-top:16px">${state.agents.map((x) => `<button class="chip ${x.key === a.key ? "active" : ""}" data-pick="${x.key}"><span class="swatch" style="background:${esc(x.color)};width:8px;height:8px;border-radius:50%"></span> ${esc(x.name.replace(" Agent", ""))}</button>`).join("")}</div>`;
      $$("[data-set]", el).forEach((b) => b.addEventListener("click", async () => {
        await api("PUT", "agents/" + a.key, { status: b.dataset.set });
        setAgents(await api("GET", "agents"));
        paintDetail(); paintStats(); tick();
      }));
      $("#editAgent", el).addEventListener("click", () => formModal({
        title: "Edit " + a.name, intro: "Change what this agent is called, its job, color and what it's working on.",
        fields: [
          { name: "name", label: "Name", value: a.name, required: true, half: true },
          { name: "color", label: "Color", type: "color", value: a.color, half: true },
          { name: "role", label: "Job description", value: a.role },
          { name: "status", label: "Status", type: "select", value: a.status, options: Object.entries(STATUS_LABEL) },
          { name: "task", label: "Doing now", value: a.task || "", placeholder: "e.g. Researching bakeries in Springfield" },
          { name: "progress", label: "Progress", type: "range", value: a.progress || 0 },
        ],
        onSubmit: async (d) => {
          d.progress = +d.progress;
          await api("PUT", "agents/" + a.key, d);
          setAgents(await api("GET", "agents"));
          paintDetail(); paintStats(); toast("Agent saved"); tick();
        },
      }));
      $$("[data-pick]", el).forEach((b) => b.addEventListener("click", () => { state.selectedAgent = b.dataset.pick; paintDetail(); }));
    }
    paintStats(); paintDetail();
    refreshAgentWidgets = () => { if ($("#agentDetail")) { paintStats(); paintDetail(); } };

    $("[data-live-toggle]").addEventListener("click", () => setLive(!state.live));
    $("#pulseBtn").addEventListener("click", async () => {
      await api("POST", "agents/simulate");
      tick();
    });
  }

  // ======================================================================
  // FINANCES
  // ======================================================================
  async function renderFinances(view) {
    const f = await api("GET", "finance");
    const tm = f.this_month;
    const profit = tm.income - tm.expense;
    const margin = tm.income ? Math.round((profit / tm.income) * 100) : 0;
    const today = new Date().toISOString().slice(0, 10);
    const leads = (await api("GET", "leads")).filter((l) => l.stage === "converted");

    view.innerHTML = `
      <div class="page-head"><div><h1>Finances</h1><p>Money in, money out, and what's left over.</p></div>
        <div class="toolbar"><button class="btn primary" id="finPay">💳 Request a payment</button></div></div>
      <div class="grid kpis">
        ${kpi("Revenue this month", money(tm.income), `Last month ${money(f.last_month.income)}`, "#257de0", "💵")}
        ${kpi("Expenses this month", money(tm.expense), `Last month ${money(f.last_month.expense)}`, "#f47230", "🧾")}
        ${kpi("Profit this month", money(profit), `<b>${margin}%</b> margin`, "#16a34a", "📈")}
        ${kpi("Recurring per month", money(f.recurring), "From customer care plans", "#8b5cf6", "🔁")}
      </div>
      <div class="grid two" style="margin-top:18px">
        <section class="card">
          <div class="card-head"><div><h2>Revenue and expenses</h2><div class="sub">Last 6 months</div></div>
            <div class="legend"><span><i style="background:var(--series-1)"></i>Revenue</span><span><i style="background:var(--series-2)"></i>Expenses</span></div></div>
          <div id="chart"></div>
        </section>
        <section class="card">
          <div class="card-head"><h2>This month by category</h2></div>
          ${f.by_category.length ? `<table><tbody>${f.by_category.map((c) => `<tr><td>${badge(c.kind, c.kind === "income" ? "In" : "Out")}</td><td>${esc(c.category)}</td><td class="num ${c.kind === "income" ? "amount-income" : ""}">${money(c.total)}</td></tr>`).join("")}</tbody></table>` : `<div class="empty">Nothing yet this month</div>`}
        </section>
      </div>
      <section class="card" style="margin-top:18px">
        <div class="card-head"><h2>Add income or an expense</h2></div>
        <form class="form-row" id="txForm">
          <select class="input" name="kind"><option value="income">Income</option><option value="expense">Expense</option></select>
          <input class="input" name="category" placeholder="Category (Setup fee, Software…)" required>
          <input class="input" name="description" placeholder="Description">
          <input class="input" name="amount" type="number" step="0.01" min="0.01" placeholder="Amount $" required>
          <input class="input" name="date" type="date" value="${today}">
          <button class="btn primary">Add</button>
          <select class="input" name="lead_id" style="grid-column:1/-1;max-width:360px"><option value="">Not linked to a customer</option>${leads.map((l) => `<option value="${l.id}">${esc(l.business)}</option>`).join("")}</select>
        </form>
      </section>
      <section class="card" style="margin-top:18px">
        <div class="card-head"><h2>All transactions</h2><span class="sub">${f.transactions.length} entries</span></div>
        <div class="table-wrap"><table>
          <thead><tr><th>Date</th><th>Type</th><th>Category</th><th class="hide-sm">Description</th><th class="num">Amount</th><th class="num">Actions</th></tr></thead>
          <tbody>${f.transactions.map((t) => `<tr>
            <td>${shortDate(t.date)}</td><td>${badge(t.kind, t.kind === "income" ? "Income" : "Expense")}</td><td>${esc(t.category)}</td>
            <td class="hide-sm muted">${esc(t.description)}</td>
            <td class="num ${t.kind === "income" ? "amount-income" : "amount-expense"}">${t.kind === "income" ? "+" : "−"}${money(t.amount, true)}</td>
            <td class="num"><div class="row-actions">${editBtn("data-edit-tx", t.id)}${delBtn("data-del", t.id)}</div></td></tr>`).join("")}</tbody>
        </table></div>
      </section>`;

    drawBarChart($("#chart"), f.months);

    // Stripe payments card (added after the chart row)
    const payCard = document.createElement("section");
    payCard.className = "card";
    payCard.style.marginTop = "18px";
    $(".grid.two", view).after(payCard);
    renderPaymentsCard(payCard, () => route());
    $("#finPay").addEventListener("click", () => requestPayment(null, () => route()));

    $("#txForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const data = Object.fromEntries(new FormData(e.target));
      data.amount = +data.amount;
      data.lead_id = data.lead_id ? +data.lead_id : null;
      try { await api("POST", "transactions", data); toast("Saved"); route(); } catch (err) { toast(err.message); }
    });
    $$("[data-del]", view).forEach((b) => confirmButton(b, async () => {
      await api("DELETE", "transactions/" + b.dataset.del); toast("Deleted"); route();
    }));
    $$("[data-edit-tx]", view).forEach((b) => b.addEventListener("click", () => {
      const t = f.transactions.find((x) => x.id === +b.dataset.editTx);
      formModal({
        title: "Edit " + (t.kind === "income" ? "income" : "expense"),
        fields: [
          { name: "kind", label: "Type", type: "select", value: t.kind, options: [["income", "Income"], ["expense", "Expense"]], half: true },
          { name: "date", label: "Date", type: "date", value: t.date, half: true },
          { name: "category", label: "Category", value: t.category, required: true, half: true },
          { name: "amount", label: "Amount $", type: "number", value: t.amount, required: true, half: true },
          { name: "description", label: "Description", value: t.description },
          { name: "lead_id", label: "Customer", type: "select", value: t.lead_id || "", options: [["", "Not linked to a customer"], ...leads.map((l) => [l.id, l.business])] },
        ],
        onSubmit: async (d) => { d.amount = +d.amount; d.lead_id = d.lead_id ? +d.lead_id : null; await api("PUT", "transactions/" + t.id, d); toast("Saved"); route(); },
        onDelete: async () => { await api("DELETE", "transactions/" + t.id); toast("Deleted"); route(); },
      });
    }));
  }

  // grouped bar chart (SVG) with hover tooltip
  function drawBarChart(el, months) {
    const W = 640, H = 260, pad = { l: 48, r: 8, t: 12, b: 28 };
    const max = Math.max(100, ...months.map((m) => Math.max(m.income, m.expense)));
    const step = niceStep(max / 4);
    const top = Math.ceil(max / step) * step;
    const iw = W - pad.l - pad.r, ih = H - pad.t - pad.b;
    const gw = iw / months.length;
    const bw = Math.min(26, gw * 0.3);
    const y = (v) => pad.t + ih - (v / top) * ih;
    const bar = (x, v, color) => {
      const h = Math.max(0, (v / top) * ih), r = Math.min(4, h);
      const yy = pad.t + ih - h;
      return `<path d="M${x},${pad.t + ih} V${yy + r} Q${x},${yy} ${x + r},${yy} H${x + bw - r} Q${x + bw},${yy} ${x + bw},${yy + r} V${pad.t + ih} Z" fill="${color}"/>`;
    };
    let grid = "";
    for (let v = 0; v <= top; v += step) {
      grid += `<line x1="${pad.l}" x2="${W - pad.r}" y1="${y(v)}" y2="${y(v)}" stroke="#e4e8f1" ${v ? 'stroke-dasharray="2 4"' : ""}/>`;
      grid += `<text x="${pad.l - 8}" y="${y(v) + 4}" text-anchor="end">${v >= 1000 ? "$" + v / 1000 + "k" : "$" + v}</text>`;
    }
    const groups = months.map((m, i) => {
      const cx = pad.l + gw * i + gw / 2;
      const label = new Date(m.month + "-15").toLocaleDateString("en-US", { month: "short" });
      return `<g class="grp" data-i="${i}">
        <rect x="${pad.l + gw * i}" y="${pad.t}" width="${gw}" height="${ih}" fill="transparent" class="hit"/>
        ${bar(cx - bw - 1, m.income, "var(--series-1)")}${bar(cx + 1, m.expense, "var(--series-2)")}
        <text x="${cx}" y="${H - 8}" text-anchor="middle">${label}</text></g>`;
    }).join("");
    el.innerHTML = `<svg class="chart" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img" aria-label="Revenue and expenses for the last 6 months">${grid}${groups}</svg>`;

    let tip = $(".tooltip");
    if (!tip) { tip = document.createElement("div"); tip.className = "tooltip"; document.body.appendChild(tip); }
    $$(".grp", el).forEach((g) => {
      const m = months[+g.dataset.i];
      g.addEventListener("mousemove", (e) => {
        tip.innerHTML = `<b>${new Date(m.month + "-15").toLocaleDateString("en-US", { month: "long", year: "numeric" })}</b><br>Revenue ${money(m.income)}<br>Expenses ${money(m.expense)}<br>Profit ${money(m.income - m.expense)}`;
        tip.style.left = e.clientX + 14 + "px"; tip.style.top = e.clientY + 14 + "px";
        tip.classList.add("show");
        $(".hit", g).setAttribute("fill", "rgba(99,102,241,.05)");
      });
      g.addEventListener("mouseleave", () => { tip.classList.remove("show"); $(".hit", g).setAttribute("fill", "transparent"); });
    });
  }
  function niceStep(raw) {
    const p = Math.pow(10, Math.floor(Math.log10(raw)));
    const n = raw / p;
    return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 5 ? 5 : 10) * p;
  }

  // ======================================================================
  // AGENT PAGE ("inside" an agent): profile, instructions, tasks, chat, history
  // ======================================================================
  async function renderAgentPage(view, key) {
    const a = await api("GET", `agents/${key}/detail`);
    setAgents(await api("GET", "agents"));
    const TASK = { todo: "To do", doing: "Doing", done: "Done" };
    view.innerHTML = `
      <a href="#agents" class="back">‹ All agents</a>
      <div class="agent-hero" style="--c:${esc(a.color)}">
        <div class="agent-hero-orb" id="heroOrb"></div>
        <div class="agent-hero-text">
          <div class="k">${a.key === "master" ? "Coordinator" : "Specialist agent"}</div>
          <h1>${esc(a.name)}</h1>
          <p>${esc(a.role)}</p>
          <div class="toolbar">${badge(a.status, STATUS_LABEL[a.status] || a.status)}
            <span class="muted">${esc(a.task || "Waiting for the Master Agent")}</span></div>
        </div>
        <div class="toolbar" style="margin-left:auto;align-self:flex-start">
          ${a.status === "working" ? `<button class="btn" data-set="standby">Put on standby</button>` : `<button class="btn primary" data-set="working">Activate</button>`}
        </div>
      </div>

      <div class="grid agent-grid">
        <section class="card chat-card">
          <div class="card-head"><div><h2>💬 Chat with ${esc(a.name)}</h2><div class="sub">Uses Claude Code on your Mac with your Claude Pro plan. Each message counts toward your Pro limits.</div></div>
            <button class="btn small" id="clearChat">Clear chat</button></div>
          <div id="chatBox"></div>
        </section>

        <div class="grid" style="align-content:start">
          <section class="card">
            <div class="card-head"><h2>📋 Tasks</h2><span class="sub">${a.tasks.filter((t) => t.status !== "done").length} open</span></div>
            <form id="taskForm" class="toolbar" style="margin-bottom:10px"><input class="input" name="title" placeholder="Give ${esc(a.name)} a new task…" style="flex:1"><button class="btn primary">Add</button></form>
            <div class="tasks">${a.tasks.length ? a.tasks.map((t) => `
              <div class="atask ${t.status}" data-id="${t.id}">
                <input type="checkbox" ${t.status === "done" ? "checked" : ""} data-done="${t.id}" aria-label="Done">
                <span class="title">${esc(t.title)}</span>
                <select class="input mini" data-tstatus="${t.id}">${Object.entries(TASK).map(([k, v]) => `<option value="${k}" ${t.status === k ? "selected" : ""}>${v}</option>`).join("")}</select>
                <button class="btn small ghost" data-tedit="${t.id}" title="Edit">✏️</button>${delBtn("data-tdel", t.id)}
              </div>`).join("") : `<div class="empty">No tasks yet</div>`}</div>
          </section>

          <section class="card">
            <div class="card-head"><h2>🧠 Instructions</h2><span class="sub">How this agent thinks and talks</span></div>
            <form id="instrForm" class="form">
              <textarea class="input" name="instructions" rows="7">${esc(a.instructions || a.default_instructions)}</textarea>
              <div class="toolbar" style="justify-content:space-between"><button type="button" class="btn small ghost" id="instrDefault">Reset to default</button><button class="btn primary">Save instructions</button></div>
            </form>
          </section>

          <section class="card">
            <div class="card-head"><h2>⚙️ Settings</h2></div>
            <form id="profileForm" class="form">
              <div class="pair"><label>Name<input class="input" name="name" value="${esc(a.name)}" required></label>
                <label>Color<input class="input" type="color" name="color" value="${esc(a.color)}"></label></div>
              <label>Job description<input class="input" name="role" value="${esc(a.role)}"></label>
              <div class="pair"><label>Status<select class="input" name="status">${Object.entries(STATUS_LABEL).map(([k, v]) => `<option value="${k}" ${a.status === k ? "selected" : ""}>${v}</option>`).join("")}</select></label>
                <label>Doing now<input class="input" name="task" value="${esc(a.task || "")}"></label></div>
              <label>Progress<div class="range"><input type="range" name="progress" min="0" max="100" value="${a.progress || 0}" oninput="this.nextElementSibling.textContent=this.value+'%'"><b>${a.progress || 0}%</b></div></label>
              <div class="toolbar" style="justify-content:flex-end"><button class="btn primary">Save settings</button></div>
            </form>
          </section>

          <section class="card">
            <div class="card-head"><h2>🕘 History</h2><span class="sub">Work handed to and from ${esc(a.name)}</span></div>
            <div class="feed" id="agentHistory"></div>
          </section>
        </div>
      </div>`;

    // a small 3D orb of just this agent's corner of the brain
    state.maps.push(new NeuralMap($("#heroOrb"), { agents: state.agents, compact: true, selected: key, onSelect: (k) => { if (k !== key) location.hash = "agent/" + k; } }));
    mountFeed($("#agentHistory"), a.events);
    mountChat($("#chatBox"), a, a.chat);

    const reload = () => renderAgentPage(view, key).catch((e) => toast(e.message));
    const save = async (body, msg) => { await api("PUT", "agents/" + key, body); toast(msg); clearScreen(); view.innerHTML = ""; await reload(); };
    $$("[data-set]", view).forEach((b) => b.addEventListener("click", () => save({ status: b.dataset.set }, b.dataset.set === "working" ? "Activated" : "On standby")));
    $("#profileForm").addEventListener("submit", (e) => {
      e.preventDefault();
      const d = Object.fromEntries(new FormData(e.target)); d.progress = +d.progress;
      save(d, "Settings saved");
    });
    $("#instrForm").addEventListener("submit", (e) => { e.preventDefault(); save({ instructions: e.target.instructions.value }, "Instructions saved"); });
    $("#instrDefault").addEventListener("click", () => { $("#instrForm textarea").value = a.default_instructions; toast("Default restored. Click Save to keep it."); });
    $("#clearChat").addEventListener("click", async () => { await api("DELETE", "chat/" + key); toast("Chat cleared"); clearScreen(); view.innerHTML = ""; reload(); });

    const taskReload = async (msg) => { if (msg) toast(msg); clearScreen(); view.innerHTML = ""; await reload(); };
    $("#taskForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const title = e.target.title.value.trim();
      if (!title) return;
      await api("POST", "agent-tasks", { agent_key: key, title }); taskReload("Task added");
    });
    $$("[data-done]", view).forEach((c) => c.addEventListener("change", async () => { await api("PUT", "agent-tasks/" + c.dataset.done, { status: c.checked ? "done" : "todo" }); taskReload(); }));
    $$("[data-tstatus]", view).forEach((sel) => sel.addEventListener("change", async () => { await api("PUT", "agent-tasks/" + sel.dataset.tstatus, { status: sel.value }); taskReload(); }));
    $$("[data-tedit]", view).forEach((b) => b.addEventListener("click", () => {
      const t = a.tasks.find((x) => x.id === +b.dataset.tedit);
      formModal({ title: "Edit task", fields: [{ name: "title", label: "Task", value: t.title, required: true }, { name: "status", label: "Status", type: "select", value: t.status, options: Object.entries(TASK) }],
        onSubmit: async (d) => { await api("PUT", "agent-tasks/" + t.id, d); taskReload("Task saved"); },
        onDelete: async () => { await api("DELETE", "agent-tasks/" + t.id); taskReload("Task deleted"); } });
    }));
    $$("[data-tdel]", view).forEach((b) => confirmButton(b, async () => { await api("DELETE", "agent-tasks/" + b.dataset.tdel); taskReload("Task deleted"); }));
  }

  // ---------- chat component (used on agent pages and in the chat drawer) ----------
  function mountChat(el, agent, messages) {
    const fmt = (t) => esc(t).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/\[([^\]]+)\]\((#[\w\/?=&-]+)\)/g, '<a href="$2">$1</a>').replace(/\n/g, "<br>");
    const bubble = (m) => `<div class="msg ${m.role}">${m.role === "assistant" ? `<span class="who" style="background:${esc(agent.color)}">${esc(agentInitials(agent))}</span>` : ""}<div class="b">${fmt(m.text)}</div></div>`;
    const starters = agent.key === "master"
      ? ["Find new leads in my area", "What should I focus on today?", "Which leads look most promising?"]
      : agent.key === "lead_finder"
        ? ["Find new leads in my area", "Find restaurants without a website", "Find more"]
        : ["What are you working on?", "What should we do next?", "Give me 3 ideas to get more customers"];
    el.innerHTML = `
      <div class="chat-log">${messages.length ? messages.map(bubble).join("") : `<div class="chat-empty">Say hi to ${esc(agent.name)}. It can see your live dashboard numbers.</div>`}</div>
      <div class="chips chat-starters">${starters.map((q) => `<button class="chip" type="button">${esc(q)}</button>`).join("")}</div>
      <form class="chat-input"><textarea class="input" rows="1" placeholder="Message ${esc(agent.name)}…" maxlength="4000"></textarea><button class="btn glow" aria-label="Send">Send</button></form>`;
    const log = $(".chat-log", el), form = $(".chat-input", el), box = $("textarea", form), btn = $("button", form);
    const scroll = () => { log.scrollTop = log.scrollHeight; };
    scroll();
    const send = async (text) => {
      text = text.trim();
      if (!text || btn.disabled) return;
      $(".chat-empty", log)?.remove();
      log.insertAdjacentHTML("beforeend", bubble({ role: "user", text }));
      log.insertAdjacentHTML("beforeend", `<div class="msg assistant typing"><span class="who" style="background:${esc(agent.color)}">${esc(agentInitials(agent))}</span><div class="b"><i></i><i></i><i></i></div></div>`);
      scroll(); box.value = ""; btn.disabled = true;
      try {
        const reply = await api("POST", "chat/" + agent.key, { message: text });
        $(".typing", log)?.remove();
        log.insertAdjacentHTML("beforeend", bubble(reply));
        tick();
        if (reply.leads_found) leadsArrived(reply.leads_found);
      } catch (e) {
        $(".typing", log)?.remove();
        log.insertAdjacentHTML("beforeend", `<div class="msg error"><div class="b">⚠️ ${esc(e.message)}</div></div>`);
        box.value = text;
      }
      btn.disabled = false; scroll(); box.focus();
    };
    form.addEventListener("submit", (e) => { e.preventDefault(); send(box.value); });
    box.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(box.value); } });
    box.addEventListener("input", () => { box.style.height = "auto"; box.style.height = Math.min(140, box.scrollHeight) + "px"; });
    $$(".chat-starters .chip", el).forEach((c) => c.addEventListener("click", () => send(c.textContent)));
  }

  // floating chat button: talk to any agent from any page
  async function openChatDrawer(key = "master") {
    const a = await api("GET", `agents/${key}/detail`);
    const panel = openDrawer(`
      <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;margin-bottom:12px">
        <select class="input" id="chatPick" style="flex:1">${state.agents.map((x) => `<option value="${x.key}" ${x.key === key ? "selected" : ""}>💬 ${esc(x.name)}</option>`).join("")}</select>
        <a class="btn small" href="#agent/${esc(key)}" id="chatOpen">Open agent ›</a>
        <button class="btn ghost" data-close aria-label="Close">✕</button>
      </div>
      <div id="drawerChat" class="drawer-chat"></div>`);
    mountChat($("#drawerChat", panel), a, a.chat);
    $("#chatPick", panel).addEventListener("change", (e) => openChatDrawer(e.target.value));
    $("#chatOpen", panel).addEventListener("click", closeDrawer);
    setTimeout(() => $("#drawerChat textarea", panel)?.focus(), 300);
  }
  const fab = document.createElement("button");
  fab.className = "chat-fab"; fab.title = "Chat with your agents"; fab.innerHTML = "💬";
  fab.addEventListener("click", async () => { if (!state.agents.length) setAgents(await api("GET", "agents")); openChatDrawer(); });
  document.body.appendChild(fab);

  // ======================================================================
  // PAYMENTS (Stripe)
  // ======================================================================
  async function stripeStatus() {
    try { return (await api("GET", "settings")).stripe; } catch (e) { return { connected: false }; }
  }

  async function requestPayment(lead, done) {
    const st = await stripeStatus();
    if (!st.connected) {
      toast("Connect Stripe first: it takes about 5 minutes.");
      return openSettings("stripe");
    }
    const leads = lead ? [lead] : (await api("GET", "leads")).filter((l) => l.stage !== "discovered");
    formModal({
      title: "Request a payment",
      intro: (st.mode === "test" ? "Test mode: no real money moves. " : "") + "This makes a secure Stripe payment page you can send to your client.",
      submit: "Create payment link",
      fields: [
        { name: "lead_id", label: "Which client?", type: "select", value: lead ? lead.id : "", options: [["", "No client (general payment)"], ...leads.map((l) => [l.id, `${l.business} (${l.city || ""})`])] },
        { name: "monthly", label: "Type of payment", type: "select", value: "0", options: [["0", "One-time (for example a setup fee)"], ["1", "Monthly plan (charges every month)"]] },
        { name: "amount", label: "Amount in $", type: "number", value: "", required: true, half: true },
        { name: "description", label: "What it's for", value: "", placeholder: "Website setup", half: true },
      ],
      onSubmit: async (d) => {
        const link = await api("POST", "payments", { lead_id: d.lead_id ? +d.lead_id : null, monthly: d.monthly === "1", amount: +d.amount, description: d.description });
        setTimeout(() => showPaymentLink(link, lead || leads.find((x) => x.id === link.lead_id)), 50);
        done && done();
      },
    });
  }

  function showPaymentLink(link, lead) {
    const card = openModal(`
      <h2 style="margin-bottom:6px">Payment link ready ✅</h2>
      <p class="muted" style="margin:0 0 14px">Send this link to your client. When they pay, click <b>Sync payments</b> in Finances and the money is added automatically.</p>
      <div class="pay-link"><input class="input" readonly value="${esc(link.url)}"><button class="btn small" id="copyLink">Copy</button></div>
      <div class="toolbar" style="margin-top:14px;justify-content:flex-end">
        <a class="btn" href="${esc(link.url)}" target="_blank">Open it ↗</a>
        <button class="btn primary" id="mailLink">✉️ Email it to the client</button>
      </div>
      ${link.mode === "test" ? `<p class="muted" style="font-size:12px;margin-top:12px">Test mode: pay with card 4242 4242 4242 4242, any future date and any 3 numbers.</p>` : ""}`);
    $("#copyLink", card).addEventListener("click", async () => { try { await navigator.clipboard.writeText(link.url); toast("Link copied"); } catch (e) { toast("Select the link and copy it"); } });
    $("#mailLink", card).addEventListener("click", () => {
      const first = ((lead && lead.contact_name) || "").split(" ")[0];
      const body = `Hi ${first || "there"},\n\nHere is the secure link to pay for ${link.description}${link.monthly ? " (charged monthly)" : ""}: ${money(link.amount, true)}.\n\n${link.url}\n\nThank you!\nDylan`;
      window.location.href = `mailto:${encodeURIComponent((lead && lead.email) || "")}?subject=${encodeURIComponent("Payment for " + link.description)}&body=${encodeURIComponent(body)}`;
      toast("Opened as a draft in your mail app");
    });
  }

  async function renderPaymentsCard(el, refresh) {
    const st = await stripeStatus();
    if (!st.connected) {
      el.innerHTML = `<div class="card-head"><div><h2>Online payments with Stripe</h2><div class="sub">Send clients a link to pay by card. Payments land here automatically.</div></div>
        <button class="btn glow" id="connectStripe">Connect Stripe</button></div>
        <p class="muted" style="margin:0">Not connected yet. It's free to set up, and you can try everything in test mode first without real money.</p>`;
      $("#connectStripe", el).addEventListener("click", () => openSettings("stripe"));
      return;
    }
    const links = await api("GET", "payments");
    el.innerHTML = `<div class="card-head"><div><h2>Online payments with Stripe</h2><div class="sub">${st.mode === "test" ? badge("pending", "Test mode") : badge("approved", "Live")} ${esc(st.account || "")}</div></div>
        <div class="toolbar"><button class="btn" id="syncPay">🔄 Sync payments</button><button class="btn primary" id="newPay">+ Request payment</button></div></div>
      ${links.length ? `<div class="table-wrap"><table><thead><tr><th>Client</th><th>For</th><th>Type</th><th class="num">Amount</th><th>Status</th><th class="num">Link</th></tr></thead><tbody>
        ${links.map((p) => `<tr><td>${esc(p.business || "No client")}</td><td>${esc(p.description)}</td><td>${p.monthly ? "Monthly" : "One-time"}</td>
          <td class="num">${money(p.amount, true)}</td><td>${p.status === "paid" ? badge("approved", "Paid " + money(p.paid_total)) : badge("pending", "Waiting")}</td>
          <td class="num"><div class="row-actions"><button class="btn small" data-show-link="${p.id}">Share</button>${delBtn("data-del-link", p.id)}</div></td></tr>`).join("")}
      </tbody></table></div>` : `<div class="empty">No payment requests yet. Click "Request payment" to make your first link.</div>`}`;
    $("#newPay", el).addEventListener("click", () => requestPayment(null, refresh));
    const sync = async (quiet) => {
      try {
        const r = await api("POST", "payments/sync");
        if (r.added) { toast(`Added ${r.added} new payment${r.added > 1 ? "s" : ""} (${money(r.total, true)}) to Finances`); refresh(); }
        else if (!quiet) toast("Up to date: no new payments yet");
      } catch (e) { if (!quiet) toast(e.message); }
    };
    $("#syncPay", el).addEventListener("click", () => sync(false));
    $$("[data-show-link]", el).forEach((b) => b.addEventListener("click", () => { const p = links.find((x) => x.id === +b.dataset.showLink); showPaymentLink(p, p); }));
    $$("[data-del-link]", el).forEach((b) => confirmButton(b, async () => { await api("DELETE", "payments/" + b.dataset.delLink); toast("Removed from the list"); refresh(); }));
    if (links.some((p) => p.status === "waiting" || p.monthly)) sync(true);
  }

  // ======================================================================
  // SETTINGS (Stripe key, start fresh)
  // ======================================================================
  async function openSettings(focus) {
    const [st, prices] = await Promise.all([stripeStatus(), api("GET", "settings").then((r) => r.prices).catch(() => null)]);
    const card = openModal(`
      <div style="display:flex;justify-content:space-between;align-items:center"><h2>Settings</h2><button class="btn ghost" data-close aria-label="Close">✕</button></div>

      <section class="set-block" id="setPrices">
        <h3>💵 Your prices</h3>
        <p class="muted">Used in every email, on the "Claim this website" button of each demo, and in follow-ups.</p>
        <form id="priceForm" class="toolbar" style="margin-top:10px">
          <label class="muted" style="font-size:13px">Setup fee $ <input class="input" name="setup" type="number" min="0" step="1" value="${esc(prices?.setup ?? 499)}" style="width:110px"></label>
          <label class="muted" style="font-size:13px">Monthly plan $ <input class="input" name="monthly" type="number" min="0" step="1" value="${esc(prices?.monthly ?? 49)}" style="width:100px"></label>
          <button class="btn primary">Save prices</button>
        </form>
      </section>

      <section class="set-block" id="setStripe">
        <h3>💳 Stripe payments</h3>
        ${st.connected
          ? `<p>Connected ${st.mode === "test" ? badge("pending", "Test mode") : badge("approved", "Live")} to <b>${esc(st.account || "your account")}</b> with key <code>${esc(st.key_hint)}</code>.</p>
             <div class="toolbar"><button class="btn small" id="swapKey">Use a different key</button><button class="btn small danger" id="dropKey">Disconnect</button></div>`
          : `<p class="muted">Paste your Stripe <b>secret key</b> below. It's saved only on this Mac, never on GitHub. Start with a <b>test</b> key (it begins with <code>sk_test_</code>) so you can practice without real money.</p>`}
        <form id="keyForm" class="toolbar" style="margin-top:10px;${st.connected ? "display:none" : ""}">
          <input class="input" name="key" type="password" autocomplete="off" placeholder="sk_test_…" style="flex:1;min-width:220px">
          <button class="btn primary">Save key</button>
        </form>
        <details class="howto"><summary>How do I get my key?</summary><ol>
          <li>Go to <a href="https://dashboard.stripe.com/register" target="_blank">stripe.com</a> and create a free account (email and password).</li>
          <li>In the Stripe dashboard, make sure <b>Test mode</b> is switched on (top right).</li>
          <li>Click <b>Developers</b>, then <b>API keys</b>.</li>
          <li>Next to <b>Secret key</b>, click <b>Reveal</b>, then copy it.</li>
          <li>Paste it in the box above and click <b>Save key</b>.</li>
        </ol><p class="muted">When you're ready for real payments, finish Stripe's business setup, switch off Test mode, and paste the live key (<code>sk_live_…</code>) here instead.</p></details>
      </section>

      <section class="set-block danger-zone">
        <h3>🧹 Start fresh</h3>
        <p class="muted">Clear all leads, websites, emails, money and agent history so every number is 0. Your Stripe connection and saved places stay. A backup copy is saved first, just in case.</p>
        <div class="toolbar"><input class="input" id="resetWord" placeholder='Type RESET to confirm' style="width:180px">
          <button class="btn danger" id="resetEmpty">Reset everything to 0</button>
          <button class="btn" id="resetDemo">Bring back the demo data</button></div>
      </section>`);

    $("#priceForm", card).addEventListener("submit", async (e) => {
      e.preventDefault();
      try { await api("PUT", "settings", { prices: { setup: +e.target.setup.value, monthly: +e.target.monthly.value } }); toast("Prices saved. New emails and demos use them."); }
      catch (err) { toast(err.message); }
    });
    $("#keyForm", card).addEventListener("submit", async (e) => {
      e.preventDefault();
      const btn = $("button", e.target); btn.disabled = true; btn.textContent = "Checking…";
      try {
        const r = await api("PUT", "settings", { stripe_secret_key: e.target.key.value.trim() });
        toast(`Stripe connected (${r.mode} mode)`); closeModal(); if (location.hash.startsWith("#finances")) route();
      } catch (err) { toast(err.message); btn.disabled = false; btn.textContent = "Save key"; }
    });
    $("#swapKey", card)?.addEventListener("click", () => { $("#keyForm", card).style.display = ""; });
    if ($("#dropKey", card)) confirmButton($("#dropKey", card), async () => { await api("DELETE", "settings"); toast("Stripe disconnected"); closeModal(); route(); });
    const doReset = async (mode) => {
      if ($("#resetWord", card).value.trim() !== "RESET") { toast('Type RESET in the box first'); $("#resetWord", card).focus(); return; }
      const r = await api("POST", "reset", { mode, confirm: "RESET" });
      state.lastEventId = 0;
      closeModal(); toast(mode === "empty" ? "Everything is back to 0. Backup saved as " + r.backup : "Demo data is back");
      if (location.hash === "#overview") route(); else location.hash = "overview";
    };
    $("#resetEmpty", card).addEventListener("click", () => doReset("empty"));
    $("#resetDemo", card).addEventListener("click", () => doReset("demo"));
    if (focus === "stripe") setTimeout(() => $("#keyForm input", card)?.focus(), 300);
  }
  $("#settingsBtn").addEventListener("click", () => openSettings());


  // ======================================================================
  // LOCATIONS (the area you're searching) — picker at the top of every page
  // ======================================================================
  const miles = (d) => (d < 10 ? d.toFixed(1) : Math.round(d)) + " mi";
  state.loc = { locations: [], active_id: null, total_leads: 0 };
  const activeLoc = () => state.loc.locations.find((l) => l.id === state.loc.active_id) || null;
  function areaNote() {
    const a = activeLoc();
    return a ? ` <span class="area-note">📍 Showing ${esc(a.name)}, within ${Math.round(a.radius)} mi. <a href="#" data-all-areas>Show all areas</a></span>` : "";
  }
  document.addEventListener("click", async (e) => {
    const a = e.target.closest("[data-all-areas]");
    if (!a) return;
    e.preventDefault();
    await switchLocation(null);
  });

  async function loadLocations() {
    try { state.loc = await api("GET", "locations"); } catch (e) { /* keep the old list */ }
    const a = activeLoc();
    $("#locLabel").textContent = a ? `${a.name} · ${Math.round(a.radius)} mi` : "All areas";
    return state.loc;
  }
  async function switchLocation(id) {
    await api("POST", "locations/activate", { id });
    await loadLocations();
    toggleLocPop(false);
    route();
  }

  function paintLocPop() {
    const pop = $("#locPop");
    const a = activeLoc();
    pop.innerHTML = `
      <div class="loc-head"><b>Search area</b><span class="muted">Pages only show businesses inside it</span></div>
      <div class="loc-list">
        <button class="loc-row all ${!a ? "on" : ""}" data-loc=""><span class="dot"></span><span class="nm">All areas</span><span class="ct">${num(state.loc.total_leads)} leads</span></button>
        ${state.loc.locations.map((l) => `
          <div class="loc-row ${a && a.id === l.id ? "on" : ""}" data-loc="${l.id}" role="button" tabindex="0">
            <span class="dot"></span><span class="nm">${esc(l.name)}<small>${Math.round(l.radius)} mi radius</small></span>
            <span class="ct">${num(l.leads)} leads</span>
            <button class="x" data-loc-del="${l.id}" title="Remove ${esc(l.name)}" aria-label="Remove ${esc(l.name)}">✕</button>
          </div>`).join("")}
      </div>
      ${a ? `<div class="loc-radius"><label for="locRange">Range around ${esc(a.name)}</label>
        <div class="range-row"><input type="range" id="locRange" min="1" max="100" step="1" value="${Math.min(100, Math.round(a.radius))}"><b id="locRangeVal">${Math.round(a.radius)} mi</b></div></div>` : ""}
      <form class="loc-add" id="locAdd">
        <label for="locQuery">Add a place</label>
        <div class="toolbar"><input class="input" id="locQuery" placeholder="City, ZIP or address" autocomplete="off">
          <select class="input" id="locNewRadius" aria-label="Range">${[5, 10, 25, 50, 100].map((r) => `<option value="${r}" ${r === 25 ? "selected" : ""}>${r} mi</option>`).join("")}</select>
          <button class="btn primary small">Add</button></div>
      </form>
      <a class="loc-maplink" href="#map">🗺️ Open the map</a>`;

    $$(".loc-row", pop).forEach((r) => {
      const go = (e) => { if (e.target.closest("[data-loc-del]")) return; switchLocation(r.dataset.loc ? +r.dataset.loc : null); };
      r.addEventListener("click", go);
      r.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); go(e); } });
    });
    $$("[data-loc-del]", pop).forEach((b) => b.addEventListener("click", async (e) => {
      e.stopPropagation();
      if (b.dataset.armed !== "1") { b.dataset.armed = "1"; b.textContent = "Remove?"; b.classList.add("armed"); setTimeout(() => { if (b.isConnected) { b.dataset.armed = ""; b.textContent = "✕"; b.classList.remove("armed"); } }, 3000); return; }
      await api("DELETE", "locations/" + b.dataset.locDel);
      toast("Place removed");
      await loadLocations(); paintLocPop(); route();
    }));
    const range = $("#locRange", pop);
    if (range) {
      range.addEventListener("input", () => { $("#locRangeVal").textContent = range.value + " mi"; state.mapPreviewRadius?.(+range.value); });
      range.addEventListener("change", async () => {
        await api("PUT", "locations/" + a.id, { radius: +range.value });
        await loadLocations(); paintLocPop(); route();
      });
    }
    $("#locAdd", pop).addEventListener("submit", async (e) => {
      e.preventDefault();
      const query = $("#locQuery", pop).value.trim();
      if (!query) { $("#locQuery", pop).focus(); return; }
      const btn = $("button", e.target); btn.disabled = true; btn.textContent = "Finding…";
      try {
        const loc = await api("POST", "locations", { query, radius: +$("#locNewRadius", pop).value });
        toast("Now searching " + loc.name);
        await loadLocations(); toggleLocPop(false); route();
      } catch (err) { toast(err.message); btn.disabled = false; btn.textContent = "Add"; }
    });
  }

  function toggleLocPop(open) {
    const pop = $("#locPop"), btn = $("#locBtn");
    const show = open ?? pop.hidden;
    if (show) paintLocPop();
    pop.style.top = show && innerWidth <= 760 ? (btn.getBoundingClientRect().bottom - $(".topbar").getBoundingClientRect().top + 8) + "px" : "";
    pop.hidden = !show;
    btn.setAttribute("aria-expanded", String(show));
    if (show && !state.loc.locations.length) setTimeout(() => $("#locQuery")?.focus(), 50);
  }
  $("#locBtn").addEventListener("click", async (e) => { e.stopPropagation(); if ($("#locPop").hidden) await loadLocations(); toggleLocPop(); });
  document.addEventListener("click", (e) => { if (!$("#locPop").hidden && !e.target.closest("#locWrap")) toggleLocPop(false); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !$("#locPop").hidden) toggleLocPop(false); });
  window.addEventListener("hashchange", () => toggleLocPop(false));


  // ======================================================================
  // FINDING REAL LEADS (Master Agent -> Lead Finder -> pins on the map)
  // ======================================================================
  async function leadsArrived(n) {
    toast(`📍 ${n} new ${n === 1 ? "lead" : "leads"} pinned on the map`);
    await loadLocations();
    const tab = location.hash.replace("#", "").split("?")[0] || "overview";
    if (["map", "leads", "overview"].includes(tab)) { state.mapView = null; route(); }
  }
  const fmtReport = (t) => esc(t).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/\[([^\]]+)\]\((#[\w\/?=&-]+)\)/g, '<a href="$2" data-close>$1</a>').replace(/\n/g, "<br>");
  async function findLeads(btn, body = {}) {
    const label = btn ? btn.innerHTML : "";
    if (btn) { btn.disabled = true; btn.innerHTML = "🔎 Lead Finder is searching…"; }
    toast("Lead Finder is searching the map. This can take up to a minute.");
    tick();
    try {
      const r = await api("POST", "find-leads", body);
      const card = openModal(`
        <div style="display:flex;justify-content:space-between;align-items:center"><h2>${r.found ? `📍 ${r.found} new ${r.found === 1 ? "lead" : "leads"} found` : "No new leads this time"}</h2><button class="btn ghost" data-close aria-label="Close">✕</button></div>
        <div class="hunt-report">${fmtReport(r.summary)}</div>
        <div class="toolbar" style="justify-content:flex-end;margin-top:14px">
          <button class="btn" id="huntMore">Find more</button>
          ${r.found ? `<a class="btn primary" href="#map" data-close>See them on the map</a>` : ""}
        </div>`);
      $("#huntMore", card).addEventListener("click", (e) => { closeModal(); findLeads(null, { ...body, text: body.text || "find more" }); });
      if (r.found) leadsArrived(r.found);
    } catch (e) {
      toast(e.message);
      if (/Pick an area/.test(e.message)) toggleLocPop(true);
    } finally {
      if (btn && btn.isConnected) { btn.disabled = false; btn.innerHTML = label; }
      tick();
    }
  }

  // ======================================================================
  // MAP TAB (every dot, row, legend chip and spot on the map does something)
  // ======================================================================
  // One color per stage, the same on the map, the badges and the sales board.
  const STAGE_COLOR = { discovered: "#3b82f6", qualified: "#f59e0b", demo: "#a855f7", contacted: "#ef4444", converted: "#22c55e" };
  state.mapHidden = new Set();
  const MI = 1609.34;
  const where = (l) => [l.category, l.city].filter(Boolean).join(" · ");

  async function renderMap(view) {
    await loadLocations();
    const a = activeLoc();
    const viewKey = a ? `${a.id}:${a.lat}:${a.lng}:${a.radius}` : "all";
    const leads = await api("GET", "leads?area=all");
    const byId = Object.fromEntries(leads.map((l) => [l.id, l]));
    const placed = leads.filter((l) => l.lat != null && l.lng != null);
    const unplaced = leads.filter((l) => l.lat == null || l.lng == null);
    const inArea = (l) => !a || (l.distance != null && l.distance <= a.radius);
    const shown = (l) => !state.mapHidden.has(l.stage) && keepForEmail(l);
    let placing = null; // {kind:"new"} or {kind:"lead", id}

    view.innerHTML = `
      <div class="page-head">
        <div><h1>Map</h1><p>${a
          ? `Businesses within <button class="linkish" id="mapRadius">${Math.round(a.radius)} miles</button> of <button class="linkish" id="mapPlace">${esc(a.name)}</button>. Click anything on the map.`
          : `Every business the agents found. <button class="linkish" id="mapPlace">Pick an area</button> to focus on one place.`}</p></div>
        <div class="toolbar">
          <button class="btn" id="researchAll" title="The Research Agent looks for an email (and other details) for every business here that's missing one">✉️ Find emails</button>
          <button class="btn glow" id="huntArea" title="The Lead Finder searches this area for businesses with no website">🔎 Find leads in this area</button>
          <button class="btn" id="addOnMap" title="Click the map where the business is">＋ Add a lead on the map</button>
        </div>
      </div>
      <div class="research-bar" id="researchBar" hidden></div>
      <div class="map-banner" id="mapBanner" hidden><span id="mapBannerText"></span><button class="btn small" id="mapBannerCancel">Cancel</button></div>
      <div class="map-layout">
        <div class="card map-card"><div id="leadMap" class="lead-map" role="region" aria-label="Map of leads"></div>
          <div class="map-legend" id="mapLegend"></div>
        </div>
        <div class="card map-side">
          <div class="card-head"><h3 id="mapListHead"></h3></div>
          <div class="map-list" id="mapList"></div>
        </div>
      </div>`;

    if (!window.L) { $("#leadMap").innerHTML = `<div class="empty">The map couldn't load.</div>`; return; }
    const map = L.map("leadMap", {
      zoomControl: true, scrollWheelZoom: true, preferCanvas: true,      // canvas dots stay smooth with hundreds of leads
      zoomSnap: 0.25, zoomDelta: 0.5, wheelPxPerZoomLevel: 90, wheelDebounceTime: 20, inertiaDeceleration: 2500,
    });
    // Free OpenStreetMap map pictures: no account or key needed.
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19, keepBuffer: 6, updateWhenZooming: false, className: "osm-tiles",
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank">OpenStreetMap</a>',
    }).addTo(map);
    state.maps.push({ setAgents() {}, fire() {}, destroy() { map.remove(); state.mapPreviewRadius = null; } });
    map.on("moveend", () => { state.mapView = { key: viewKey, center: map.getCenter(), zoom: map.getZoom() }; });

    // ----- dots -----
    const markers = {};
    // Filled dot = has an email. Hollow ring = no email yet.
    const dotStyle = (l) => {
      const c = STAGE_COLOR[l.stage] || "#64748b", has = !!l.email;
      return { radius: inArea(l) ? 8 : 5, weight: has ? 2 : 3, color: has ? "#fff" : c, fillColor: has ? c : "#fff", fillOpacity: inArea(l) ? 0.95 : 0.4 };
    };
    const leadPopup = (l) => `<div class="map-pop" data-lead-pop="${l.id}">
        <b class="pop-title">${esc(l.business)}</b> ${kindTag(l)}
        <div class="muted">${esc(where(l))}${l.distance != null && a ? ` · ${miles(l.distance)} away` : ""}</div>
        ${l.address ? `<div>${esc(l.address)}</div>` : ""}
        <label class="pop-stage">Stage <select class="input mini" data-act="stage">${STAGES.map(([k, v]) => `<option value="${k}" ${l.stage === k ? "selected" : ""}>${v}</option>`).join("")}</select></label>
        <div class="pop-links">
          ${l.phone ? `<a href="tel:${esc(l.phone)}">📞 ${esc(l.phone)}</a>` : ""}
          ${l.email ? `<a href="mailto:${esc(l.email)}">✉️ ${esc(l.email)}</a>` : `<span class="muted">✉️ ${lookingForEmail(l) ? "finding email…" : "no email yet"}</span>`}
          <a href="https://www.google.com/maps/dir/?api=1&destination=${l.lat},${l.lng}" target="_blank" rel="noopener">🧭 Directions</a>
        </div>
        <div class="pop-research ${esc(l.research_status || "")}">${esc(RESEARCH_LABEL[l.research_status] || "Not researched yet")}${leadKind(l) === "has_good_site" ? " · ⚠️ already has a good website" : leadKind(l) === "has_site" ? " · ⚠️ may already have a website" : ""}</div>
        <div class="pop-actions">
          <button class="btn small primary" data-act="open">Open lead</button>
          ${["queued", "running"].includes(l.research_status) ? "" : `<button class="btn small" data-act="research">🔍 ${l.research_status === "done" ? "Research again" : "Research"}</button>`}
          <button class="btn small" data-act="edit">✏️ Edit</button>
          ${l.website_id ? `<a class="btn small" href="/preview/${l.website_id}" target="_blank">Website ↗</a>` : ""}
          <button class="btn small" data-act="move">Move pin</button>
        </div></div>`;
    function addDot(l) {
      const m = L.circleMarker([l.lat, l.lng], { ...dotStyle(l), bubblingMouseEvents: false });
      m.bindTooltip(esc(l.business), { direction: "top", offset: [0, -6] });
      m.bindPopup(() => leadPopup(byId[l.id]), { minWidth: 260 });
      markers[l.id] = m;
      if (shown(l)) m.addTo(map);
    }
    placed.forEach(addDot);

    // ----- the search area -----
    let circle = null, pin = null;
    if (a) {
      circle = L.circle([a.lat, a.lng], { radius: a.radius * MI, color: "#2848c8", weight: 2, fillColor: "#2848c8", fillOpacity: 0.07, dashArray: "6 6" }).addTo(map);
      pin = L.marker([a.lat, a.lng], { draggable: true, title: a.name + " (drag to move the area)", icon: L.divIcon({ className: "", html: '<div class="map-center"></div>', iconSize: [18, 18], iconAnchor: [9, 9] }) }).addTo(map);
      pin.bindTooltip("Drag to move your search area", { direction: "top", offset: [0, -10] });
      pin.on("drag", (e) => circle.setLatLng(e.target.getLatLng()));
      pin.on("dragend", async (e) => {
        const p = e.target.getLatLng();
        await api("PUT", "locations/" + a.id, { lat: p.lat, lng: p.lng });
        toast("Search area moved");
        state.mapView = { key: `${a.id}:${p.lat}:${p.lng}:${a.radius}`, center: map.getCenter(), zoom: map.getZoom() };
        await loadLocations(); route();
      });
      pin.on("click", () => spotPopup(pin.getLatLng()));
      state.mapPreviewRadius = (mi) => circle.setRadius(mi * MI);
    }
    // Zoom to your area. Done again once the page has its final size, so the map never starts
    // zoomed out to the whole world (until you move it yourself).
    let touched = false;
    const saved = state.mapView && state.mapView.key === viewKey ? state.mapView : null;
    const fit = () => {
      if (touched) return;
      map.invalidateSize({ pan: false });
      const still = { animate: false };
      if (saved) map.setView(saved.center, saved.zoom, still);
      else if (a) map.fitBounds(L.latLng(a.lat, a.lng).toBounds(a.radius * MI * 2), { padding: [20, 20], ...still });
      else if (placed.length) map.fitBounds(L.latLngBounds(placed.map((l) => [l.lat, l.lng])), { padding: [30, 30], maxZoom: 13, ...still });
      else map.setView([39.5, -98.35], 4, still);
    };
    fit();
    ["mousedown", "wheel", "touchstart", "keydown"].forEach((ev) => $("#leadMap").addEventListener(ev, () => { touched = true; }, { once: true, passive: true }));
    if (!$("#leadMap").clientHeight) requestAnimationFrame(fit);
    if (window.ResizeObserver) {
      let w0 = $("#leadMap").clientWidth, h0 = $("#leadMap").clientHeight;
      const ro = new ResizeObserver(() => {
        const el = $("#leadMap"); if (!el) return;
        if (el.clientWidth === w0 && el.clientHeight === h0) return;  // nothing changed: don't move the map
        const wasEmpty = !w0 || !h0; w0 = el.clientWidth; h0 = el.clientHeight;
        if (wasEmpty) fit(); else map.invalidateSize({ pan: false });
      });
      ro.observe($("#leadMap"));
      state.maps.push({ setAgents() {}, fire() {}, destroy() { ro.disconnect(); } });
    }

    // ----- clicking an empty spot (or inside the circle) -----
    function spotPopup(ll) {
      const inside = a && map.distance(ll, [a.lat, a.lng]) <= a.radius * MI;
      const count = placed.filter(inArea).length;
      L.popup({ minWidth: 220 }).setLatLng(ll).setContent(`<div class="map-pop">
        ${inside ? `<b class="pop-title">${esc(a.name)}</b>
          <div class="muted">${count} businesses within ${Math.round(a.radius)} mi</div>
          <div class="pop-range"><button class="btn small" data-act="radius" data-d="-5">− 5 mi</button><b>${Math.round(a.radius)} mi</b><button class="btn small" data-act="radius" data-d="5">+ 5 mi</button></div>
          <hr>` : ""}
        <div class="muted">This spot</div>
        <div class="pop-actions">
          <button class="btn small primary" data-act="hunt-here" data-lat="${ll.lat}" data-lng="${ll.lng}">🔎 Find businesses around here</button>
          <button class="btn small" data-act="add-here" data-lat="${ll.lat}" data-lng="${ll.lng}">＋ Add a lead here</button>
          ${a ? `<button class="btn small" data-act="all-areas">Show all areas</button>` : ""}
        </div></div>`).openOn(map);
    }
    map.on("click", (e) => {
      if (placing) return placeAt(e.latlng);
      spotPopup(e.latlng);
    });
    if (circle) circle.on("click", (e) => { L.DomEvent.stop(e); if (placing) placeAt(e.latlng); else spotPopup(e.latlng); });

    // ----- buttons inside popups -----
    $("#leadMap").addEventListener("click", async (e) => {
      const b = e.target.closest("[data-act]");
      if (!b || b.tagName === "SELECT") return;
      const pop = b.closest("[data-lead-pop]");
      const l = pop && byId[+pop.dataset.leadPop];
      const act = b.dataset.act;
      if (act === "open") showLead(l.id, () => route());
      else if (act === "edit") leadForm(l, () => route());
      else if (act === "research") {
        await api("POST", "research", { ids: [l.id] });
        l.research_status = "queued"; map.closePopup(); paintResearch();
        toast("Research Agent is looking up " + l.business);
      }
      else if (act === "move") { map.closePopup(); startPlacing({ kind: "lead", id: l.id }); }
      else if (act === "radius") {
        const r = Math.max(1, Math.min(250, Math.round(a.radius) + +b.dataset.d));
        await api("PUT", "locations/" + a.id, { radius: r });
        toast(`Range is now ${r} miles`); state.mapView = null;
        await loadLocations(); route();
      } else if (act === "add-here") { map.closePopup(); leadForm(null, () => route(), { lat: +b.dataset.lat, lng: +b.dataset.lng }); }
      else if (act === "hunt-here") { map.closePopup(); findLeads($("#huntArea"), { lat: +b.dataset.lat, lng: +b.dataset.lng, radius: 3, text: "" }); }
      else if (act === "all-areas") { map.closePopup(); state.mapView = null; switchLocation(null); }
    });
    $("#leadMap").addEventListener("change", async (e) => {
      const sel = e.target.closest('[data-act="stage"]');
      if (!sel) return;
      const l = byId[+sel.closest("[data-lead-pop]").dataset.leadPop];
      await api("PUT", "leads/" + l.id, { stage: sel.value });
      l.stage = sel.value;
      markers[l.id].setStyle(dotStyle(l));
      if (!shown(l)) markers[l.id].remove();
      paintSide();
      toast("Moved to " + STAGE_LABEL[sel.value]);
    });

    // ----- placing a pin (new lead, or moving one) -----
    function startPlacing(p) {
      placing = p;
      const name = p.kind === "lead" ? byId[p.id].business : "the new business";
      $("#mapBannerText").textContent = `Click the map where ${name} is.`;
      $("#mapBanner").hidden = false;
      $("#leadMap").classList.add("placing");
    }
    function stopPlacing() { placing = null; $("#mapBanner").hidden = true; $("#leadMap").classList.remove("placing"); }
    async function placeAt(ll) {
      const p = placing; stopPlacing();
      if (p.kind === "new") return leadForm(null, () => route(), { lat: ll.lat, lng: ll.lng });
      await api("PUT", "leads/" + p.id, { lat: ll.lat, lng: ll.lng });
      toast(byId[p.id].business + " is on the map");
      route();
    }
    $("#mapBannerCancel").addEventListener("click", stopPlacing);
    $("#addOnMap").addEventListener("click", () => startPlacing({ kind: "new" }));
    const onEsc = (e) => { if (e.key === "Escape" && placing) stopPlacing(); };
    document.addEventListener("keydown", onEsc);
    state.maps.push({ setAgents() {}, fire() {}, destroy() { document.removeEventListener("keydown", onEsc); } });

    // ----- legend (click a stage to hide/show it) and side list -----
    function paintSide() {
      const counts = {};
      placed.filter(inArea).forEach((l) => (counts[l.stage] = (counts[l.stage] || 0) + 1));
      $("#mapLegend").innerHTML = STAGES.map(([k, lab]) => `<button class="leg ${state.mapHidden.has(k) ? "off" : ""}" data-stage="${k}" title="Click to ${state.mapHidden.has(k) ? "show" : "hide"} ${lab}"><i style="background:${STAGE_COLOR[k]}"></i>${lab}<span class="n">${counts[k] || 0}</span></button>`).join("")
        + (unplaced.length ? `<button class="leg warn" id="showUnplaced">⚠️ ${unplaced.length} not on the map yet</button>` : "")
        + `<button class="leg email ${state.emailOnly ? "on" : ""}" id="emailOnly" title="Show only businesses with an email (or still being looked up)">✉️ With email only<span class="n">${placed.filter((l) => inArea(l) && l.email).length}</span></button>`;
      $$("#mapLegend [data-stage]").forEach((b) => b.addEventListener("click", () => {
        const k = b.dataset.stage;
        state.mapHidden.has(k) ? state.mapHidden.delete(k) : state.mapHidden.add(k);
        placed.filter((l) => l.stage === k).forEach((l) => (shown(l) ? markers[l.id].addTo(map) : markers[l.id].remove()));
        paintSide();
      }));
      $("#showUnplaced")?.addEventListener("click", showUnplaced);
      $("#emailOnly").addEventListener("click", () => {
        setEmailOnly(!state.emailOnly);
        placed.forEach((l) => (shown(l) ? markers[l.id].addTo(map) : markers[l.id].remove()));
        paintSide();
      });

      const list = placed.filter((l) => inArea(l) && shown(l))
        .sort((x, y) => (!!y.email - !!x.email) || (x.distance ?? 0) - (y.distance ?? 0) || x.business.localeCompare(y.business));  // emails first
      $("#mapListHead").innerHTML = `${a ? "In range" : "All leads"} <span class="muted">(${list.length})</span>`;
      $("#mapList").innerHTML = list.length ? list.map((l) => `
        <div class="map-item" data-lead="${l.id}" role="button" tabindex="0" title="Show on the map">
          <i style="background:${STAGE_COLOR[l.stage] || "#64748b"}"></i>
          <span class="nm"><b>${esc(l.business)}</b><small>${esc(where(l))}</small><span class="nm-tags">${kindTag(l)}${emailTag(l)}</span></span>
          <span class="ds">${l.distance != null && a ? miles(l.distance) : esc(STAGE_LABEL[l.stage] || "")}</span>
          <button class="btn small ghost" data-open="${l.id}" title="Open ${esc(l.business)}">Open ›</button>
        </div>`).join("") : `<div class="empty">Nothing to show here.${state.emailOnly ? `<br>No emails found yet in this area. <button class="linkish" id="findEmails">Look for emails</button> or <button class="linkish" id="showNoEmail">show businesses without one</button>.` : ""}<br>${a ? `<button class="linkish" id="widen">Make the range bigger</button>` : ""}${state.mapHidden.size ? ` <button class="linkish" id="showAllStages">Show every stage</button>` : ""}</div>`;
      $$("#mapList .map-item").forEach((r) => {
        const go = () => {
          const m = markers[r.dataset.lead];
          map.closePopup();
          map.once("moveend", () => m.openPopup());
          map.flyTo(m.getLatLng(), Math.max(map.getZoom(), 14), { duration: 0.7 });
        };
        r.addEventListener("click", (e) => { if (!e.target.closest("[data-open]")) go(); });
        r.addEventListener("keydown", (e) => { if (e.key === "Enter") go(); });
        r.addEventListener("mouseenter", () => markers[r.dataset.lead].setStyle({ radius: 11, weight: 3 }));
        r.addEventListener("mouseleave", () => markers[r.dataset.lead].setStyle(dotStyle(byId[r.dataset.lead])));
      });
      $$("#mapList [data-open]").forEach((b) => b.addEventListener("click", () => showLead(+b.dataset.open, () => route())));
      $("#widen")?.addEventListener("click", async () => { await api("PUT", "locations/" + a.id, { radius: Math.min(250, Math.round(a.radius) + 25) }); state.mapView = null; await loadLocations(); route(); });
      $("#showNoEmail")?.addEventListener("click", () => $("#emailOnly").click());
      $("#findEmails")?.addEventListener("click", () => $("#researchAll").click());
      $("#showAllStages")?.addEventListener("click", () => { state.mapHidden.clear(); placed.forEach((l) => markers[l.id].addTo(map)); paintSide(); });
    }
    paintSide();

    function showUnplaced() {
      const card = openModal(`
        <div style="display:flex;justify-content:space-between;align-items:center"><h2>Not on the map yet</h2><button class="btn ghost" data-close aria-label="Close">✕</button></div>
        <p class="muted">These leads have no address the map could find. Put a pin where they are, or add their address.</p>
        <div class="map-list">${unplaced.map((l) => `
          <div class="map-item" style="cursor:default"><i style="background:${STAGE_COLOR[l.stage]}"></i>
            <span class="nm"><b>${esc(l.business)}</b><small>${esc(where(l)) || "No city"}</small></span>
            <span class="ds"></span>
            <span class="row-actions"><button class="btn small" data-pin="${l.id}">📍 Place on map</button><button class="btn small ghost" data-edit="${l.id}">✏️ Add address</button></span>
          </div>`).join("")}</div>`);
      $$("[data-pin]", card).forEach((b) => b.addEventListener("click", () => { closeModal(); startPlacing({ kind: "lead", id: +b.dataset.pin }); }));
      $$("[data-edit]", card).forEach((b) => b.addEventListener("click", () => { closeModal(); leadForm(byId[+b.dataset.edit], () => setTimeout(route, 2500)); }));
    }

    // ----- header controls -----
    $("#mapPlace").addEventListener("click", async (e) => { e.stopPropagation(); await loadLocations(); toggleLocPop(true); });
    $("#mapRadius")?.addEventListener("click", async (e) => { e.stopPropagation(); await loadLocations(); toggleLocPop(true); setTimeout(() => $("#locRange")?.focus(), 50); });
    $("#huntArea").addEventListener("click", (e) => findLeads(e.currentTarget));

    // ----- Research Agent progress (checks every few seconds while this page is open) -----
    let lastDone = null;
    async function paintResearch() {
      let r;
      try { r = await api("GET", "research"); } catch (e) { return; }
      const bar = $("#researchBar"); if (!bar) return;
      const left = r.queued + r.running;
      bar.hidden = !left && !r.last_error;
      bar.className = "research-bar" + (r.last_error && !left ? " warn" : "");
      bar.innerHTML = left
        ? `<span class="spin"></span> Research Agent is looking up <b>${esc(r.current || "the next business")}</b> · ${left} left · ${r.done} done`
        : r.last_error ? `⚠️ ${esc(r.last_error)}` : "";
      if (lastDone !== null && r.done > lastDone) {  // something finished: refresh the lead data quietly
        const fresh = await api("GET", "leads?area=all");
        fresh.forEach((f) => { if (byId[f.id]) { Object.assign(byId[f.id], f); const m = markers[f.id]; if (m) { m.setStyle(dotStyle(byId[f.id])); shown(byId[f.id]) ? m.addTo(map) : m.remove(); } } });
        paintSide();
      }
      lastDone = r.done;
    }
    paintResearch();
    const poll = setInterval(paintResearch, 4000);
    state.maps.push({ setAgents() {}, fire() {}, destroy() { clearInterval(poll); } });
    $("#researchAll").addEventListener("click", async (e) => {
      const r = await api("POST", "research", { missing_email: true });
      toast(r.queued ? `Research Agent is looking for emails for ${r.queued} businesses, one at a time` : "Every business here already has an email");
      paintResearch(); tick();
    });
  }

  // ---------- start ----------
  loadLocations().finally(route);
})();
