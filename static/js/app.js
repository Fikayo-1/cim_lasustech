// The dashboard. One page; each #hash is a view. What a person sees depends on their role.
(() => {
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const view = $("#view");
  const ME = window.ME;
  const isLeader = ME.role === "leader" || ME.role === "pastor";
  const isPastor = ME.role === "pastor" || Boolean(ME.is_master);   // pastor-level access (the master may be a leader)
  const FOLLOW = Boolean(ME.follow);                                  // leader-based convenience, switched on by the master account
  const leads = ME.role === "leader" || Boolean(ME.is_master);
  const ICON = { prayer: "flame", bible: "book", podcast: "mic", pauline: "headphones", empowerment: "bolt" };
  // The roles, highest first: Pastor, Leader, Disciple, Member, Community People.
  const ROLE = { guest: "Guest", community: "Community People", member: "Member", disciple: "Disciple", subleader: "Sub-team Leader", leader: "Leader", pastor: "Pastor" };
  const HIERARCHY = ["pastor", "leader", "subleader", "disciple", "member", "community"];
  const SHOWS_ROLE = (r) => ["disciple", "subleader", "leader", "pastor"].includes(r);   // Members and Community People don't see their role
  const GROWS = (role) => ["disciple", "subleader", "leader"].includes(role);   // Disciples and Leaders keep a Growth Plan (each their own); pastors aren't tracked
  const SCHOOL = { in_school: ["In school", "good"], graduated: ["Graduated", ""], left: ["Left school", "warn"] };
  let state = { me: null };

  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const ic = (n) => `<svg aria-hidden="true"><use href="#i-${n}"/></svg>`;
  // Editable dashboard words (Website text, keys "dash.*"). While editing is open, leaders and pastors click them to change them.
  const WORDS = window.WORDS || {};
  const T = (key) => {
    const w = WORDS[key]; if (!w) return key;
    return window.CAN_EDIT ? `<span data-copy="${key}" data-raw="${esc(w[0])}">${w[1]}</span>` : w[1];
  };
  // An empty page says what will appear there and when (Website text, "Dashboard: empty pages").
  const empty = (icon, key, text = `dash.empty.${key}.d`) => `<div class="empty">${ic(icon)}<b>${T(`dash.empty.${key}`)}</b>${T(text)}</div>`;
  const emptyCard = (...a) => `<div class="card">${empty(...a)}</div>`;
  document.addEventListener("copy-saved", (e) => { if (WORDS[e.detail.key]) WORDS[e.detail.key] = [e.detail.raw, e.detail.html]; });
  const roleChip = (role) => `<span class="chip">${ROLE[role]}</span>`;
  const initials = (n) => esc(String(n).split(/\s+/).map((w) => w[0]).slice(0, 2).join("").toUpperCase());
  const num = (n) => new Intl.NumberFormat("en-NG", { maximumFractionDigits: 1 }).format(n || 0);
  const fmtDate = (d) => new Date(String(d).replace(" ", "T")).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
  const weekLabel = (w) => new Date(w + "T00:00").toLocaleDateString("en-GB", { day: "numeric", month: "short" });
  const ago = (d) => {
    const s = (Date.now() - new Date(String(d).replace(" ", "T"))) / 1000;
    if (s < 3600) return `${Math.max(1, Math.round(s / 60))} min ago`;
    if (s < 86400) return `${Math.round(s / 3600)} h ago`;
    return `${Math.round(s / 86400)} d ago`;
  };

  async function api(method, url, data) {
    const r = await fetch(url, { method, headers: data ? { "Content-Type": "application/json" } : {}, body: data ? JSON.stringify(data) : undefined });
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(j.error || "Something went wrong. Please try again.");
    return j;
  }
  let toastT;
  function toast(msg) {
    const t = $("#toast"); t.textContent = msg; t.classList.add("on");
    clearTimeout(toastT); toastT = setTimeout(() => t.classList.remove("on"), 3200);
  }
  function modal(html) {
    const m = $("#modal"); $("#modal-body").innerHTML = html; m.hidden = false;
    return m;
  }
  function closeModal() { $("#modal").hidden = true; $("#modal-body").innerHTML = ""; }
  $("#modal").addEventListener("click", (e) => { if (e.target.id === "modal" || e.target.closest("[data-close]")) closeModal(); });
  addEventListener("keydown", (e) => { if (e.key === "Escape") { closeModal(); $("#notes").hidden = true; drawer(false); } });

  // Sidebar drawer on phones
  const side = $("#side"), scrim = $("#scrim");
  const drawer = (o) => { side.classList.toggle("open", o); scrim.classList.toggle("on", o); };
  $("#menu").onclick = () => drawer(true);
  scrim.onclick = () => drawer(false);

  // Dark mode: remembered on this phone or computer.
  const setTheme = (dark) => {
    document.documentElement.dataset.theme = dark ? "dark" : "light";
    $("#theme").innerHTML = ic(dark ? "sun" : "moon");
    $("#theme").setAttribute("aria-label", dark ? "Light mode" : "Dark mode"); $("#theme").title = dark ? "Light mode" : "Dark mode";
    try { localStorage.setItem("cim-theme", dark ? "dark" : "light"); } catch (e) {}
  };
  setTheme(document.documentElement.dataset.theme === "dark");
  $("#theme").onclick = () => setTheme(document.documentElement.dataset.theme !== "dark");

  // Notifications: All or Unread. Opening one marks it read; "Mark all as read" clears the lot.
  let notes = [], noteFilter = "all";
  const drawNotes = () => {
    const list = noteFilter === "unread" ? notes.filter((n) => !n.is_read) : notes;
    const unread = notes.filter((n) => !n.is_read).length;
    $("#bell-dot").hidden = !unread;
    $("#notes-read").disabled = !unread;
    $$("#notes-tabs button").forEach((b) => b.classList.toggle("on", b.dataset.f === noteFilter));
    $("#notes-tabs [data-f=unread]").innerHTML = `Unread${unread ? `<span>${unread}</span>` : ""}`;
    $("#notes-body").innerHTML = list.length ? list.map((n) => `<div class="note-item ${n.is_read ? "" : "unread"}" data-id="${n.id}">
      ${n.link ? `<a href="${esc(n.link)}" data-close-notes>${esc(n.text)}</a>` : esc(n.text)}<small>${ago(n.created_at)}</small></div>`).join("")
      : empty("bell", noteFilter === "unread" && notes.length ? "notesread" : "notes");
  };
  $("#bell").onclick = async () => {
    const p = $("#notes"); p.hidden = false;
    $("#notes-body").innerHTML = `<div class="loading"><span></span><span></span><span></span></div>`;
    notes = (await api("GET", "/api/notifications")).items;
    drawNotes();
  };
  $("#notes-tabs").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) { noteFilter = b.dataset.f; drawNotes(); } });
  $("#notes-read").onclick = async () => {
    await api("POST", "/api/notifications/read", {});
    notes.forEach((n) => { n.is_read = 1; }); drawNotes(); toast("All marked as read.");
  };
  $("#notes").addEventListener("click", (e) => {
    const item = e.target.closest(".note-item.unread");
    if (item) {
      const n = notes.find((x) => String(x.id) === item.dataset.id);
      if (n) { n.is_read = 1; api("POST", "/api/notifications/read", { id: n.id }).catch(() => {}); drawNotes(); }
    }
    if (e.target.closest("[data-close]") || e.target.closest("[data-close-notes]")) $("#notes").hidden = true;
  });

  // ---------------------------------------------------------------- charts
  // One series of weekly bars, with an optional target line and a hover tooltip on each bar.
  function barChart(series, { unit = "hours", target = null, height = 200 } = {}) {
    const W = 640, H = height, L = 34, B = 26, T = 14;
    const max = Math.max(1, target || 0, ...series.map((s) => s.value)) * 1.15;
    const step = (W - L) / series.length, bw = Math.min(38, step * .56);
    const y = (v) => T + (H - T - B) * (1 - v / max);
    const ticks = [0, max / 2, max].map((v) => Math.round(v));
    const r = 4;
    const bars = series.map((s, i) => {
      const x = L + i * step + (step - bw) / 2, top = y(s.value), h = H - B - top;
      const path = h > 0 ? `M${x},${H - B} V${top + Math.min(r, h)} q0,-${Math.min(r, h)} ${Math.min(r, bw / 2)},-${Math.min(r, h)} H${x + bw - Math.min(r, bw / 2)} q${Math.min(r, bw / 2)},0 ${Math.min(r, bw / 2)},${Math.min(r, h)} V${H - B} Z` : "";
      return `<g data-tip="${esc(weekLabel(s.week))}: ${num(s.value)} ${unit}" data-x="${(x + bw / 2) / W}" data-y="${top / H}">
        <rect class="hit" x="${L + i * step}" y="${T}" width="${step}" height="${H - T - B}"></rect>
        <path class="bar ${i === series.length - 1 ? "now" : ""}" d="${path}"></path>
        <text class="axis" x="${x + bw / 2}" y="${H - 8}" text-anchor="middle">${i === series.length - 1 ? "This wk" : esc(weekLabel(s.week))}</text></g>`;
    }).join("");
    const grid = ticks.map((t) => `<line class="gridline" x1="${L}" x2="${W}" y1="${y(t)}" y2="${y(t)}"></line>
      <text class="axis" x="${L - 8}" y="${y(t) + 4}" text-anchor="end">${t}</text>`).join("");
    const tl = target ? `<line class="target" x1="${L}" x2="${W}" y1="${y(target)}" y2="${y(target)}"></line>
      <text class="target-label" x="${W}" y="${y(target) - 6}" text-anchor="end">Target ${target}</text>` : "";
    return `<div class="chart"><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Weekly ${unit}, last ${series.length} weeks">${grid}${tl}${bars}</svg><div class="tip"></div>
      <table class="sr-only"><tr><th>Week</th><th>${unit}</th></tr>${series.map((s) => `<tr><td>${s.week}</td><td>${s.value}</td></tr>`).join("")}</table></div>`;
  }
  function wireCharts(root = view) {
    $$(".chart", root).forEach((c) => {
      const tip = $(".tip", c);
      $$("g[data-tip]", c).forEach((g) => {
        g.addEventListener("pointerenter", () => {
          tip.textContent = g.dataset.tip; tip.classList.add("on");
          tip.style.left = `${g.dataset.x * 100}%`; tip.style.top = `${g.dataset.y * 100}%`;
        });
        g.addEventListener("pointerleave", () => tip.classList.remove("on"));
      });
    });
  }
  const ring = (a, value) => {
    const p = Math.min(100, Math.round(100 * (value || 0) / a.target));
    return `<div class="ring-item"><div class="ring ${p >= 100 ? "done" : ""}" style="--p:${p}"><span>${num(value || 0)}</span></div>
      <b>${esc(a.label)}</b><small>of ${a.target} ${esc(a.unit)}</small></div>`;
  };

  // ---------------------------------------------------------------- my views
  async function loadMe() { state.me = await api("GET", "/api/me"); return state.me; }

  function nextStep(m) {
    const t = m.pathway.find((x) => x.open);
    if (!t) return null;
    const s = t.steps.find((x) => x.status !== "verified");
    return s ? { track: t, step: s } : null;
  }

  async function viewHome() {
    const m = await loadMe();
    const me = m.me, ns = nextStep(m);
    const first = esc(me.name.split(" ")[0]);
    const prayerTarget = (m.activities.find((a) => a.key === "prayer") || m.activities[0]).target;
    const totalPrayer = m.lifetime.prayer || 0;
    const days = Math.max(1, Math.round((Date.now() - new Date(me.created_at.replace(" ", "T"))) / 864e5));
    view.innerHTML = `<div class="fade-in">
      ${!me.department && me.role !== "pastor" ? `<div class="card signup-card"><div class="card-head"><div><h3>${ic("grad")}${T("dash.home.dept.title")}</h3>
        <p class="sub" style="margin-top:4px">${T("dash.home.dept.text")}</p></div><a class="btn btn-primary btn-sm" href="#profile">${T("dash.home.dept.button")}</a></div></div>` : ""}
      <div id="push-prompt"></div>
      <div class="grid g3">
        <div class="hero-card span2">
          ${SHOWS_ROLE(me.role) ? `<span class="chip on-dark">${ROLE[me.role]}</span>` : ""}
          <h2 style="margin-top:14px">${T("dash.home.hello")} <span class="serif">${first}</span>.</h2>
          <p>You've been part of CIM Lasustech for ${days} day${days === 1 ? "" : "s"}${me.leader ? `, mentored by <b>${esc(me.leader.name)}</b>` : ""}.</p>
          ${ns ? `<div class="next-step"><div><span>${T("dash.home.next")} · ${esc(ns.track.title)}</span>
            <b>${esc(ns.step.title)}</b>${ns.step.status === "submitted" ? `<span>${T("dash.home.waiting")}</span>` : ""}</div></div>
            <a class="btn btn-gold" href="#pathway">${T("dash.home.continue")} ${ic("arrow")}</a>`
          : `<p style="margin-top:14px">${["leader", "pastor"].includes(me.role) ? T("dash.home.leading") : T("dash.home.done")}</p>`}
        </div>
        ${GROWS(me.role) ? `<div class="card kpi"><span class="label">${ic("flame")}${T("dash.home.prayer")}</span>
          <span class="value">${num(totalPrayer)} <small>hours</small></span>
          <span class="delta">${num(me.week.prayer || 0)} of ${prayerTarget} hours this week</span>
          <div style="margin-top:auto;padding-top:14px"><a class="btn btn-soft btn-sm" href="#growth">${ic("plus")}${T("dash.home.log")}</a></div></div>`
        : me.role === "pastor" ? `<div class="card kpi"><span class="label">${ic("users")}Your people</span>
          <span class="value" style="font-size:24px">The whole movement</span>
          <span class="delta">Pastors don't keep a Growth Plan. See how the disciples and the leaders are doing.</span>
          <div style="margin-top:auto;padding-top:14px"><a class="btn btn-soft btn-sm" href="#team-growth">${ic("sprout")}Growth Plan</a></div></div>`
        : `<div class="card kpi"><span class="label">${ic("sprout")}Your Growth Plan</span>
          <span class="value" style="font-size:24px">${T("dash.home.soon.title")}</span>
          <span class="delta">${T("dash.home.soon.text")}</span></div>`}
      </div>
      ${GROWS(me.role) ? `<div class="grid g3" style="margin-top:16px">
        <div class="card span2"><div class="card-head"><h3>${ic("sprout")}${T("dash.home.week")}</h3><span class="score ${me.week_score >= 80 ? "hi" : ""}">${me.week_score}%</span></div>
          <div class="rings">${m.activities.map((a) => ring(a, me.week[a.key])).join("")}</div></div>
        <div class="card"><div class="card-head"><h3>${ic("chart")}Prayer, last 8 weeks</h3></div>${barChart(m.series, { target: prayerTarget, height: 190 })}</div>
      </div>` : ""}
      <div class="grid g3" style="margin-top:16px">
        <a class="heart-card" href="/heart"><small>${esc(m.names.heart)}</small><b id="heart-q">Feeling down?</b>
          <span>${T("dash.home.heart")} ${ic("arrow")}</span></a>
        <div class="card"><h3>${ic("handshake")}${T("dash.home.mentor")}</h3>
          ${me.leader ? `<div class="list-row"><span class="avatar">${initials(me.leader.name)}</span><div class="grow"><b>${esc(me.leader.name)}</b><span>${T("dash.home.mentor.line")}</span></div></div>`
          : `<p class="sub" style="margin-top:10px">${["leader", "pastor"].includes(me.role) ? "You mentor others." : T("dash.empty.mentor.d")}</p>`}
          ${me.sub ? `<div class="list-row"><span class="avatar">${initials(me.sub.name)}</span><div class="grow"><b>${esc(me.sub.name)}</b><span>Your sub-team leader</span></div></div>` : ""}</div>
        <div class="card"><h3>${ic("grad")}School</h3>
          <div class="facts" style="margin-top:12px"><div class="fact"><span>Department</span><b>${esc(me.department || "Not set")}</b></div>
          <div class="fact"><span>Session joined</span><b>${esc(me.session_joined || "Not set")}</b></div>
          <div class="fact"><span>Status</span><b>${SCHOOL[me.school][0]}</b></div></div></div>
      </div>
      ${GROWS(me.role) ? `<div class="grid g3" style="margin-top:16px">
        <div class="card"><h3>${ic("book")}All-time Growth Plan</h3><div class="list">${m.activities.map((a) =>
          `<div class="list-row"><span class="grow"><b>${esc(a.label)}</b></span><b>${num(m.lifetime[a.key])} <small class="sub">${esc(a.unit)}</small></b></div>`).join("")}</div></div>
      </div>` : ""}</div>`;
    wireCharts();
    rotateHeart();
    pushPrompt($("#push-prompt"));
  }
  const HEART_QS = ["Feeling down?", "Can't stop overthinking?", "Feeling alone on campus?", "Feeling far from God?", "Exams got you scared?", "No strength to keep going?"];
  let heartT;
  function rotateHeart() {
    clearInterval(heartT);
    let i = 0;
    heartT = setInterval(() => {
      const q = $("#heart-q"); if (!q) return clearInterval(heartT);
      q.classList.add("out");
      setTimeout(() => { i = (i + 1) % HEART_QS.length; q.textContent = HEART_QS[i]; q.classList.remove("out"); }, 400);
    }, 2800);
  }

  async function viewPathway() {
    const m = await loadMe();
    view.innerHTML = `<div class="fade-in">
      <div class="page-head"><div><h1>${T("dash.pathway.title")}</h1><p>${T("dash.pathway.lede")}</p></div></div>
      ${m.pathway.map((t) => trackCard(t)).join("") || emptyCard("path", "pathway")}</div>`;
    $$("[data-step]").forEach((b) => b.onclick = () => openStep(m, b.dataset.step));
  }

  function trackCard(t) {
    const status = t.complete ? `<span class="chip good">${ic("check")}Complete</span>` : t.open ? `<span class="chip warn">In progress</span>` : `<span class="chip">Locked</span>`;
    let currentFound = false;
    const steps = t.steps.map((s, i) => {
      const isCurrent = t.open && !currentFound && s.status !== "verified";
      if (isCurrent) currentFound = true;
      const label = { verified: `<span class="chip good">${ic("check")}Verified</span>`, submitted: `<span class="chip warn">Waiting for verification</span>`,
        rejected: `<span class="chip bad">Needs another look</span>`, todo: "" }[s.status];
      const action = t.open && s.status !== "verified" && s.status !== "submitted"
        ? `<button class="btn ${isCurrent ? "btn-primary" : "btn-soft"} btn-sm" data-step="${s.key}">${{ video: "Watch", covenant: "Get the covenant", meeting: "I've done this" }[s.kind]}</button>`
        : label;
      return `<li class="step ${s.status} ${isCurrent ? "current" : ""}"><span class="dotnum">${s.status === "verified" ? ic("check") : i + 1}</span>
        <div><b>${esc(s.title)}</b><p>${esc(s.desc)}${s.minutes ? ` · ${s.minutes} min` : ""}</p>${s.status === "rejected" && s.note ? `<p class="note">${esc(s.note)}</p>` : ""}</div>
        <div>${action || ""}</div></li>`;
    }).join("");
    return `<div class="card track ${!t.open && !t.complete ? "locked" : ""}">
      <div class="track-head"><div class="grow"><h3 style="font-size:19px">${esc(t.title)}</h3>
        <p class="sub">${esc(t.subtitle)}</p>
        <div class="progress"><i style="width:${Math.round(100 * t.done / t.total)}%"></i></div></div>${status}<b>${t.done}/${t.total}</b></div>
      <ol class="steps">${steps}</ol></div>`;
  }

  function openStep(m, key) {
    const t = m.pathway.find((x) => x.steps.some((s) => s.key === key));
    const s = t.steps.find((x) => x.key === key);
    if (s.kind === "video") return openVideo(s);
    if (s.kind === "covenant") return sendCovenant();
    const md = modal(`<h2>${esc(s.title)}</h2><p class="sub" style="margin:8px 0 16px">${esc(s.desc)} Your mentor will confirm it.</p>
      <label class="f">A short note for your mentor (optional)<textarea id="mnote" rows="3" placeholder="When and where you met"></textarea></label>
      <div style="display:flex;gap:10px;justify-content:flex-end;margin-top:16px"><button class="btn btn-soft" data-close>Cancel</button><button class="btn btn-primary" id="msend">Send for verification</button></div>`);
    $("#msend", md).onclick = async () => {
      try { await api("POST", `/api/pathway/${key}/submit`, { note: $("#mnote").value }); closeModal(); toast("Sent. Your mentor will verify it."); route(); }
      catch (e) { toast(e.message); }
    };
  }

  // Videos: a real YouTube video when one is set (the step unlocks when it ends), otherwise a short demo player.
  let ytReady;
  const loadYT = () => ytReady || (ytReady = new Promise((res) => {
    window.onYouTubeIframeAPIReady = res;
    const s = document.createElement("script"); s.src = "https://www.youtube.com/iframe_api"; document.head.appendChild(s);
  }));
  function openVideo(s) {
    const md = modal(`<h2>${esc(s.title)}</h2><p class="sub" style="margin:6px 0 14px">${esc(s.desc)}</p>
      <div class="player" id="player">${s.video_id ? `<div id="yt"></div>` : `<div class="demo-video"><div><span class="playbtn">${ic("play")}</span><b>Video coming soon</b><p>Placeholder: a pastor adds the real video in Settings.<br>This demo plays for 12 seconds.</p></div></div>`}</div>
      <div class="vbar"><i id="vprog"></i></div>
      <div style="display:flex;gap:10px;justify-content:space-between;align-items:center;margin-top:16px;flex-wrap:wrap">
        <span class="sub" id="vhint">Watch to the end to continue.</span>
        <button class="btn btn-primary" id="vdone" disabled>${ic("check")}I've watched it</button></div>`);
    const done = $("#vdone", md), prog = $("#vprog", md);
    let watched = false;
    const finish = () => { watched = true; done.disabled = false; prog.style.width = "100%"; $("#vhint").textContent = "Done. Send it to your mentor."; };
    let timer;
    if (s.video_id) {
      loadYT().then(() => {
        const p = new YT.Player("yt", { videoId: s.video_id, playerVars: { rel: 0, modestbranding: 1 }, events: {
          onStateChange: (e) => { if (e.data === YT.PlayerState.ENDED) finish(); } } });
        timer = setInterval(() => {
          if (!document.body.contains(prog)) return clearInterval(timer);
          const d = p.getDuration?.() || 0, c = p.getCurrentTime?.() || 0;
          if (d) { prog.style.width = `${(100 * c / d).toFixed(1)}%`; if (c / d > .95) finish(); }
        }, 1000);
      });
    } else {
      const demo = $(".demo-video", md);
      demo.style.cursor = "pointer";
      demo.onclick = () => {
        demo.onclick = null; let t = 0;
        demo.querySelector("p").textContent = "Playing…";
        timer = setInterval(() => { t++; prog.style.width = `${(t / 12) * 100}%`; if (t >= 12) { clearInterval(timer); finish(); } }, 1000);
      };
    }
    done.onclick = async () => {
      if (!watched) return;
      clearInterval(timer);
      try { await api("POST", `/api/pathway/${s.key}/submit`, { watched: true }); closeModal(); toast("Nice! Sent to your mentor to verify."); route(); }
      catch (e) { toast(e.message); }
    };
  }

  async function sendCovenant() {
    try {
      const r = await api("POST", "/api/covenant/send", {});
      modal(`<h2>${ic("mail")} Check your email</h2>
        <p style="margin:12px 0">We've sent the membership covenant to <b>${esc(state.me.me.email)}</b>. Open it, read it, sign it with your name and click <b>I accept</b>.</p>
        <p class="sub">Your mentor then verifies it, and you'll be notified.</p>
        ${r.dev_link ? `<div class="card" style="margin-top:16px;background:var(--gold-100);border-color:var(--gold-300)"><b>Development mode</b>
          <p class="sub" style="margin:6px 0 10px">No email server is set up yet, so here's the link from the email:</p>
          <a class="btn btn-primary btn-sm" href="${esc(r.dev_link)}" target="_blank" rel="noopener">Open the covenant email link</a></div>` : ""}
        <div style="text-align:right;margin-top:16px"><button class="btn btn-soft" data-close>Done</button></div>`);
    } catch (e) { toast(e.message); }
  }

  async function viewGrowth(weekArg) {
    const [m, g] = await Promise.all([loadMe(), api("GET", `/api/growth/mine${weekArg ? `?week=${weekArg}` : ""}`)]);
    const totals = {};
    g.logs.forEach((l) => totals[l.activity] = (totals[l.activity] || 0) + l.amount);
    const ws = new Date(g.week + "T00:00");
    const today = new Date().toISOString().slice(0, 10);
    const label = Object.fromEntries(g.activities.map((a) => [a.key, a]));
    const days = [...Array(7)].map((_, i) => {
      const d = new Date(ws); d.setDate(d.getDate() + i);
      const iso = d.toLocaleDateString("en-CA");
      const entries = g.logs.filter((l) => l.log_date === iso);
      return `<div class="day ${iso === today ? "today" : ""} ${i > 4 ? "weekend" : ""}"><h4>${d.toLocaleDateString("en-GB", { weekday: "short", day: "numeric" })}</h4>
        ${entries.map((l) => `<div class="entry"><span>${esc(label[l.activity]?.label.split(" ")[0])} · ${num(l.amount)}</span><button data-del="${l.id}" aria-label="Remove">${ic("x")}</button></div>`).join("")}</div>`;
    }).join("");
    const prev = new Date(ws); prev.setDate(prev.getDate() - 7);
    const next = new Date(ws); next.setDate(next.getDate() + 7);
    const isThis = g.week === m.week;
    view.innerHTML = `<div class="fade-in">
      <div class="page-head"><div><h1>${T("dash.growth.title")}</h1><p>${g.can_edit_plan ? T("dash.growth.lede.leader") : T("dash.growth.lede")}</p>
        ${g.can_edit_plan ? `<a class="btn btn-soft btn-sm" href="#leader-plan" style="margin-top:10px">${ic("edit")}Edit the leaders' plan</a>` : ""}</div>
        <div class="week-nav"><a class="btn btn-soft btn-sm" href="#growth/${prev.toLocaleDateString("en-CA")}">← Previous</a>
        <b>Week of ${weekLabel(g.week)}</b>${isThis ? "" : `<a class="btn btn-soft btn-sm" href="#growth/${next.toLocaleDateString("en-CA")}">Next →</a>`}</div></div>
      <div class="card" style="margin-bottom:16px"><div class="card-head"><h3>${ic("plus")}${T("dash.growth.log")}</h3><span class="sub">Tap one</span></div>
        <div class="quick">${g.activities.map((a) => `<button data-log="${a.key}">${ic(ICON[a.key] || "sprout")}${esc(a.label)}<small>${num(totals[a.key] || 0)} / ${a.target} ${esc(a.unit)}</small></button>`).join("")}</div></div>
      <div class="grid g3">
        <div class="card span2"><div class="card-head"><h3>${ic("path")}This week, day by day</h3></div>
          ${g.logs.length ? "" : `<p class="empty-line">${ic("info")}<span><b>${T("dash.empty.week")}</b> ${T("dash.empty.week.d")}</span></p>`}<div class="days">${days}</div></div>
        <div class="card"><div class="card-head"><h3>${ic("sprout")}Week score</h3><span class="score ${week(totals, g.activities) >= 80 ? "hi" : ""}">${week(totals, g.activities)}%</span></div>
          <div class="list">${g.activities.map((a) => {
            const p = Math.min(100, Math.round(100 * (totals[a.key] || 0) / a.target));
            return `<div class="list-row"><span class="grow"><b>${esc(a.label)}</b><span>${esc(a.hint)}</span></span><span class="cell-bar ${p >= 100 ? "full" : ""}"><i style="--w:${p}%"></i>${p}%</span></div>`;
          }).join("")}</div></div>
      </div></div>`;
    $$("[data-log]").forEach((b) => b.onclick = () => logModal(label[b.dataset.log], isThis ? today : g.week));
    $$("[data-del]").forEach((b) => b.onclick = async () => { await api("DELETE", `/api/growth/${b.dataset.del}`); toast("Removed."); viewGrowth(weekArg); });
  }
  const week = (totals, acts) => Math.round(100 * acts.reduce((s, a) => s + Math.min(1, (totals[a.key] || 0) / a.target), 0) / acts.length);

  function logModal(a, date) {
    const presets = a.step < 1 ? [0.5, 1, 1.5, 2] : [1, 2, 3];
    const md = modal(`<h2>${ic(ICON[a.key] || "sprout")} ${esc(a.label)}</h2><p class="sub" style="margin:6px 0 16px">${esc(a.hint)}. Target: ${a.target} ${esc(a.unit)} a week.</p>
      <div class="form-grid"><label class="f">How many ${esc(a.unit)}?<input id="lamt" type="number" min="${a.step}" max="${Math.max(12, a.target * 4)}" step="${a.step}" value="${presets[1]}" inputmode="decimal"></label>
      <label class="f">Day<input id="ldate" type="date" value="${date}" max="${new Date().toLocaleDateString("en-CA")}"></label></div>
      <div style="display:flex;gap:8px;margin-top:12px;flex-wrap:wrap">${presets.map((p) => `<button class="btn btn-soft btn-sm" data-p="${p}">${p} ${esc(a.unit)}</button>`).join("")}</div>
      <label class="f" style="margin-top:14px">Note (optional)<input id="lnote" placeholder="e.g. Prayed with my cell group"></label>
      <div style="display:flex;justify-content:flex-end;gap:10px;margin-top:18px"><button class="btn btn-soft" data-close>Cancel</button><button class="btn btn-primary" id="lsave">Save</button></div>`);
    $$("[data-p]", md).forEach((b) => b.onclick = () => { $("#lamt").value = b.dataset.p; });
    $("#lsave", md).onclick = async () => {
      try { await api("POST", "/api/growth", { activity: a.key, amount: $("#lamt").value, date: $("#ldate").value, note: $("#lnote").value });
        closeModal(); toast(`Logged ${$("#lamt")?.value || ""} ${a.unit}. Keep going!`); route(); }
      catch (e) { toast(e.message); }
    };
  }

  // The Library: coming soon. Shows what will be in it, so people know what to look forward to.
  async function viewLibrary() {
    const item = (n, icon) => `<div class="card lib-card"><span class="lib-ic">${ic(icon)}</span><h3>${T(`dash.library.t${n}`)}</h3><p>${T(`dash.library.d${n}`)}</p></div>`;
    view.innerHTML = `<div class="fade-in"><div class="page-head"><div><h1>${T("dash.library.title")} <span class="chip soon-chip">Coming soon</span></h1><p>${T("dash.library.lede")}</p></div></div>
      <div class="grid g3">${item(1, "play")}${item(2, "mic")}${item(3, "calendar")}</div>
      <p class="lib-note">${ic("bell")}${T("dash.library.note")}</p></div>`;
  }

  async function viewProfile() {
    const m = await loadMe(), me = m.me;
    const y = Number(m.session_now.slice(0, 4));
    const sessions = (from, to) => [...Array(to - from + 1)].map((_, i) => `${from + i}/${from + i + 1}`);
    const opt = (list, v) => list.map((s) => `<option ${s === v ? "selected" : ""}>${esc(s)}</option>`).join("");
    view.innerHTML = `<div class="fade-in"><div class="page-head"><div><h1>${T("dash.profile.title")}</h1><p>${T("dash.profile.lede")}</p></div></div>
      <div class="grid g3"><div class="card span2"><div class="form-grid">
        <label class="f">Full name<input id="pname" value="${esc(me.name)}"></label>
        <label class="f">Phone<input id="pphone" value="${esc(me.phone)}"></label>
        <label class="f">Department<select id="pdept">${m.colleges.map((c) => `<optgroup label="${esc(c.name)}">${c.departments.map((d) => `<option ${d === me.department ? "selected" : ""}>${esc(d)}</option>`).join("")}</optgroup>`).join("")}</select></label>
        <label class="f">Level<select id="plevel">${opt(["100", "200", "300", "400", "500"], me.level)}</select></label>
        <label class="f">Session joined<select id="pjoin">${opt(sessions(y - 6, y), me.session_joined)}</select></label>
        <label class="f">Expected graduation<select id="pgrad">${opt(sessions(y - 1, y + 6), me.grad_session)}</select></label>
      </div><div style="text-align:right;margin-top:18px"><button class="btn btn-primary" id="psave">Save changes</button></div></div>
      <div class="card"><h3>${ic("user")}Your account</h3>${SHOWS_ROLE(me.role) ? `<div style="margin:14px 0">${roleChip(me.role)}</div>` : ""}<p class="sub">Email: ${esc(me.email)}</p>
        <p class="sub">Joined ${fmtDate(me.created_at)}</p><p class="sub">Current session: ${esc(m.session_now)}</p></div></div>
      <div class="grid g2" style="margin-top:16px">
        <div class="card"><h3>${ic("user")}Your photo</h3>
          <p class="sub" style="margin:6px 0 14px">${["leader", "pastor"].includes(me.role) ? "Shown in Meet the team on the website, and in your menu." : "Shown in your menu."} A clear photo of your face works best.</p>
          <div class="photo-edit"><div class="photo-frame" id="pframe">${me.photo ? `<img src="/photo/${me.id}.jpg?v=${esc(me.photo)}" alt="Your photo">` : `<span>${initials(me.name)}</span>`}</div>
            <div class="photo-tools"><label class="btn btn-soft btn-sm">${ic("plus")}${me.photo ? "Change photo" : "Choose a photo"}<input type="file" id="pfile" accept="image/*" hidden></label>
              <label class="f" id="pmove" hidden>Move up or down<input type="range" id="ppos" min="0" max="100" value="30"></label>
              <button class="btn btn-primary btn-sm" id="psavephoto" hidden>${ic("check")}Save photo</button>
              ${me.photo ? `<button class="btn btn-soft btn-sm" id="prmphoto">Remove</button>` : ""}</div></div></div>
        ${["leader", "pastor"].includes(me.role) || ME.is_master ? `<div class="card"><h3>${ic("crown")}On the website</h3>
          <p class="sub" style="margin:6px 0 14px">How you appear in <a href="/#leaders" target="_blank" rel="noopener">Meet the team</a>.</p>
          <div class="form-grid"><label class="f">Title<input id="ptitle" maxlength="40" value="${esc(me.title || "")}" placeholder="e.g. Team Lead"></label>
            <label class="f">What you do<input id="pposition" maxlength="90" value="${esc(me.position || "")}" placeholder="e.g. Leads the Engineering team"></label></div>
          <div style="text-align:right;margin-top:14px"><button class="btn btn-primary btn-sm" id="psaveweb">Save</button></div></div>` : ""}
      </div>
      <div class="card" style="margin-top:16px"><h3>${ic("bell")}Notifications on this phone</h3><div id="push-settings" style="margin-top:12px"></div></div></div>`;
    pushSettings($("#push-settings"));
    // The photo is cropped to the Meet the team shape (3:4) and shrunk in the browser, so uploads stay small on data.
    let img = null;
    const crop = () => {
      const W = 600, H = 800, c = document.createElement("canvas"); c.width = W; c.height = H;
      const s = Math.max(W / img.width, H / img.height), w = img.width * s, h = img.height * s;
      c.getContext("2d").drawImage(img, (W - w) / 2, (H - h) * Number($("#ppos").value) / 100, w, h);
      return c;
    };
    const preview = () => { const c = crop(); c.className = "photo-canvas"; $("#pframe").replaceChildren(c); };
    $("#pfile").onchange = (e) => {
      const f = e.target.files[0]; if (!f) return;
      const url = URL.createObjectURL(f), im = new Image();
      im.onload = () => { img = im; $("#pmove").hidden = false; $("#psavephoto").hidden = false; preview(); };
      im.onerror = () => toast("That photo can't be opened here. Try a JPG or PNG.");
      im.src = url;
    };
    $("#ppos").oninput = () => img && preview();
    $("#psavephoto").onclick = async () => {
      try { await api("POST", "/api/me/photo", { image: crop().toDataURL("image/jpeg", 0.85) }); toast("Photo saved."); state.me = null; location.reload(); }
      catch (e) { toast(e.message); }
    };
    $("#prmphoto")?.addEventListener("click", async () => {
      if (!confirm("Remove your photo?")) return;
      await api("POST", "/api/me/photo", { remove: true }); toast("Photo removed."); location.reload();
    });
    $("#psaveweb")?.addEventListener("click", async () => {
      try { await api("POST", "/api/me", { title: $("#ptitle").value, position: $("#pposition").value }); toast("Saved. It's on the website now."); }
      catch (e) { toast(e.message); }
    });
    $("#psave").onclick = async () => {
      try { await api("POST", "/api/me", { name: $("#pname").value, phone: $("#pphone").value, department: $("#pdept").value, level: $("#plevel").value,
        session_joined: $("#pjoin").value, grad_session: $("#pgrad").value }); toast("Saved."); }
      catch (e) { toast(e.message); }
    };
  }

  // ---------------------------------------------------------------- leader views
  async function viewOverview() {
    const o = await api("GET", "/api/overview");
    const c = o.counts, order = HIERARCHY.filter((r) => r !== "pastor" && (r !== "leader" || isPastor));
    const maxC = Math.max(1, ...order.map((r) => c[r] || 0));
    view.innerHTML = `<div class="fade-in">
      <div class="page-head"><div><h1>${isPastor ? T("dash.overview.title.pastor") : T("dash.overview.title.leader")}</h1><p>${isPastor ? T("dash.overview.lede.pastor") : T("dash.overview.lede.leader")} Week of ${weekLabel(o.week)}.</p></div>
        <a class="btn btn-primary" href="#verify">${ic("shield")}Verify ${o.pending ? `(${o.pending})` : ""}</a></div>
      ${o.signups.length ? `<div class="card signup-card"><div class="card-head"><h3>${ic("users")}New sign-ups waiting for you<span class="count">${o.signups.length}</span></h3>
        ${o.signups.length > 3 ? `<a class="btn btn-soft btn-sm" href="#signups">See all</a>` : ""}</div>${o.signups.slice(0, 3).map(signupRow).join("")}</div>` : ""}
      <div class="grid g4">
        <div class="card kpi"><span class="label">${ic("users")}People</span><span class="value">${num(o.total)}</span><span class="delta">+${o.new_30} in the last 30 days</span></div>
        <div class="card kpi"><span class="label">${ic("sprout")}Active this week</span><span class="value">${num(o.active)}</span><span class="delta">${o.total ? Math.round(100 * o.active / o.total) : 0}% logged the Growth Plan</span></div>
        <div class="card kpi"><span class="label">${ic("flame")}Prayer this week</span><span class="value">${num(o.prayer_week)} <small>h</small></span><span class="delta">${num(o.prayer_all)} hours all time</span></div>
        <div class="card kpi"><span class="label">${ic("shield")}Waiting for you</span><span class="value">${num(o.pending)}</span><span class="delta">Steps to verify</span></div>
      </div>
      <div class="grid g3" style="margin-top:16px">
        <div class="card span2"><div class="card-head"><h3>${ic("chart")}Team prayer hours, last 8 weeks</h3></div>${barChart(o.series, { height: 220 })}</div>
        <div class="card"><div class="card-head"><h3>${ic("path")}By stage</h3></div><div class="funnel">${order.map((r) =>
          `<div class="funnel-row"><span>${ROLE[r]}</span><span class="bar-bg"><span class="bar-fill" style="width:${100 * (c[r] || 0) / maxC}%;display:block"></span></span><b>${c[r] || 0}</b></div>`).join("")}</div>
          <div class="card-head" style="margin:22px 0 10px"><h3>${ic("grad")}In school</h3></div>
          <div class="funnel">${Object.entries(o.school).map(([k, v]) => `<div class="funnel-row"><span>${SCHOOL[k][0]}</span><span class="bar-bg"><span class="bar-fill" style="width:${o.total ? 100 * v / o.total : 0}%;display:block;background:var(--gold-500)"></span></span><b>${v}</b></div>`).join("")}</div></div>
      </div>
      <div class="grid g2" style="margin-top:16px">
        <div class="card"><div class="card-head"><h3>${ic("users")}Newest people</h3><a class="btn btn-soft btn-sm" href="#people">See everyone</a></div>
          <div class="list">${o.newest.map((p) => `<a class="list-row" href="#person/${p.id}"><span class="avatar sm">${initials(p.name)}</span><span class="grow"><b>${esc(p.name)}</b><span>${esc(p.department)} · ${ago(p.created_at)}</span></span>${roleChip(p.role)}</a>`).join("") || `<p class="sub">No one yet.</p>`}</div></div>
        <div class="card"><div class="card-head"><h3>${ic("crown")}Recent stage changes</h3></div>
          <ul class="timeline">${o.promotions.map((p) => `<li><div><b>${esc(p.name)}</b> became a ${ROLE[p.to_role]}<small>${esc(p.reason || "")} · ${ago(p.created_at)}</small></div></li>`).join("") || `<p class="sub">Promotions will show here.</p>`}</ul></div>
      </div></div>`;
    wireCharts();
    wireSignups(viewOverview);
    setSignupCount(o.signups.length);
  }

  let peopleFilter = { q: "", role: "all", school: "all", level: "all", session: "all", infl: "all", plat: "all", nav: "all", sort: "name" };
  async function viewPeople() {
    const d = await api("GET", "/api/people");
    const counts = { all: d.people.length };
    d.people.forEach((p) => counts[p.role] = (counts[p.role] || 0) + 1);
    const roles = ["all", ...(isPastor ? ["leader"] : []), "subleader", "disciple", "member", "community"];
    view.innerHTML = `<div class="fade-in">
      <div class="page-head"><div><h1>${T("dash.nav.people")}</h1><p>${isPastor ? T("dash.people.lede.pastor") : T("dash.people.lede.leader")}</p></div>
        ${FOLLOW && leads ? `<button class="btn btn-primary" id="addperson">${ic("plus")}Add a person</button>` : ""}</div>
      <div class="toolbar"><div class="tabs" id="rtabs">${roles.map((r) => `<button data-r="${r}" class="${peopleFilter.role === r ? "on" : ""}">${r === "all" ? "Everyone" : r === "community" ? ROLE[r] : ROLE[r] + "s"}<span>${counts[r] || 0}</span></button>`).join("")}</div>
        <div class="search">${ic("search")}<input id="q" placeholder="Search by name or department" value="${esc(peopleFilter.q)}"></div>
        <select id="sch"><option value="all">Any school status</option><option value="in_school">In school</option><option value="graduated">Graduated</option><option value="left">Left school</option></select></div>
      <div class="toolbar" id="ftools"><select id="flv"><option value="all">Any level</option>${ACADEMIC.map((l) => `<option value="${l}">${l} level</option>`).join("")}<option value="none">Level not set</option></select>
        <select id="fses"><option value="all">Any session joined</option>${[...new Set(d.people.map((p) => p.session_joined).filter(Boolean))].sort().map((s) => `<option>${esc(s)}</option>`).join("")}</select>
        <select id="finf"><option value="all">Influencers: everyone</option><option value="infl">Influencers (incl. HOCs)</option><option value="hoc">HOCs only</option></select>
        <select id="fpl"><option value="all">Platform: any</option><option value="1">Joined the platform</option><option value="0">Not on the platform</option></select>
        <select id="fnv"><option value="all">Navigator: any</option><option value="1">Joined Navigator</option><option value="0">Not on Navigator</option></select>
        <select id="fso"><option value="name">Sort: name</option><option value="level_asc">Level, low to high</option><option value="level_desc">Level, high to low</option><option value="ses_asc">Session joined, oldest first</option><option value="ses_desc">Session joined, newest first</option><option value="joined_new">Recently added first</option><option value="joined_old">Added longest ago first</option></select></div>
      <p class="sub" id="pcount" style="margin:-4px 0 10px"></p>
      <div class="card"><div class="table-wrap"><table><thead><tr><th>Person</th><th>Stage</th><th>Department</th><th>Level</th><th>Session</th>${FOLLOW ? "<th>Path level</th>" : ""}${isPastor ? "<th>Leader</th>" : ""}<th class="num">Prayer (wk)</th><th class="num">Week score</th></tr></thead>
        <tbody id="rows"></tbody></table></div></div></div>`;
    $("#sch").value = peopleFilter.school;
    [["#flv", "level"], ["#fses", "session"], ["#finf", "infl"], ["#fpl", "plat"], ["#fnv", "nav"], ["#fso", "sort"]].forEach(([s, k]) => { $(s).value = peopleFilter[k]; $(s).onchange = (e) => { peopleFilter[k] = e.target.value; draw(); }; });
    const lv = (p) => parseInt(p.level, 10) || 0, ses = (p) => parseInt((p.session_joined || "").split("/")[0], 10) || 0;
    const SORTS = { name: (a, b) => a.name.localeCompare(b.name), level_asc: (a, b) => (lv(a) || 999) - (lv(b) || 999), level_desc: (a, b) => lv(b) - lv(a),
      ses_asc: (a, b) => (ses(a) || 9999) - (ses(b) || 9999), ses_desc: (a, b) => ses(b) - ses(a),
      joined_new: (a, b) => String(b.created_at).localeCompare(String(a.created_at)), joined_old: (a, b) => String(a.created_at).localeCompare(String(b.created_at)) };
    const draw = () => {
      const q = peopleFilter.q.toLowerCase(), f = peopleFilter;
      const rows = d.people.filter((p) => (f.role === "all" || p.role === f.role) && (f.school === "all" || p.school === f.school)
        && (f.level === "all" || (f.level === "none" ? !p.level : p.level === f.level)) && (f.session === "all" || p.session_joined === f.session)
        && (f.infl === "all" || (f.infl === "hoc" ? p.hoc : p.influencer)) && (f.plat === "all" || String(Number(p.on_platform)) === f.plat) && (f.nav === "all" || String(Number(p.on_navigator)) === f.nav)
        && (!q || (p.name + " " + p.department).toLowerCase().includes(q))).sort(SORTS[f.sort] || SORTS.name);
      $("#pcount").textContent = `${rows.length} of ${d.people.length} people · ${d.people.filter((p) => p.influencer).length} influencers, ${d.people.filter((p) => p.hoc).length} of them HOCs`;
      $("#rows").innerHTML = rows.map((p) => `<tr class="click" data-id="${p.id}"><td><div class="person-cell"><span class="avatar sm">${initials(p.name)}</span><div><b>${esc(p.name)}</b><span>${esc(p.email || "Added by hand")}</span>${tags(p) ? `<div style="margin-top:4px">${tags(p)}</div>` : ""}</div></div></td>
        <td>${roleChip(p.role)}</td><td>${esc(p.department)}</td><td>${esc(p.level || "–")}</td><td><span class="chip ${SCHOOL[p.school][1]}">${esc(p.session_joined)} · ${SCHOOL[p.school][0]}</span></td>
        ${FOLLOW ? levelCell(p) : ""}${isPastor ? `<td>${esc(p.leader?.name || "None")}</td>` : ""}<td class="num">${num(p.week.prayer || 0)} h</td>
        <td class="num"><span class="score ${p.week_score >= 80 ? "hi" : ""}">${p.week_score}%</span></td></tr>`).join("")
        || `<tr><td colspan="9">${empty("users", "people")}</td></tr>`;
      $$("#rows tr[data-id]").forEach((tr) => tr.onclick = () => location.hash = `#person/${tr.dataset.id}`);
    };
    $$("#rtabs button").forEach((b) => b.onclick = () => { peopleFilter.role = b.dataset.r; $$("#rtabs button").forEach((x) => x.classList.toggle("on", x === b)); draw(); });
    $("#q").oninput = (e) => { peopleFilter.q = e.target.value; draw(); };
    $("#sch").onchange = (e) => { peopleFilter.school = e.target.value; draw(); };
    $("#addperson")?.addEventListener("click", addPersonModal);
    draw();
  }

  async function viewPerson(id) {
    const [d, ppl] = await Promise.all([api("GET", `/api/people/${id}`), isPastor ? api("GET", "/api/people") : null]);
    const p = d.person;
    view.innerHTML = `<div class="fade-in">
      <a class="btn btn-soft btn-sm" href="#people" style="margin-bottom:16px">← People</a>
      <div class="card" style="margin-bottom:16px"><div class="profile-head"><span class="avatar lg">${initials(p.name)}</span>
        <div style="flex:1;min-width:220px"><h1>${esc(p.name)}</h1><div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px">${roleChip(p.role)}<span class="chip ${SCHOOL[p.school][1]}">${ic("grad")}${SCHOOL[p.school][0]}</span></div></div>
        <div style="display:flex;gap:8px;flex-wrap:wrap">${p.phone ? `<a class="btn btn-soft btn-sm" href="https://wa.me/${esc(p.phone.replace(/^0/, "234").replace(/\D/g, ""))}" target="_blank" rel="noopener">WhatsApp</a>` : ""}
          <a class="btn btn-soft btn-sm" href="mailto:${esc(p.email)}">${ic("mail")}Email</a></div></div>
        <div class="facts" style="margin-top:20px">
          <div class="fact"><span>Department</span><b>${esc(p.department)}</b></div><div class="fact"><span>College</span><b>${esc(p.college)}</b></div>
          <div class="fact"><span>Level</span><b>${esc(p.level)}</b></div><div class="fact"><span>Session joined</span><b>${esc(p.session_joined)}</b></div>
          <div class="fact"><span>Graduates</span><b>${esc(p.grad_session)}</b></div><div class="fact"><span>Mentor</span><b>${esc(p.leader?.name || (p.role === "leader" ? "All the pastors" : "None"))}</b></div>
          <div class="fact"><span>Joined CIM</span><b>${fmtDate(p.created_at)}</b></div><div class="fact"><span>Phone</span><b>${esc(p.phone || "Not given")}</b></div></div></div>
      ${GROWS(p.role) ? `<div class="grid g3">
        <div class="card span2"><div class="card-head"><h3>${ic("flame")}Prayer, last 8 weeks</h3><span class="sub">${num(d.lifetime.prayer)} hours since joining</span></div>${barChart(d.series, { target: (d.activities.find((a) => a.key === "prayer") || {}).target })}</div>
        <div class="card"><h3>${ic("sprout")}All-time Growth Plan</h3><div class="list" style="margin-top:6px">${d.activities
          .map((a) => `<div class="list-row"><span class="grow"><b>${esc(a.label)}</b><span>This week: ${num(p.week[a.key] || 0)}</span></span><b>${num(d.lifetime[a.key])}</b></div>`).join("")}</div></div>
      </div>` : `<div class="card"><p class="sub">${p.role === "pastor" ? `${esc(p.name)} is a Pastor. Pastors don't keep a Growth Plan.` : `${esc(p.name)} is a ${ROLE[p.role]}. The Growth Plan starts when they're commissioned as a Disciple.`}</p></div>`}
      <div class="grid g3" style="margin-top:16px">
        <div class="span2">${d.pathway.map((t) => trackCard({ ...t, open: false })).join("")}</div>
        <div class="grid" style="align-content:start">
          ${FOLLOW && d.follow ? followCards(p, d) : ""}
          ${personExtras(p, d)}
          <div class="card"><h3>${ic("crown")}Change stage</h3><p class="sub" style="margin:6px 0 12px">${isPastor ? "Pastors can set any stage." : "Leaders can set stages up to Disciple."} ${isPastor ? "Sub-team Leaders are made by finishing their journey, but you can set it by hand to correct a mistake." : "Sub-team Leaders are made by finishing their journey."}</p>
            <select id="newrole">${d.can_promote_to.map((r) => `<option value="${r}">${ROLE[r]}</option>`).join("")}</select>
            <input id="rreason" placeholder="Reason (optional)" style="margin-top:8px"><button class="btn btn-primary btn-block" id="setrole" style="margin-top:10px">Update stage</button></div>
          ${d.subs.length || p.sub ? `<div class="card"><h3>${ic("users")}Accountable to</h3><p class="sub" style="margin:6px 0 12px">A sub-team leader in ${p.leader ? esc(p.leader.name.split(" ")[0]) + "'s" : "the"} team.</p>
            <select id="subsel"><option value="">No sub-team leader</option>${d.subs.map((x) => `<option value="${x.id}" ${p.sub?.id === x.id ? "selected" : ""}>${esc(x.name)}</option>`).join("")}</select></div>` : ""}
          <div class="card"><h3>${ic("grad")}School status</h3><select id="school" style="margin-top:12px"><option value="auto">Automatic (from graduation session)</option><option value="in_school">In school</option><option value="graduated">Graduated</option><option value="left">Left school</option></select></div>
          ${isPastor || p.leader?.id === ME.id ? `<div class="card"><h3>${ic("check")}Attendance</h3>
            <p class="sub" style="margin:6px 0 12px">${isPastor ? "The general attendance admin takes and verifies attendance for all of CIM Lasustech. A team helper does it for their team." : "A team helper takes and verifies attendance for your team."}</p>
            <select id="attrole">${isPastor ? `<option value="general" ${p.attendance_role === "general" ? "selected" : ""}>General attendance admin (everyone)</option>` : ""}
              <option value="team" ${p.attendance_role === "team" ? "selected" : ""}>Attendance helper for ${p.leader ? esc(p.leader.name.split(" ")[0]) + "'s" : "their"} team</option>
              <option value="" ${!p.attendance_role ? "selected" : ""}>No attendance role</option></select></div>` : ""}
          ${isPastor && !["leader", "pastor"].includes(p.role) ? `<div class="card"><h3>${ic("handshake")}Mentor</h3><select id="assign" style="margin-top:12px"><option value="auto">Match automatically</option>${ppl.leaders.filter((l) => l.id !== p.id).map((l) => `<option value="${l.id}" ${p.leader?.id === l.id ? "selected" : ""}>${esc(l.name)} · ${esc(l.department)}</option>`).join("")}</select>
            <button class="btn btn-soft btn-block" id="doassign" style="margin-top:10px">Reassign</button></div>` : ""}
          ${isPastor || p.leader?.id === ME.id ? `<div class="card"><h3>🎬 Media team</h3>
            <p class="sub" style="margin:6px 0 12px">The media team uses the Schedule: they plan shoots, drop content ideas and get reminders.</p>
            <label class="checkline"><input type="checkbox" id="mediaon" ${p.media ? "checked" : ""}> On the media team</label></div>` : ""}
          <div class="card"><h3>${ic("path")}History</h3><ul class="timeline" style="margin-top:12px">
            ${d.history.map((h) => `<li><div>${ROLE[h.from_role] || "New"} → <b>${ROLE[h.to_role]}</b><small>${esc(h.reason)} · ${fmtDate(h.created_at)}</small></div></li>`).join("")}
            ${d.assignments.map((a) => `<li><div>Assigned to <b>${esc(a.leader_name || "nobody")}</b><small>${esc(a.reason)} · ${fmtDate(a.created_at)}</small></div></li>`).join("")}</ul>
            ${d.history.length || d.assignments.length ? "" : `<p class="sub">${T("dash.empty.history")}</p>`}</div>
        </div></div></div>`;
    wireCharts();
    if (FOLLOW && d.follow && TRACKED_ROLES.includes(p.role)) wireFollow(id, p, d);
    wirePersonExtras(id, p);
    $("#school").value = p.school_mode;
    $("#subsel")?.addEventListener("change", async (e) => {
      try { await api("POST", `/api/people/${id}/sub`, { sub_id: Number(e.target.value) || null }); toast(e.target.value ? "Done. Their sub-team leader has been told." : "Removed."); }
      catch (err) { toast(err.message); viewPerson(id); }
    });
    $("#school").onchange = async (e) => { await api("POST", `/api/people/${id}/school`, { status: e.target.value }); toast("School status saved."); };
    $("#mediaon")?.addEventListener("change", async (e) => {
      try { await api("POST", `/api/people/${p.id}/media`, { on: e.target.checked }); toast(e.target.checked ? `${p.name.split(" ")[0]} is on the media team.` : "Taken off the media team."); }
      catch (err) { e.target.checked = !e.target.checked; toast(err.message); }
    });
    $("#attrole")?.addEventListener("change", async (e) => {
      try { await api("POST", `/api/people/${id}/attendance-role`, { role: e.target.value }); toast(e.target.value ? "Done. They've been told." : "Attendance role removed."); }
      catch (err) { toast(err.message); viewPerson(id); }
    });
    $("#setrole").onclick = async () => {
      try { await api("POST", `/api/people/${id}/role`, { role: $("#newrole").value, reason: $("#rreason").value }); toast("Stage updated. They've been emailed."); viewPerson(id); }
      catch (e) { toast(e.message); }
    };
    if (isPastor && $("#doassign")) $("#doassign").onclick = async () => {
      try { await api("POST", `/api/people/${id}/assign`, { leader_id: $("#assign").value === "auto" ? "auto" : Number($("#assign").value) }); toast("Mentor updated."); viewPerson(id); }
      catch (e) { toast(e.message); }
    };
  }

  let teamPlan = "disciple";
  async function viewTeamGrowth(weekArg) {
    const d = await api("GET", `/api/growth/team?plan=${teamPlan}${weekArg ? `&week=${weekArg}` : ""}`);
    const ws = new Date(d.week + "T00:00");
    const prev = new Date(ws); prev.setDate(prev.getDate() - 7);
    const next = new Date(ws); next.setDate(next.getDate() + 7);
    const thisWeek = new Date(); const isThis = next > thisWeek;
    let act = "all";
    view.innerHTML = `<div class="fade-in">
      <div class="page-head"><div><h1>${T("dash.teamgrowth.title")}</h1><p>${T("dash.teamgrowth.lede")} Week of ${weekLabel(d.week)}.</p>
        ${d.can_see_leaders ? `<div class="tabs" id="ptabs" style="margin-top:12px"><button data-p="disciple" class="${d.plan === "disciple" ? "on" : ""}">Disciples</button><button data-p="leader" class="${d.plan === "leader" ? "on" : ""}">Leaders</button></div>` : ""}
        ${d.plan === "leader" ? `<a class="btn btn-soft btn-sm" href="#leader-plan" style="margin-top:10px">${ic("edit")}Edit the leaders' plan</a>` : ""}</div>
        <div class="week-nav"><a class="btn btn-soft btn-sm" href="#team-growth/${prev.toLocaleDateString("en-CA")}">← Previous</a>${isThis ? "" : `<a class="btn btn-soft btn-sm" href="#team-growth/${next.toLocaleDateString("en-CA")}">Next →</a>`}</div></div>
      <div class="grid g4" style="margin-bottom:16px">${d.activities.slice(0, 4).map((a) => {
        const doing = d.people.filter((p) => (p.week[a.key] || 0) > 0).length;
        return `<div class="card kpi"><span class="label">${ic(ICON[a.key] || "sprout")}${esc(a.label)}</span><span class="value">${doing}<small> / ${d.people.length}</small></span><span class="delta">doing it this week</span></div>`;
      }).join("")}</div>
      <div class="card" style="margin-bottom:16px"><div class="card-head"><h3>${ic("chart")}Team totals, last 8 weeks</h3>
        <div class="tabs" id="atabs">${d.activities.map((a, i) => `<button data-a="${a.key}" class="${i === 0 ? "on" : ""}">${esc(a.label)}</button>`).join("")}</div></div>
        <div id="tchart">${d.activities.length ? barChart(d.series[d.activities[0].key], { unit: d.activities[0].unit }) : ""}</div></div>
      <div class="card"><div class="card-head"><h3>${ic("users")}Everyone this week</h3><div class="search" style="max-width:320px">${ic("search")}<input id="gq" placeholder="Search"></div></div>
        <div class="table-wrap"><table><thead><tr><th>Person</th>${d.activities.map((a) => `<th>${esc(a.label)}</th>`).join("")}<th class="num">Score</th></tr></thead><tbody id="grows"></tbody></table></div></div></div>`;
    wireCharts();
    $$("#ptabs button").forEach((b) => b.onclick = () => { teamPlan = b.dataset.p; viewTeamGrowth(weekArg); });
    $$("#atabs button").forEach((b) => b.onclick = () => {
      $$("#atabs button").forEach((x) => x.classList.toggle("on", x === b));
      const a = d.activities.find((x) => x.key === b.dataset.a);
      $("#tchart").innerHTML = barChart(d.series[a.key], { unit: a.unit }); wireCharts($("#tchart"));
    });
    const draw = (q = "") => {
      $("#grows").innerHTML = d.people.filter((p) => !q || p.name.toLowerCase().includes(q)).map((p) => `<tr class="click" data-id="${p.id}">
        <td><div class="person-cell"><span class="avatar sm">${initials(p.name)}</span><div><b>${esc(p.name)}</b><span>${ROLE[p.role]}</span></div></div></td>
        ${d.activities.map((a) => { const v = p.week[a.key] || 0, pc = Math.min(100, Math.round(100 * v / a.target));
          return `<td><span class="cell-bar ${pc >= 100 ? "full" : ""}"><i style="--w:${pc}%"></i>${num(v)}/${a.target}</span></td>`; }).join("")}
        <td class="num"><span class="score ${p.week_score >= 80 ? "hi" : ""}">${p.week_score}%</span></td></tr>`).join("")
        || `<tr><td colspan="${d.activities.length + 2}">${d.people.length ? empty("users", "people") : empty("sprout", "teamgrowth")}</td></tr>`;
      $$("#grows tr").forEach((tr) => tr.onclick = () => location.hash = `#person/${tr.dataset.id}`);
    };
    $("#gq").oninput = (e) => draw(e.target.value.toLowerCase());
    draw();
  }

  async function viewVerify() {
    const d = await api("GET", "/api/verify");
    setVerifyCount(d.items.length);
    view.innerHTML = `<div class="fade-in">
      <div class="page-head"><div><h1>${T("dash.verify.title")}</h1><p>${T("dash.verify.lede")}</p></div></div>
      ${d.items.length ? d.items.map((v) => `<div class="vrow" data-id="${v.id}">
        <div class="person-cell"><span class="avatar">${initials(v.name)}</span><div><b><a href="#person/${v.user_id}">${esc(v.name)}</a> · ${esc(v.step_title)}</b>
          <p>${esc(v.track)} · ${ROLE[v.role]} · ${esc(v.department)} · ${ago(v.submitted_at)}</p>${v.note ? `<p>“${esc(v.note)}”</p>` : ""}</div></div>
        <div class="actions"><button class="btn btn-soft btn-sm" data-act="reject">Send back</button><button class="btn btn-primary btn-sm" data-act="approve">${ic("check")}Verify</button></div></div>`).join("")
      : emptyCard("shield", "verify")}</div>`;
    $$(".vrow").forEach((row) => $$("[data-act]", row).forEach((b) => b.onclick = async () => {
      let reason = "";
      if (b.dataset.act === "reject") { reason = prompt("What should they do again?") || ""; if (!reason) return; }
      try {
        const r = await api("POST", `/api/verify/${row.dataset.id}`, { action: b.dataset.act, reason });
        row.style.transition = "opacity .3s, transform .3s"; row.style.opacity = 0; row.style.transform = "translateX(30px)";
        setTimeout(() => { row.remove(); setVerifyCount($$(".vrow").length); if (!$$(".vrow").length) viewVerify(); }, 300);
        toast(r.promoted ? `Verified, and promoted to ${ROLE[r.promoted]}!` : b.dataset.act === "approve" ? "Verified." : "Sent back.");
      } catch (e) { toast(e.message); }
    }));
  }
  function setVerifyCount(n) { const c = $("#verify-count"); if (c) { c.hidden = !n; c.textContent = n; } }

  async function viewMyPeople() {
    const d = await api("GET", "/api/my-people");
    view.innerHTML = `<div class="fade-in">
      <div class="page-head"><div><h1>${T("dash.mypeople.title")}</h1><p>${T("dash.mypeople.lede")}</p></div></div>
      ${d.people.length ? `<div class="grid g3">${d.people.map((p) => `<div class="card">
        <div class="list-row"><span class="avatar">${initials(p.name)}</span><div class="grow"><b>${esc(p.name)}</b><span>${esc(p.department || "")}</span></div></div>
        ${p.grows ? `<div style="margin-top:12px;display:flex;justify-content:space-between;align-items:center"><span class="sub">Growth Plan this week</span><span class="score ${p.week_score >= 80 ? "hi" : ""}">${p.week_score}%</span></div>
          <p class="sub" style="margin-top:6px">Prayer: ${num(p.week.prayer || 0)} hours</p>` : `<p class="sub" style="margin-top:12px">Joined ${fmtDate(p.created_at)}</p>`}
        <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:14px">${p.phone ? `<a class="btn btn-soft btn-sm" href="https://wa.me/${esc(p.phone.replace(/^0/, "234").replace(/\D/g, ""))}" target="_blank" rel="noopener">WhatsApp</a>` : ""}
          <a class="btn btn-soft btn-sm" href="mailto:${esc(p.email)}">${ic("mail")}Email</a></div></div>`).join("")}</div>`
      : emptyCard("users", "mypeople", "dash.mypeople.empty")}</div>`;
  }

  // The leaders' Growth Plan: leaders and pastors edit its activities. Prayer stays (the care watch and milestones count it).
  async function viewLeaderPlan() {
    const d = await api("GET", "/api/leader-plan");
    const row = (a = {}) => `<div class="plan-row" data-key="${esc(a.key || "")}">
      <label class="f">Activity<input data-f="label" value="${esc(a.label || "")}" placeholder="e.g. Mentoring calls"></label>
      <label class="f">Weekly target<input data-f="target" type="number" min="0.5" step="0.5" value="${a.target ?? ""}" inputmode="decimal"></label>
      <label class="f">Counted in<input data-f="unit" value="${esc(a.unit || "")}" placeholder="hours, sessions, calls…"></label>
      <label class="f wide">Hint<input data-f="hint" value="${esc(a.hint || "")}" placeholder="What counts, in a few words"></label>
      ${a.key === "prayer" ? `<span class="sub keep">Always in the plan</span>` : `<button class="btn btn-soft btn-sm" data-rm aria-label="Remove">${ic("trash")}</button>`}</div>`;
    view.innerHTML = `<div class="fade-in">
      <div class="page-head"><div><h1>The leaders' <span class="serif">Growth Plan</span></h1><p>What every leader logs each week. Add, rename or remove activities and set the weekly targets. The disciples' plan stays as it is.</p></div></div>
      <div class="card"><div id="prows">${d.activities.map(row).join("")}</div>
        <button class="btn btn-soft btn-sm" id="padd" style="margin-top:6px">${ic("plus")}Add an activity</button></div>
      <div class="save-bar card" style="margin-top:16px"><span class="sub">Past logs keep counting for activities you keep.</span><button class="btn btn-primary" id="psave">Save the plan</button></div></div>`;
    $("#padd").onclick = () => { $("#prows").insertAdjacentHTML("beforeend", row()); $("#prows .plan-row:last-child [data-f=label]").focus(); };
    $("#prows").onclick = (e) => { const x = e.target.closest("[data-rm]"); if (x) x.closest(".plan-row").remove(); };
    $("#psave").onclick = async () => {
      const activities = $$(".plan-row").map((r) => ({ key: r.dataset.key, ...Object.fromEntries($$("[data-f]", r).map((i) => [i.dataset.f, i.value])) }));
      try { await api("POST", "/api/leader-plan", { activities }); state.me = null; toast("Saved. Leaders see the new plan now."); viewLeaderPlan(); }
      catch (e) { toast(e.message); }
    };
  }

  // New sign-ups wait here until their leader (or a pastor) confirms them; only then can they sign in.
  async function viewSignups() {
    const d = await api("GET", "/api/signups");
    setSignupCount(d.items.length);
    view.innerHTML = `<div class="fade-in">
      <div class="page-head"><div><h1>${T("dash.signups.title")}</h1><p>${T("dash.signups.lede")}</p></div></div>
      ${d.items.length ? d.items.map(signupRow).join("")
      : emptyCard("users", "signups")}</div>`;
    wireSignups(viewSignups);
  }
  function signupRow(p) {
    return `<div class="vrow" data-sid="${p.id}"><div class="person-cell"><span class="avatar">${initials(p.name)}</span><div><b>${esc(p.name)}</b>
      <p>${esc(p.department || "No department")}${p.level ? ` · ${esc(p.level)} level` : ""} · signed up ${ago(p.created_at)}</p>
      <p>${esc(p.email)}${p.phone ? ` · ${esc(p.phone)}` : ""}${isPastor && p.leader_name ? ` · matched with ${esc(p.leader_name)}` : ""}</p></div></div>
      <div class="actions"><button class="btn btn-soft btn-sm" data-sact="decline">Decline</button><button class="btn btn-primary btn-sm" data-sact="confirm">${ic("check")}Confirm</button></div></div>`;
  }
  function wireSignups(refresh) {
    $$("[data-sid]").forEach((row) => $$("[data-sact]", row).forEach((b) => b.onclick = async () => {
      const name = $("b", row).textContent, ok = b.dataset.sact === "confirm";
      if (!ok && !confirm(`Decline ${name}? Their account will be removed.`)) return;
      try {
        await api("POST", `/api/signups/${row.dataset.sid}`, { action: b.dataset.sact });
        row.style.transition = "opacity .3s, transform .3s"; row.style.opacity = 0; row.style.transform = "translateX(30px)";
        setTimeout(() => { row.remove(); const left = $$("[data-sid]").length; setSignupCount(left); if (!left) refresh(); }, 300);
        toast(ok ? `${name} is confirmed. We've emailed them to sign in.` : "Declined.");
      } catch (e) { toast(e.message); }
    }));
  }
  function setSignupCount(n) { const c = $("#signup-count"); if (c) { c.hidden = !n; c.textContent = n; } }

  // ---------------------------------------------------------------- pastor views
  async function viewLeaders() {
    const d = await api("GET", "/api/leaders");
    view.innerHTML = `<div class="fade-in">
      <div class="page-head"><div><h1>${T("dash.nav.leaders")}</h1><p>${T("dash.leaders.lede")}</p></div></div>
      <p class="sub" style="margin:-10px 0 16px"><span class="chip good">Green</span> leaders are doing extremely well: their own Growth Plan at 80%+ and most of their people active this week.</p>
      <div class="leader-cards">${d.leaders.map((l) => `<div class="lcard ${(l.own_score === null || l.own_score >= 80) && l.people > 0 && l.engagement >= 60 || l.own_score >= 80 && l.people === 0 ? "thriving" : ""}" data-id="${l.id}">
        <div class="lcard-head"><span class="avatar">${initials(l.name)}</span><div style="flex:1;min-width:0"><b>${esc(l.name)}</b><span>${esc(l.position || ROLE[l.role])} · ${esc(l.department)}</span></div>${roleChip(l.role)}</div>
        <div class="lstats"><div><b>${l.people}</b><span>People</span></div><div><b>${l.engagement}%</b><span>Active</span></div><div><b>${l.pending}</b><span>To verify</span></div></div>
        <div class="lstats"><div><b>${l.counts.member || 0}</b><span>Members</span></div><div><b>${l.counts.disciple || 0}</b><span>Disciples</span></div><div><b>${num(l.prayer_week)}h</b><span>Team prayer</span></div></div>
        <div style="margin-top:14px;display:flex;justify-content:space-between;align-items:center">${l.own_score === null ? `<span class="sub">Pastors don't keep a Growth Plan</span>` : `<span class="sub">Own Growth Plan this week · best week ${num(l.best_week)} h</span><span class="score ${l.own_score >= 80 ? "hi" : ""}">${l.own_score}%</span>`}</div>
      </div>`).join("")}</div>${d.leaders.length ? "" : emptyCard("crown", "leaders")}</div>`;
    $$(".lcard").forEach((c) => c.onclick = () => { if (Number(c.dataset.id) !== ME.id) location.hash = `#person/${c.dataset.id}`; });
  }

  async function viewSettings() {
    const d = await api("GET", "/api/settings");
    view.innerHTML = `<div class="fade-in">
      <div class="page-head"><div><h1>Settings</h1><p>The Discipleship Pathway videos and the How's your heart? videos.</p></div></div>
      ${followSettingsCard(d.follow, d.is_master)}
      ${d.is_master ? `<div class="card" style="margin-bottom:16px"><div class="card-head"><div><h3>${ic("edit")}Who can edit the wording</h3>
        <p class="sub" style="margin-top:4px">Edit text on every page (the dashboard included) and Website text. You always can, unless editing is finished.</p></div>
        <select id="editors" style="width:auto">${[["leaders", "Leaders and pastors"], ["pastors", "Pastors only"], ["master", "Only me"], ["none", "No one: editing finished"]]
          .map(([k, l]) => `<option value="${k}" ${d.copy_editors === k ? "selected" : ""}>${l}</option>`).join("")}</select></div></div>` : ""}
      <div class="card" style="margin-bottom:16px" id="tickcard"><div class="card-head"><div><h3>${ic("clock")}Reminder timer</h3>
        <p class="sub" style="margin-top:4px">A free website, cron-job.org, opens this link every ${d.tick.every} minutes, so reminders, overdue notices and care alerts
          go out on time (to phones and Telegram) even when nobody has the app open.</p></div>
        ${d.tick.state === "ok" ? `<span class="chip good">${ic("check")}Working</span>` : d.tick.state === "stopped" ? `<span class="chip bad">Stopped</span>` : `<span class="chip warn">Not set up</span>`}</div>
        <p class="tick-status ${d.tick.state}">${d.tick.state === "never" ? "It hasn't visited yet. Follow the steps below; this turns green within 15 minutes."
          : `Last visit: ${d.tick.minutes_ago < 1 ? "just now" : ago(d.tick.last)}.${d.tick.state === "stopped" ? " It should come every " + d.tick.every + " minutes: check the job on cron-job.org (it pauses jobs that keep failing)." : ""}`}</p>
        <label class="f" style="margin-top:12px">The link<span class="tg-row"><input id="tickurl" value="${esc(d.tick.url)}" readonly><button class="btn btn-soft btn-sm" id="tickcopy" type="button">Copy</button></span></label>
        <ol class="tg-steps"><li>Sign in at <a href="https://console.cron-job.org" target="_blank" rel="noopener">console.cron-job.org</a> and tap <b>Create cronjob</b>.</li>
          <li><b>Title:</b> CIM Lasustech reminders. <b>URL:</b> paste the link above.</li>
          <li><b>Execution schedule:</b> Every 15 minutes. Leave <b>Enable job</b> on.</li>
          <li>Optional: under <b>Notifications</b>, tick “execution of the cronjob fails” so you hear if the site is down.</li>
          <li>Tap <b>Create</b>. Then come back here: this card turns green after its first visit.</li></ol></div>
      <div class="card" style="margin-bottom:16px" id="tgcard"><div class="card-head"><div><h3>${ic("bell")}Telegram</h3>
        <p class="sub" style="margin-top:4px">Program announcements and reminders, schedule reminders, overdue notices and content ideas also go to your Telegram groups.</p></div>
        ${d.telegram.has_token ? `<span class="chip good">${ic("check")}Bot connected</span>` : ""}</div>
        <ol class="tg-steps"><li>In Telegram, open <b>@BotFather</b>, send <code>/mybots</code>, pick your bot, then <b>API Token</b>. Paste it below.</li>
          <li>Add the bot to each group, send any message in the group, then tap <b>Find my groups</b>.</li><li>Save, then tap <b>Test</b> by each group.</li></ol>
        <div class="form-grid">
          <label class="f" style="grid-column:1/-1">Bot token<input id="tgtoken" type="password" autocomplete="off" ${d.telegram.token_in_env ? "disabled" : ""}
            placeholder="${d.telegram.token_in_env ? "Set on the server (cim.env)" : d.telegram.has_token ? `Saved (ends in …${esc(d.telegram.token_hint)}). Paste a new one to replace it` : "123456789:AAE…"}"></label>
          ${[["programs", "Everyone's group: programs"], ["leaders", "Leaders' group: tasks"], ["media", "Media team group: shoots and ideas"]].map(([k, l]) =>
            `<label class="f">${l}<span class="tg-row"><input data-chat="${k}" value="${esc(d.telegram.chats[k] || "")}" placeholder="Chat ID, e.g. -1001234567890">
            <button class="btn btn-soft btn-sm" data-tgtest="${k}" type="button">Test</button></span></label>`).join("")}</div>
        <div style="display:flex;gap:8px;margin-top:12px;flex-wrap:wrap"><button class="btn btn-soft btn-sm" id="tgfind">${ic("search")}Find my groups</button>
          ${d.telegram.has_token && !d.telegram.token_in_env ? `<button class="btn btn-soft btn-sm" id="tgclear">Remove the token</button>` : ""}</div>
        <div id="tgfound"></div></div>
      <div class="card" style="margin-bottom:16px"><h3>${ic("users")}Social media</h3><p class="sub" style="margin:6px 0 12px">Shown in the footer and the menus once filled in. Leave a box empty to hide it.</p>
        <div class="form-grid">${[["instagram", "Instagram link", "https://instagram.com/…"], ["tiktok", "TikTok link", "https://tiktok.com/@…"], ["whatsapp", "WhatsApp community link", "https://chat.whatsapp.com/…"], ["email", "Contact email", "hello@…"]].map(([k, l, ph]) =>
          `<label class="f">${l}<input data-social="${k}" value="${esc(d.socials[k] || "")}" placeholder="${ph}"></label>`).join("")}</div></div>
      <div class="grid">
        <div class="card"><h3>${ic("play")}Discipleship Pathway videos</h3><p class="sub" style="margin:6px 0 12px">Paste a YouTube link. Leave it empty to show the placeholder.</p>
          <div class="grid" style="gap:12px">${d.steps.map((s) => `<label class="f">${esc(s.track)} · ${esc(s.title)}<input data-video="${s.key}" value="${esc(d.videos[s.key] ? "https://youtu.be/" + d.videos[s.key] : "")}" placeholder="https://youtu.be/…"></label>`).join("")}</div></div>
      </div>
      <div class="card" style="margin-top:16px"><div class="card-head"><div><h3>${ic("flame")}How's your heart? videos</h3>
        <p class="sub" style="margin-top:4px">Videos students pick by how they feel. Add as many as you like to each feeling.</p></div><a class="btn btn-soft btn-sm" href="/heart" target="_blank" rel="noopener">See the page</a></div>
        <div class="grid g2">${d.feelings.map((f) => `<div class="feel-edit" data-feel="${f.key}"><b>${esc(f.question)}</b>
          <div class="feel-rows">${(d.heart_videos[f.key] || []).map((v) => feelRow(v.title, "https://youtu.be/" + v.youtube)).join("")}</div>
          <button class="btn btn-soft btn-sm" data-add>${ic("plus")}Add a video</button></div>`).join("")}</div></div>
      <div style="text-align:right;margin-top:16px"><button class="btn btn-primary" id="ssave">Save settings</button></div></div>`;
    $("#fmode")?.addEventListener("change", async (e) => {
      try { await api("POST", "/api/follow/config", { mode: e.target.checked }); toast(e.target.checked ? "Leader-based convenience is on." : "Leader-based convenience is off."); location.reload(); }
      catch (err) { e.target.checked = !e.target.checked; toast(err.message); }
    });
    $("#fsave").onclick = async () => {
      const levels = {}, rules = {};
      $$("[data-lv]").forEach((i) => { (levels[i.dataset.lv] ||= {})[i.dataset.f] = Number(i.value); });
      $$("[data-rule]").forEach((i) => rules[i.dataset.rule] = Number(i.value));
      try { await api("POST", "/api/follow/config", { levels, rules }); toast("Saved. It applies straight away."); viewSettings(); } catch (err) { toast(err.message); }
    };
    $("#editors")?.addEventListener("change", async (e) => {
      if (e.target.value === "none" && !confirm("Editing finished? Every Edit text button disappears for everyone, you included, until you choose again here.")) { e.target.value = d.copy_editors; return; }
      try { await api("POST", "/api/copy/lock", { editors: e.target.value }); location.reload(); } catch (err) { toast(err.message); }
    });
    $("#tickcopy").onclick = async () => {
      try { await navigator.clipboard.writeText(d.tick.url); } catch (e) { $("#tickurl").select(); document.execCommand("copy"); }
      toast("Link copied. Paste it into cron-job.org.");
    };
    const tgData = (extra = {}) => ({ telegram: { token: $("#tgtoken").value, chats: Object.fromEntries($$("[data-chat]").map((i) => [i.dataset.chat, i.value])), ...extra } });
    $("#tgfind").onclick = async () => {
      try {
        const { chats } = await api("POST", "/api/telegram/chats", { token: $("#tgtoken").value });
        $("#tgfound").innerHTML = chats.length ? `<div class="list" style="margin-top:12px">${chats.map((c) => `<div class="list-row"><span class="grow"><b>${esc(c.title)}</b><span>${esc(c.id)}</span></span>
          ${["programs", "leaders", "media"].map((k) => `<button class="btn btn-soft btn-sm" data-use="${esc(c.id)}" data-for="${k}">${{ programs: "Everyone", leaders: "Leaders", media: "Media" }[k]}</button>`).join("")}</div>`).join("")}</div>`
          : `<p class="sub" style="margin-top:12px">No groups yet. Add the bot to the group, send a message there, then try again.</p>`;
      } catch (e) { toast(e.message); }
    };
    $("#tgfound").addEventListener("click", (e) => { const b = e.target.closest("[data-use]"); if (b) { $(`[data-chat="${b.dataset.for}"]`).value = b.dataset.use; toast("Filled in. Save settings to keep it."); } });
    $$("[data-tgtest]").forEach((b) => b.onclick = async () => {
      try { await api("POST", "/api/settings", tgData()); await api("POST", "/api/telegram/test", { chat: b.dataset.tgtest }); toast("Sent. Check the group."); }
      catch (e) { toast(e.message); }
    });
    $("#tgclear")?.addEventListener("click", async () => {
      if (!confirm("Remove the bot token? Nothing goes to Telegram until a new one is saved.")) return;
      await api("POST", "/api/settings", tgData({ clear_token: true })); toast("Token removed."); viewSettings();
    });
    $$(".feel-edit [data-add]").forEach((b) => b.onclick = () => b.previousElementSibling.insertAdjacentHTML("beforeend", feelRow("", "")));
    view.addEventListener("click", (e) => { const x = e.target.closest("[data-rm]"); if (x) x.parentElement.remove(); });
    $("#ssave").onclick = async () => {
      const videos = {}, heart_videos = {}, socials = {};
      $$("[data-social]").forEach((i) => socials[i.dataset.social] = i.value);
      $$("[data-video]").forEach((i) => videos[i.dataset.video] = i.value);
      $$(".feel-edit").forEach((f) => heart_videos[f.dataset.feel] = $$(".feel-row", f).map((r) => ({ title: $("[data-t]", r).value, url: $("[data-u]", r).value })));
      try { await api("POST", "/api/settings", { videos, heart_videos, socials, ...tgData() }); toast("Saved."); viewSettings(); } catch (e) { toast(e.message); }
    };
  }

  const feelRow = (t, u) => `<div class="feel-row"><input data-t placeholder="Title" value="${esc(t)}"><input data-u placeholder="https://youtu.be/…" value="${esc(u)}">
    <button class="icon-btn" data-rm aria-label="Remove">${ic("trash")}</button></div>`;

  async function viewOutbox() {
    const d = await api("GET", "/api/outbox");
    view.innerHTML = `<div class="fade-in"><div class="page-head"><div><h1>Email outbox</h1><p>Every email the app sends. Without an email server set up, they wait here (see README).</p></div></div>
      <div class="card"><div class="list">${d.items.map((m) => `<button class="list-row" style="width:100%;border:0;background:none;text-align:left;cursor:pointer" data-id="${m.id}">
        <span class="avatar sm">${ic("mail")}</span><span class="grow"><b>${esc(m.subject)}</b><span>To ${esc(m.to_email)} · ${ago(m.created_at)}</span></span>
        <span class="chip ${m.delivered ? "good" : "warn"}">${m.delivered ? "Delivered" : "Not sent"}</span></button>`).join("") || empty("mail", "outbox")}</div></div></div>`;
    $$("[data-id]").forEach((b) => b.onclick = () => {
      const m = d.items.find((x) => x.id === Number(b.dataset.id));
      const md = modal(`<h2>${esc(m.subject)}</h2><p class="sub" style="margin:6px 0 12px">To ${esc(m.to_email)}${m.error ? ` · ${esc(m.error)}` : ""}</p><iframe style="width:100%;height:60vh;border:1px solid var(--line);border-radius:14px" sandbox></iframe>`);
      $("iframe", md).srcdoc = m.html;
    });
  }

  // Leaders rename the journey, its steps and the sections. An empty box goes back to the default name.
  async function viewNames() {
    const d = await api("GET", "/api/names");
    const box = (attrs, value, ph, long) => long ? `<textarea ${attrs} rows="2" placeholder="${esc(ph)}">${esc(value)}</textarea>` : `<input ${attrs} value="${esc(value)}" placeholder="${esc(ph)}">`;
    const val = (cur, orig) => (cur === orig ? "" : cur);
    view.innerHTML = `<div class="fade-in">
      <div class="page-head"><div><h1>Names &amp; <span class="serif">wording</span></h1><p>Rename anything students see. Leave a box empty to use the default (shown faintly).</p></div></div>
      <div class="card" style="margin-bottom:16px"><h3>${ic("settings")}Section names</h3><div class="form-grid" style="margin-top:14px">
        <label class="f">The whole journey${box('data-name="pathway"', val(d.names.pathway, d.defaults.pathway), d.defaults.pathway)}</label>
        <label class="f">The feelings videos section${box('data-name="heart"', val(d.names.heart, d.defaults.heart), d.defaults.heart)}</label></div></div>
      ${d.tracks.map((t) => { const o = t.original; return `<div class="card" style="margin-bottom:16px" data-track="${t.key}">
        <h3>${ic("path")}${esc(t.title)}</h3><div class="form-grid" style="margin-top:14px">
          <label class="f">Name${box('data-f="title"', val(t.title, o.title), o.title)}</label>
          <label class="f">Short line under it${box('data-f="subtitle"', val(t.subtitle, o.subtitle), o.subtitle)}</label></div>
        <div class="grid" style="gap:12px;margin-top:16px">${t.steps.map((s, i) => `<div class="feel-edit" data-stepkey="${s.key}"><b>Step ${i + 1}</b>
          <div class="form-grid">${box('data-f="title"', val(s.title, o.steps[i].title), o.steps[i].title)}${box('data-f="desc"', val(s.desc, o.steps[i].desc), o.steps[i].desc, true)}</div></div>`).join("")}</div></div>`; }).join("")}
      <div style="text-align:right"><button class="btn btn-primary" id="nsave">Save names</button></div></div>`;
    $("#nsave").onclick = async () => {
      const names = {}, tracks = {}, steps = {};
      $$("[data-name]").forEach((i) => names[i.dataset.name] = i.value);
      $$("[data-track]").forEach((c) => {
        tracks[c.dataset.track] = { title: $(':scope > .form-grid [data-f="title"]', c).value, subtitle: $(':scope > .form-grid [data-f="subtitle"]', c).value };
        $$("[data-stepkey]", c).forEach((e) => steps[e.dataset.stepkey] = { title: $('[data-f="title"]', e).value, desc: $('[data-f="desc"]', e).value });
      });
      try { await api("POST", "/api/names", { names, tracks, steps }); toast("Saved. Students see the new names now."); viewNames(); } catch (e) { toast(e.message); }
    };
  }

  // Every piece of website text, in one list. Only the boxes you change are saved.
  async function viewText() {
    const d = await api("GET", "/api/copy");
    const box = (it) => {
      const def = it.default || "", lines = def.split("\n").length;
      const long = def.length > 70 || lines > 1;
      const attrs = `data-key="${esc(it.key)}" placeholder="${esc(def)}"`;
      const rows = Math.min(12, Math.max(2, Math.ceil((it.value || def).length / 80) + lines - 1));
      return `<label class="f text-item" data-find="${esc((it.label + " " + (it.value || def)).toLowerCase())}">${esc(it.label)}
        ${long ? `<textarea ${attrs} rows="${rows}">${esc(it.value)}</textarea>` : `<input ${attrs} value="${esc(it.value)}">`}</label>`;
    };
    view.innerHTML = `<div class="fade-in">
      <div class="page-head"><div><h1>Website <span class="serif">text</span></h1>
        <p>Every word students see. Type in a box to change it; leave it empty to keep the original (shown faintly).
        Write <b>*word*</b> for the accent font and <b>**word**</b> for bold. {members}, {departments}, {pathway}, {heart}, {journey} and {launchpad} fill themselves in.</p></div>
        <a class="btn btn-soft" href="/" target="_blank" rel="noopener">${ic("edit")}Edit on the page instead</a></div>
      <div class="toolbar"><div class="search">${ic("search")}<input id="tq" placeholder="Find text, e.g. covenant, hero, FAQ"></div></div>
      ${d.groups.map((g) => `<div class="card text-group" style="margin-bottom:16px"><h3>${esc(g.title)}</h3>
        <div class="form-grid" style="margin-top:14px">${g.items.map(box).join("")}</div></div>`).join("")}
      <div class="save-bar" hidden><span id="tcount">No changes yet</span><button class="btn btn-primary" id="tsave" disabled>Save changes</button></div></div>`;
    const changed = new Map();
    $$("[data-key]").forEach((i) => i.addEventListener("input", () => {
      changed.set(i.dataset.key, i.value);
      $("#tcount").textContent = `${changed.size} change${changed.size === 1 ? "" : "s"} not saved`;
      $("#tsave").disabled = false;
      $(".save-bar").hidden = false;
    }));
    $("#tq").oninput = (e) => {
      const q = e.target.value.toLowerCase().trim();
      $$(".text-item").forEach((l) => l.hidden = q && !l.dataset.find.includes(q));
      $$(".text-group").forEach((g) => g.hidden = !$$(".text-item", g).some((l) => !l.hidden));
    };
    $("#tsave").onclick = async () => {
      try { await api("POST", "/api/copy", { changes: Object.fromEntries(changed) }); changed.clear(); toast("Saved. The website shows the new text now.");
        $("#tcount").textContent = "All changes saved"; $("#tsave").disabled = true; }
      catch (e) { toast(e.message); }
    };
  }

  // ---------------------------------------------------------------- programs and attendance
  const when = (s) => {
    const d = new Date(s.replace(" ", "T"));
    return d.toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" }) + " · " +
      d.toLocaleTimeString("en-GB", { hour: "numeric", minute: "2-digit", hour12: true });
  };
  const hoursLabel = (h) => h >= 24 && h % 24 === 0 ? `${h / 24} day${h === 24 ? "" : "s"} before` : h >= 1 ? `${h} hour${h === 1 ? "" : "s"} before` : `${Math.round(h * 60)} min before`;
  const STATUS = { scheduled: ["Scheduled", ""], live: ["● Live now", "bad"], ended: ["Ended", ""] };

  async function viewPrograms() {
    const d = await api("GET", "/api/programs");
    const now = d.now.slice(0, 16);
    const upcoming = d.items.filter((p) => p.status === "live" || (p.status === "scheduled" && p.starts_at >= now.slice(0, 10)));
    const past = d.items.filter((p) => !upcoming.includes(p)).reverse();
    const card = (p) => `<div class="card prog ${p.status}" data-id="${p.id}">
      <div class="card-head"><div><span class="chip ${STATUS[p.status][1]}">${STATUS[p.status][0]}</span>
        <h3 style="font-size:19px;margin-top:8px">${esc(p.title)}</h3><p class="sub">${when(p.starts_at)} · ${p.minutes} min${p.location ? " · " + esc(p.location) : ""}</p></div>
        <div style="display:flex;gap:6px;flex-wrap:wrap;justify-content:flex-end"><span class="chip">${p.audience === "everyone" ? "Everyone" : "Disciples & leaders"}</span><span class="chip">${FORMAT[p.format_used]}</span>${p.repeat_days.length ? `<span class="chip">🔁 ${p.repeat_days.map((i) => DAYS[i]).join(", ")}</span>` : ""}</div></div>
      ${p.description ? `<p style="color:var(--ink-2);margin-bottom:12px">${esc(p.description)}</p>` : ""}
      ${p.link ? `<p style="margin-bottom:12px"><a href="${esc(p.link)}" target="_blank" rel="noopener">${esc(p.link)}</a></p>` : ""}
      <div class="prog-actions">
        ${p.my_status === "verified" ? `<span class="chip good">${ic("check")}Attendance verified</span>`
          : p.my_status === "pending" ? `<span class="chip warn">Checked in · waiting for verification</span>`
          : p.can_check_in ? `<button class="btn btn-gold btn-sm" data-attend>${ic("check")}I'm here</button>` : ""}
        ${d.can_manage ? `${p.status === "scheduled" ? `<button class="btn btn-primary btn-sm" data-act="live">● Go live</button>` : ""}
          ${p.status === "live" ? `<button class="btn btn-soft btn-sm" data-act="end">End the program</button>` : ""}` : ""}
        ${d.takes_attendance ? `<a class="btn btn-soft btn-sm" href="#program/${p.id}">${ic("users")}Attendance (${p.attended})${p.pending ? ` · <b style="color:var(--warn)">${p.pending} to verify</b>` : ""}</a>` : ""}
        ${ME.can_schedule && p.status === "scheduled" ? `<button class="btn btn-soft btn-sm" data-mplan>${ic("users")}Media plan</button>` : ""}
        ${d.can_manage || ME.can_schedule ? `<button class="btn btn-soft btn-sm" data-edit>${ic("edit")}Edit</button>` : ""}
      </div>
      ${d.can_manage && p.status === "scheduled" ? `<p class="sub" style="margin-top:10px">Reminders: ${p.reminders.map((h) => `${hoursLabel(h)}${p.reminders_sent.includes(h) ? " ✓" : ""}`).join(", ") || "none"}</p>` : ""}
    </div>`;
    view.innerHTML = `<div class="fade-in">
      <div class="page-head"><div><h1>${T("dash.programs.title")}</h1><p>${T("dash.programs.lede")}</p></div>
        ${d.can_manage ? `<button class="btn btn-primary" id="newprog">${ic("plus")}New program</button>` : ""}</div>
      ${upcoming.length ? `<div class="grid g2">${upcoming.map(card).join("")}</div>` : emptyCard("calendar", "programs", d.can_manage ? "dash.empty.programs.lead" : "dash.empty.programs.d")}
      ${past.length ? `<h3 style="margin:28px 0 12px">Earlier</h3><div class="grid g2">${past.map(card).join("")}</div>` : ""}</div>`;
    if (d.can_manage) $("#newprog").onclick = () => programForm();
    $$(".prog").forEach((c) => {
      const p = d.items.find((x) => x.id === Number(c.dataset.id));
      $("[data-attend]", c)?.addEventListener("click", async () => { try { await api("POST", `/api/programs/${p.id}/attend`, {}); toast("You're checked in. Welcome!"); viewPrograms(); } catch (e) { toast(e.message); } });
      $("[data-edit]", c)?.addEventListener("click", () => programForm(p));
      $("[data-mplan]", c)?.addEventListener("click", () => mediaPlanModal(p.id, () => viewPrograms()));
      $$("[data-act]", c).forEach((b) => b.onclick = async () => {
        if (b.dataset.act === "live" && !confirm(`Go live with “${p.title}”? Everyone it's for gets notified now.`)) return;
        try { await api("POST", `/api/programs/${p.id}`, { action: b.dataset.act }); toast(b.dataset.act === "live" ? "You're live. Everyone's been notified." : "Program ended."); refreshLive(); viewPrograms(); }
        catch (e) { toast(e.message); }
      });
    });
  }

  function programForm(p) {
    const start = p ? p.starts_at : "";
    const rem = p ? p.reminders : [168, 24, 1];
    const remRow = (h) => {
      const days = h >= 24 && h % 24 === 0;
      return `<div class="rem-row"><input type="number" min="0" step="any" value="${days ? h / 24 : h}" data-rem>
        <select data-unit><option value="24" ${days ? "selected" : ""}>days before</option><option value="1" ${days ? "" : "selected"}>hours before</option></select>
        <button class="icon-btn" data-rmrem aria-label="Remove">${ic("trash")}</button></div>`;
    };
    const md = modal(`<h2>${p ? "Edit program" : "New program"}</h2>
      <div class="form-grid" style="margin-top:16px">
        <label class="f" style="grid-column:1/-1">Name<input id="pt" value="${esc(p?.title || "")}" placeholder="e.g. Prayer night"></label>
        <label class="f">Date<input id="pd" type="date" value="${start.slice(0, 10)}"></label>
        <label class="f">Time<input id="ptm" type="time" value="${start.slice(11, 16) || "18:00"}"></label>
        <label class="f">Length (minutes)<input id="pmin" type="number" min="10" value="${p?.minutes || 90}"></label>
        <label class="f">Who it's for<select id="paud"><option value="disciples">Disciples, leaders and pastors</option><option value="everyone" ${p?.audience === "everyone" ? "selected" : ""}>Everyone</option></select></label>
        <label class="f">Where<input id="ploc" value="${esc(p?.location || "")}" placeholder="e.g. Chapel, or Online"></label>
        <label class="f">Online link (optional)<input id="plink" value="${esc(p?.link || "")}" placeholder="https://…"></label>
        <label class="f" style="grid-column:1/-1">Physical or online?<select id="pfmt"><option value="">Decide from the location and link</option>${["physical", "online", "both"].map((f) => `<option value="${f}" ${p?.format === f ? "selected" : ""}>${FORMAT[f]}</option>`).join("")}</select></label>
        <div class="f" style="grid-column:1/-1"><b>Repeats every week on</b><p class="sub" style="margin:2px 0 6px">Leave them all unticked for a one-off. Untick them all later to stop it repeating.</p>
          <div class="pick" id="prep">${DAYS.map((n, i) => `<label><input type="checkbox" value="${i}" ${p?.repeat_days?.includes(i) ? "checked" : ""}>${n}</label>`).join("")}</div></div>
        <label class="f" style="grid-column:1/-1">Details (optional)<textarea id="pdesc" rows="3">${esc(p?.description || "")}</textarea></label>
      </div>
      <div style="margin-top:16px"><b>Reminders</b><p class="sub" style="margin:4px 0 10px">Sent as notifications (and emails, if ticked) to everyone it's for. Add as many as you like.</p>
        <div id="rems">${rem.map(remRow).join("")}</div>
        <button class="btn btn-soft btn-sm" id="addrem" style="margin-top:8px">${ic("plus")}Add a reminder</button>
        <label class="checkline" style="margin-top:12px;display:flex;gap:8px;align-items:center"><input type="checkbox" id="pemail" ${p && !p.email ? "" : "checked"} style="width:18px;height:18px"> Also send reminders by email</label>
        <label class="checkline" style="margin-top:8px;display:flex;gap:8px;align-items:center"><input type="checkbox" id="ptg" ${p && !p.telegram ? "" : "checked"} style="width:18px;height:18px"> Also post it and its reminders in the Telegram group</label></div>
      <div style="display:flex;justify-content:space-between;gap:10px;margin-top:20px;flex-wrap:wrap">
        ${p && (leads || isPastor) ? `<button class="btn btn-soft" id="pdel" style="color:var(--bad)">${ic("trash")}Delete</button>` : "<span></span>"}
        <div style="display:flex;gap:10px"><button class="btn btn-soft" data-close>Cancel</button><button class="btn btn-primary" id="psave">${p ? "Save" : "Schedule it"}</button></div></div>`);
    $("#addrem", md).onclick = () => $("#rems", md).insertAdjacentHTML("beforeend", remRow(2));
    $("#rems", md).addEventListener("click", (e) => { const b = e.target.closest("[data-rmrem]"); if (b) b.parentElement.remove(); });
    $("#psave", md).onclick = async () => {
      const reminders = $$(".rem-row", md).map((r) => Number($("[data-rem]", r).value) * Number($("[data-unit]", r).value)).filter((h) => h >= 0);
      const data = { title: $("#pt").value, date: $("#pd").value, time: $("#ptm").value, minutes: $("#pmin").value, audience: $("#paud").value,
        location: $("#ploc").value, link: $("#plink").value, description: $("#pdesc").value, reminders, email: $("#pemail").checked, telegram: $("#ptg").checked,
        format: $("#pfmt").value, repeat_days: $$("#prep input:checked", md).map((i) => Number(i.value)) };
      try { await api("POST", p ? `/api/programs/${p.id}` : "/api/programs", data); closeModal(); toast(p ? "Saved." : "Scheduled. Reminders will go out by themselves."); viewPrograms(); }
      catch (e) { toast(e.message); }
    };
    if (p) $("#pdel", md).onclick = async () => {
      if (!confirm(p.repeat_days.length ? `Delete only this one, “${p.title}”? It won't be made again, and the rest of the series carries on.` : `Delete “${p.title}” and its attendance?`)) return;
      await api("POST", `/api/programs/${p.id}`, { action: "delete" }); closeModal(); toast("Deleted."); viewPrograms();
    };
  }

  async function viewProgram(id) {
    const d = await api("GET", `/api/programs/${id}/attendance`);
    const p = d.program;
    view.innerHTML = `<div class="fade-in">
      <a class="btn btn-soft btn-sm" href="#programs" style="margin-bottom:16px">← Programs</a>
      <div class="page-head"><div><span class="chip ${STATUS[p.status][1]}">${STATUS[p.status][0]}</span><h1 style="margin-top:8px">${esc(p.title)}</h1>
        <p>${when(p.starts_at)}${p.location ? " · " + esc(p.location) : ""}</p></div>
        <a class="btn btn-soft" href="/programs/${p.id}/attendance.csv">${ic("chart")}Download attendance (CSV)</a></div>
      <div class="grid g4" style="margin-bottom:16px">
        <div class="card kpi"><span class="label">${ic("check")}Verified present</span><span class="value">${d.total_present}</span><span class="delta">${d.scope === "everyone" ? "all of CIM Lasustech" : "in your team"}</span></div>
        <div class="card kpi"><span class="label">${ic("shield")}Waiting for verification</span><span class="value">${d.total_pending}</span>
          <span class="delta">${d.total_pending ? `<button class="btn btn-primary btn-sm" id="verifyall" style="margin-top:6px">${ic("check")}Verify all</button>` : "Nothing to verify"}</span></div>
        <div class="card kpi"><span class="label">${ic("users")}${d.scope === "everyone" ? "Everyone" : "Your team"}</span><span class="value">${d.people.filter((x) => x.present).length}<small> / ${d.people.length}</small></span><span class="delta">here, from the list below</span></div></div>
      <div class="card"><div class="card-head"><h3>${ic("users")}Take and verify attendance</h3>
        <div class="tabs" id="afilter"><button class="on" data-f="all">Everyone</button><button data-f="pending">To verify</button><button data-f="present">Present</button><button data-f="absent">Not here</button></div>
        <div class="search" style="max-width:280px">${ic("search")}<input id="aq" placeholder="Search"></div></div>
        <p class="sub" style="margin-bottom:10px">Tick anyone who came: that counts as verified. People who tapped “I'm here” wait for you to verify them.</p>
        <div class="list" id="alist">${d.people.map((x) => {
          const st = x.mark ? x.mark.status : "";
          const chip = !x.mark ? "" : st === "pending" ? `<span class="chip warn">Checked in · to verify</span>`
            : st === "rejected" ? `<span class="chip bad">Not confirmed</span>`
            : `<span class="chip good">${ic("check")}Verified${x.mark.verified_by_name ? " by " + esc(x.mark.verified_by_name) : ""}</span>`;
          return `<div class="list-row att-row" data-name="${esc(x.name.toLowerCase())}" data-st="${st === "pending" ? "pending" : x.present ? "present" : "absent"}">
          <input type="checkbox" data-uid="${x.id}" ${st === "verified" ? "checked" : ""} aria-label="${esc(x.name)} was here" style="width:22px;height:22px;accent-color:var(--maroon-600)">
          <span class="avatar sm">${initials(x.name)}</span><span class="grow"><b>${esc(x.name)}</b><span>${ROLE[x.role]} · ${esc(x.department || "")}</span></span>
          ${chip}${st === "pending" ? `<button class="btn btn-soft btn-sm" data-reject="${x.id}">Reject</button><button class="btn btn-primary btn-sm" data-verify="${x.id}">${ic("check")}Verify</button>` : ""}</div>`;
        }).join("") || empty("users", "attendance")}</div></div></div>`;
    const filt = { f: "all", q: "" };
    const draw = () => $$(".att-row").forEach((r) => r.hidden = !(r.dataset.name.includes(filt.q) && (filt.f === "all" || r.dataset.st === filt.f)));
    $("#aq").oninput = (e) => { filt.q = e.target.value.toLowerCase(); draw(); };
    $$("#afilter button").forEach((b) => b.onclick = () => { filt.f = b.dataset.f; $$("#afilter button").forEach((x) => x.classList.toggle("on", x === b)); draw(); });
    const send = async (data) => { try { await api("POST", `/api/programs/${id}/attendance`, data); viewProgram(id); } catch (e) { toast(e.message); viewProgram(id); } };
    $$("[data-uid]").forEach((c) => c.onchange = () => send({ user_id: Number(c.dataset.uid), action: c.checked ? "present" : "absent" }));
    $$("[data-verify]").forEach((b) => b.onclick = () => send({ user_id: Number(b.dataset.verify), action: "verify" }));
    $$("[data-reject]").forEach((b) => b.onclick = () => send({ user_id: Number(b.dataset.reject), action: "reject" }));
    $("#verifyall")?.addEventListener("click", async () => {
      const r = await api("POST", `/api/programs/${id}/attendance/verify-all`, {}); toast(`Verified ${r.verified}.`); viewProgram(id);
    });
  }

  // Teams: each leader's team at a glance. Pastors see every team; a leader sees their own and can rename it.
  async function viewTeams() {
    const d = await api("GET", "/api/teams");
    const pct = (v) => v == null ? "–" : `${v}%`;
    const card = (t) => {
      const name = t.team_name || `${t.name.split(" ")[0]}'s team`;
      const good = (t.growth ?? 0) >= 70 && (t.attendance_rate == null || t.attendance_rate >= 60);
      return `<div class="lcard team ${good ? "thriving" : ""}" data-id="${t.id}">
        <div class="lcard-head"><span class="avatar">${initials(t.name)}</span><div style="flex:1;min-width:0">
          <b class="team-name">${esc(name)}</b><span>Led by ${esc(t.name)} · ${esc(t.department)}</span></div>
          ${isPastor || t.id === ME.id ? `<button class="icon-btn" data-rename aria-label="Rename the team">${ic("edit")}</button>` : ""}</div>
        <div class="lstats"><div><b>${t.size}</b><span>People</span></div><div><b>${pct(t.growth)}</b><span>Growth Plan</span></div><div><b>${pct(t.attendance_rate)}</b><span>Attendance</span></div></div>
        <div class="team-stages">${["leader", "subleader", "disciple", "member", "community"].filter((r) => r !== "leader" || t.counts.leader).map((r) => `<span class="chip">${t.counts[r] || 0} ${r === "community" ? ROLE[r] : ROLE[r] + ((t.counts[r] || 0) === 1 ? "" : "s")}</span>`).join("")}</div>
        <p class="sub" style="margin-top:10px">Attendance helper${t.helpers.length === 1 ? "" : "s"}: ${t.helpers.length ? t.helpers.map((h) => esc(h.name)).join(", ") : "none yet"}
          ${t.thriving ? ` · <span style="color:var(--good);font-weight:700">${t.thriving} doing well</span>` : ""}${t.alerts ? ` · <span style="color:var(--bad);font-weight:700">${t.alerts} need care</span>` : ""}</p>
        <details class="team-more"><summary>See the team</summary>
          ${t.attendance.length ? `<p class="sub" style="margin:8px 0">${t.attendance.map((a) => `${esc(a.title)} (${a.date.slice(5)}): ${a.came}/${a.expected}`).join(" · ")}</p>` : ""}
          <div class="list">${t.members.map((m) => `<a class="list-row" href="#person/${m.id}"><span class="avatar sm">${initials(m.name)}</span>
            <span class="grow"><b>${esc(m.name)}</b><span>${esc(m.department || "")}${m.attendance_role === "team" ? " · attendance helper" : ""}</span></span>${roleChip(m.role)}</a>`).join("") || `<p class="sub">${T("dash.empty.team.d")}</p>`}</div>
        </details></div>`;
    };
    view.innerHTML = `<div class="fade-in">
      <div class="page-head"><div><h1><span class="serif">Teams</span></h1><p>${isPastor ? "Every team: its leader, its people, how they're growing and who comes. Green teams are doing extremely well." : "Your team: its people, how they're growing and who comes."}</p></div></div>
      ${isPastor ? `<div class="card" style="margin-bottom:16px"><h3>${ic("check")}General attendance admin</h3>
        <p class="sub" style="margin-top:6px">${d.general_admins.length ? d.general_admins.map((a) => `<a href="#person/${a.id}">${esc(a.name)}</a>`).join(", ") + " · in charge of attendance for all of CIM Lasustech." : "No one yet. Open someone in People and choose “General attendance admin” under Attendance."}</p></div>` : ""}
      <div class="leader-cards">${d.teams.map(card).join("")}</div>${d.teams.length ? "" : emptyCard("crown", "teams")}</div>`;
    $$(".team [data-rename]").forEach((b) => b.onclick = async () => {
      const id = b.closest(".team").dataset.id;
      const cur = d.teams.find((t) => t.id === Number(id));
      const name = prompt("Team name", cur.team_name || "");
      if (name === null) return;
      try { await api("POST", `/api/teams/${id}`, { name }); toast("Team renamed."); viewTeams(); } catch (e) { toast(e.message); }
    });
  }

  // Live programs show in a bar on every page, with check-in one tap away.
  async function refreshLive(m) {
    m = m || await api("GET", "/api/me");
    const bar = $("#live-bar"), live = m.live || [];
    $("#live-count").hidden = !live.length;
    bar.hidden = !live.length;
    bar.innerHTML = live.map((p) => `<div class="live-item"><span class="pulse-dot"></span><b>Live now: ${esc(p.title)}</b>
      <span class="sub-l">${esc(p.location || "")}</span>${p.link ? `<a href="${esc(p.link)}" target="_blank" rel="noopener">Join online</a>` : ""}
      ${p.me_attended ? `<span class="chip good">${ic("check")}Checked in</span>` : `<button class="btn btn-gold btn-sm" data-live-attend="${p.id}">I'm here</button>`}</div>`).join("");
    $$("[data-live-attend]", bar).forEach((b) => b.onclick = async () => {
      try { await api("POST", `/api/programs/${b.dataset.liveAttend}/attend`, {}); toast("You're checked in. Welcome!"); refreshLive(); } catch (e) { toast(e.message); }
    });
  }

  // ---------------------------------------------------------------- care alerts
  async function viewCare() {
    const d = await api("GET", "/api/care");
    const active = d.items.filter((a) => a.status === "open" || a.status === "escalated");
    const done = d.items.filter((a) => !active.includes(a)).slice(0, 30);
    setCareCount(active.length);
    const row = (a) => `<div class="vrow care-row ${a.status}" data-id="${a.id}">
      <div class="person-cell"><span class="avatar">${initials(a.name)}</span><div>
        <b><a href="#person/${a.user_id}">${esc(a.name)}</a> ${a.status === "escalated" ? `<span class="chip bad">Escalated</span>` : ""}${a.level === "pastor" && a.role === "leader" ? `<span class="chip warn">Leader</span>` : ""}</b>
        <p>${esc(a.text)}.</p>
        <p class="sub">${ago(a.created_at)}${a.leader_name ? ` · mentor: ${esc(a.leader_name)}` : ""}${a.status === "escalated" ? ` · the mentor didn't respond in ${d.escalate_hours} hours` : ""}</p>
        ${a.note ? `<p class="sub">✓ ${esc(a.handled_name || "")}: “${esc(a.note)}”</p>` : ""}</div></div>
      ${active.includes(a) ? `<div class="actions"><button class="btn btn-primary btn-sm" data-handle>${ic("check")}I've reached out</button></div>` : `<span class="chip ${a.status === "handled" ? "good" : ""}">${a.status === "handled" ? "Handled" : "Got better"}</span>`}</div>`;
    view.innerHTML = `<div class="fade-in">
      <div class="page-head"><div><h1><span class="serif">Care</span></h1>
        <p>${isPastor ? "Who's thriving, who's setting records, and who needs care: disciples, leaders, and alerts a mentor didn't respond to." : `Who's thriving and who may be drifting. Reach out, then mark it handled. Alerts nobody responds to in ${d.escalate_hours} hours go to the pastors.`}</p></div></div>
      <div class="grid g2" style="margin-bottom:22px">
        <div class="card well"><div class="card-head"><h3>${ic("crown")}Doing well this week</h3><span class="chip good">${d.thriving.length}</span></div>
          ${d.thriving.length ? `<div class="list">${d.thriving.slice(0, 12).map((t) => `<a class="list-row" href="#person/${t.id}"><span class="avatar sm well-av">${initials(t.name)}</span>
            <span class="grow"><b>${esc(t.name)}</b><span>${ROLE[t.role]} · ${num(t.prayer)} h prayer</span></span><span class="score hi">${t.score}%</span></a>`).join("")}</div>`
          : `<p class="sub">${T("dash.empty.thriving.d")}</p>`}</div>
        <div class="card"><div class="card-head"><h3>${ic("flame")}Wins and records</h3></div>
          ${d.wins.length ? `<ul class="timeline">${d.wins.slice(0, 10).map((w) => `<li><div><b>${w.kind === "record_week" ? "🏆 " : w.kind === "best_week" ? "⭐ " : "🎉 "}${esc(w.text)}</b><small>${ago(w.created_at)}</small></div></li>`).join("")}</ul>`
          : `<p class="sub">${T("dash.empty.wins.d")}</p>`}</div>
      </div>
      <h3 style="margin-bottom:12px">Needs care</h3>
      ${active.length ? active.map(row).join("") : emptyCard("heart", "care")}
      <details class="card" style="margin-top:16px"><summary style="cursor:pointer;font-weight:700">What raises an alert</summary>
        <p class="sub" style="margin-top:10px"><b>Disciples:</b> ${d.rules.map(esc).join("; ")}.</p>
        <p class="sub" style="margin-top:6px"><b>Leaders</b> (to the pastors): ${d.leader_rules.map(esc).join("; ")}.</p>
        <p class="sub" style="margin-top:6px">Placeholder rules, to be tuned. An alert closes by itself when things get better.</p></details>
      ${done.length ? `<h3 style="margin:24px 0 12px">Recently closed</h3>${done.map(row).join("")}` : ""}</div>`;
    $$(".care-row [data-handle]").forEach((b) => b.onclick = () => {
      const id = b.closest(".care-row").dataset.id;
      const md = modal(`<h2>What did you do?</h2><p class="sub" style="margin:6px 0 14px">A short note for the record. The pastors can see it.</p>
        <textarea id="cnote" rows="3" placeholder="e.g. Called her. Exams week; we'll pray together on Thursday."></textarea>
        <div style="display:flex;justify-content:flex-end;gap:10px;margin-top:14px"><button class="btn btn-soft" data-close>Cancel</button><button class="btn btn-primary" id="csave">Mark handled</button></div>`);
      $("#csave", md).onclick = async () => {
        try { await api("POST", `/api/care/${id}`, { note: $("#cnote").value }); closeModal(); toast("Thank you for caring."); viewCare(); }
        catch (e) { toast(e.message); }
      };
    });
  }
  function setCareCount(n) { const c = $("#care-count"); if (c) { c.hidden = !n; c.textContent = n; } }

  // ---------------------------------------------------------------- the installable app and phone notifications
  const isIOS = /iphone|ipad|ipod/i.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
  const standalone = matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;
  const pushSupported = "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;

  // Install: Android and desktop Chrome offer a prompt; on iPhone it's Share → Add to Home Screen.
  let installEvent = null;
  addEventListener("beforeinstallprompt", (e) => { e.preventDefault(); installEvent = e; $("#install").hidden = false; });
  addEventListener("appinstalled", () => { $("#install").hidden = true; toast("Installed. Open CIM Lasustech from your home screen."); });
  if (isIOS && !standalone) $("#install").hidden = false;
  $("#install").onclick = async () => {
    if (installEvent) { installEvent.prompt(); await installEvent.userChoice; installEvent = null; $("#install").hidden = true; return; }
    modal(`<h2>Install CIM Lasustech</h2><ol class="ios-steps">
      <li>Tap the <b>Share</b> button at the bottom of Safari (the square with an arrow).</li>
      <li>Scroll and tap <b>Add to Home Screen</b>, then <b>Add</b>.</li>
      <li>Open CIM Lasustech from your home screen, then turn on notifications in Profile.</li></ol>
      <p class="sub">On iPhone, notifications only work from the installed app (iOS 16.4 or newer).</p>
      <div style="text-align:right;margin-top:14px"><button class="btn btn-primary" data-close>Got it</button></div>`);
  };

  const urlKey = (b64) => {
    const raw = atob(b64.replace(/-/g, "+").replace(/_/g, "/") + "=".repeat((4 - b64.length % 4) % 4));
    return Uint8Array.from(raw, (ch) => ch.charCodeAt(0));
  };
  async function currentSub() {
    if (!pushSupported) return null;
    const reg = await navigator.serviceWorker.ready;
    return reg.pushManager.getSubscription();
  }
  async function turnOnPush() {
    if (isIOS && !standalone) throw new Error("On iPhone, install the app first (Install the app, in the menu), then turn on notifications from there.");
    if (!pushSupported) throw new Error("This browser can't receive notifications. Try Chrome, or install the app.");
    const perm = await Notification.requestPermission();
    if (perm !== "granted") throw new Error("Notifications are blocked. Allow them for this site in your browser settings, then try again.");
    const { key } = await api("GET", "/api/push/key");
    const reg = await navigator.serviceWorker.ready;
    const sub = (await reg.pushManager.getSubscription()) || await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: urlKey(key) });
    const device = (navigator.userAgentData?.platform || (isIOS ? "iPhone" : /android/i.test(navigator.userAgent) ? "Android" : "Computer"));
    await api("POST", "/api/push/subscribe", { subscription: sub.toJSON(), device });
  }
  async function turnOffPush() {
    const sub = await currentSub();
    if (sub) { await api("POST", "/api/push/unsubscribe", { endpoint: sub.endpoint }); await sub.unsubscribe(); }
  }

  // A one-time card on Home until notifications are on (or dismissed).
  async function pushPrompt(el) {
    if (!el || window.Notification?.permission === "denied") return;
    try { if (localStorage.getItem("push-dismissed")) return; } catch (e) {}
    const on = pushSupported && Notification.permission === "granted" && await currentSub().catch(() => null);
    if (on) return;
    el.innerHTML = `<div class="push-card"><span class="push-ic">${ic("bell")}</span><div class="grow"><b>Get notified on this phone</b>
      <span>Program reminders, “we're live now”, your next step and your people, even when the app is closed.</span></div>
      <button class="btn btn-gold btn-sm" data-on>Turn on</button><button class="icon-btn" data-x aria-label="Not now">${ic("x")}</button></div>`;
    $("[data-on]", el).onclick = async () => { try { await turnOnPush(); el.innerHTML = ""; toast("Notifications are on for this phone."); await api("POST", "/api/push/test", {}); } catch (e) { toast(e.message); } };
    $("[data-x]", el).onclick = () => { el.innerHTML = ""; try { localStorage.setItem("push-dismissed", "1"); } catch (e) {} };
  }

  async function pushSettings(el) {
    const draw = async () => {
      const on = pushSupported && Notification.permission === "granted" && await currentSub().catch(() => null);
      el.innerHTML = !pushSupported && !(isIOS && !standalone) ? `<p class="sub">This browser can't receive notifications. Try Chrome, or install the app.</p>`
        : on ? `<p class="sub" style="margin-bottom:12px"><span class="chip good">${ic("check")}On</span> This phone gets your notifications.</p>
            <button class="btn btn-soft btn-sm" data-test>Send me a test</button> <button class="btn btn-soft btn-sm" data-off>Turn off</button>`
        : `<p class="sub" style="margin-bottom:12px">${isIOS && !standalone ? "On iPhone, install the app first (Install the app, in the menu), then turn them on from there." : "Get program reminders and updates even when the app is closed."}</p>
            <button class="btn btn-primary btn-sm" data-on>${ic("bell")}Turn on notifications</button>`;
      $("[data-on]", el)?.addEventListener("click", async () => { try { await turnOnPush(); toast("Notifications are on."); draw(); } catch (e) { toast(e.message); } });
      $("[data-off]", el)?.addEventListener("click", async () => { await turnOffPush(); toast("Notifications are off for this phone."); draw(); });
      $("[data-test]", el)?.addEventListener("click", async () => { await api("POST", "/api/push/test", {}); toast("Sent. It should arrive in a few seconds."); });
    };
    draw();
  }

  // ---------------------------------------------------------------- the shared calendar (Schedule)
  // For Sub-team Leaders, Leaders, Pastors and the media team. Blue: coming up. Green: done. Red: overdue. Dark: nothing planned.
  const STATE = { scheduled: "Coming up", done: "Done", overdue: "Overdue" };
  const REMIND = { 0: "At the time", 1: "1 hour before", 3: "3 hours before", 24: "A day before", 48: "2 days before", 72: "3 days before", 168: "A week before" };
  let schedFilter = "all";
  async function viewSchedule(arg = "") {
    const d = await api("GET", `/api/schedule${arg ? `?month=${arg.slice(0, 7)}` : ""}`);
    let sel = arg.length === 10 ? arg : d.today.startsWith(d.month) ? d.today : `${d.month}-01`;
    const [y, m] = d.month.split("-").map(Number);
    const firstDow = new Date(y, m - 1, 1).getDay(), days = new Date(y, m, 0).getDate();
    const ym = (dt) => `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, "0")}`;
    const dayIso = (n) => `${d.month}-${String(n).padStart(2, "0")}`;
    const mineOnly = (x) => (x.assignee_ids || []).includes(ME.id) || x.created_by === ME.id || (x.everyone && ME.media);
    const shown = () => ({
      t: d.tasks.filter((x) => schedFilter === "all" || (schedFilter === "shoot" ? x.kind === "shoot" : mineOnly(x))),
      p: schedFilter === "all" ? d.programs : [],
    });
    const onDay = (day, { t, p }) => [...p.filter((x) => x.date === day).map((x) => ({ ...x, program: true })), ...t.filter((x) => x.due_date === day)];
    const dayState = (list) => !list.length ? "none" : list.some((x) => x.state === "overdue") ? "overdue"
      : list.some((x) => x.state === "scheduled") ? "scheduled" : "done";
    const when = (x) => x.due_time ? new Date(`2000-01-01T${x.due_time}`).toLocaleTimeString("en-GB", { hour: "numeric", minute: "2-digit", hour12: true }) : "";
    const row = (x, withDate = false) => x.program
      ? `<div class="sched-item ${x.state}"><span class="sdot"></span><div class="grow"><b>📣 ${esc(x.title)}</b>
          <span>Program · ${esc(x.time)} · ${FORMAT[x.format]}${x.location ? " · " + esc(x.location) : ""}${x.repeats.length ? " · 🔁 weekly" : ""}</span>
          ${x.duties_total ? `<span style="display:block;margin-top:4px"><span class="chip ${x.duties_filled === x.duties_total ? "good" : "warn"}">${x.duties_filled} of ${x.duties_total} duties filled</span></span>` : ""}</div>
          <div class="sched-act"><button class="btn btn-primary btn-sm" data-mplan="${x.id}">Media plan</button><a class="icon-btn" href="#programs" aria-label="Open the program">${ic("calendar")}</a></div></div>`
      : `<div class="sched-item ${x.state}"><span class="sdot"></span><div class="grow"><b>${x.kind === "shoot" ? "🎬 " : ""}${esc(x.title)}</b>
          <span>${withDate ? new Date(x.due_date + "T00:00").toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" }) + " · " : ""}${x.kind === "shoot" ? "Media shoot" : "Task"}${when(x) ? " · " + when(x) : ""}${x.assignee ? " · " + esc(x.assignee) : ""}${x.state === "done" && x.done_by ? " · done by " + esc(x.done_by) : ""}</span>
          ${x.notes ? `<p>${esc(x.notes)}</p>` : ""}</div>
          ${x.can_edit ? `<div class="sched-act">${x.state === "done" ? `<button class="btn btn-soft btn-sm" data-undo="${x.id}">Undo</button>`
            : `<button class="btn btn-primary btn-sm" data-done="${x.id}">${ic("check")}Done</button>`}<button class="icon-btn" data-edit="${x.id}" aria-label="Edit">${ic("edit")}</button></div>`
          : `<span class="chip">${STATE[x.state]}</span>`}</div>`;
    const grid = () => {
      const s = shown();
      return `${["S", "M", "T", "W", "T", "F", "S"].map((x) => `<span class="cal-dow">${x}</span>`).join("")}${"<span></span>".repeat(firstDow)}
        ${[...Array(days)].map((_, i) => {
          const day = dayIso(i + 1), list = onDay(day, s);
          return `<button class="cal-day ${dayState(list)} ${day === d.today ? "today" : ""} ${day === sel ? "sel" : ""}" data-day="${day}" aria-label="${day}, ${list.length} planned">
            <b>${i + 1}</b>${list.slice(0, 2).map((x) => `<small>${esc(x.title)}</small>`).join("")}${list.length > 2 ? `<small>+${list.length - 2} more</small>` : ""}</button>`;
        }).join("")}`;
    };
    const panel = () => {
      const list = onDay(sel, shown());
      return `<div class="card-head"><h3>${new Date(sel + "T00:00").toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" })}</h3>
        <button class="btn btn-primary btn-sm" data-add>${ic("plus")}Add</button></div>
        ${list.length ? `<div class="list">${list.map((x) => row(x)).join("")}</div>` : empty("clock", "day")}`;
    };
    const ideas = () => d.ideas.map((i) => `<div class="idea ${i.status}"><div class="grow"><p>${esc(i.text)}</p>
        <span>${esc(i.author || "")} · ${ago(i.created_at)}${i.status === "planned" ? ` · <b>Shoot planned</b>` : ""}</span></div>
        ${i.status === "new" ? `<button class="btn btn-soft btn-sm" data-plan="${i.id}">🎬 Plan a shoot</button>` : ""}
        ${i.can_delete ? `<button class="icon-btn" data-delidea="${i.id}" aria-label="Remove the idea">${ic("x")}</button>` : ""}</div>`).join("")
      || `<p class="sub">${T("dash.empty.ideas.d")}</p>`;
    const monthName = new Date(y, m - 1, 1).toLocaleDateString("en-GB", { month: "long", year: "numeric" });
    view.innerHTML = `<div class="fade-in" id="sched">
      <div class="page-head"><div><h1>${T("dash.schedule.title")}</h1><p>${T("dash.schedule.lede")}</p></div>
        <div style="display:flex;gap:8px;flex-wrap:wrap"><button class="btn btn-soft" data-duties>${ic("edit")}Media duties</button><button class="btn btn-primary" data-add>${ic("plus")}Add to the calendar</button></div></div>
      <div class="sched-bar">
        <div class="tabs" id="sfilter">${[["all", "Everything"], ["shoot", "Media shoots"], ["mine", "Mine"]].map(([k, l]) => `<button data-f="${k}" class="${schedFilter === k ? "on" : ""}">${l}</button>`).join("")}</div>
        <div class="legend"><span class="lg scheduled">Coming up</span><span class="lg done">Done</span><span class="lg overdue">Overdue</span><span class="lg none">Nothing planned</span></div></div>
      <div class="grid g3 sched-grid">
        <div class="cal-card span2">
          <div class="cal-head"><a class="icon-btn" href="#schedule/${ym(new Date(y, m - 2, 1))}" aria-label="Previous month">‹</a><b>${monthName}</b>
            <a class="icon-btn" href="#schedule/${ym(new Date(y, m, 1))}" aria-label="Next month">›</a></div>
          <div class="cal" id="cal">${grid()}</div></div>
        <div class="card" id="daypanel">${panel()}</div>
      </div>
      <div class="grid g2" style="margin-top:16px">
        <div class="card"><h3>${ic("clock")}${T("dash.schedule.mine")}</h3>
          ${d.mine.length ? `<div class="list" style="margin-top:8px">${d.mine.map((x) => row(x, true)).join("")}</div>` : `<p class="sub" style="margin-top:8px">${T("dash.empty.mine.d")}</p>`}</div>
        <div class="card"><h3>💡 ${T("dash.schedule.ideas")}</h3><p class="sub" style="margin:4px 0 12px">${T("dash.schedule.ideas.lede")}</p>
          <div class="idea-new"><textarea id="idea" rows="2" placeholder="e.g. A 30-second reel: why we pray before lectures"></textarea>
            <button class="btn btn-primary btn-sm" id="ideasave">Drop it</button></div>
          <div class="list" id="ideas">${ideas()}</div></div>
      </div></div>`;
    const redraw = () => { $("#cal").innerHTML = grid(); $("#daypanel").innerHTML = panel(); };
    const find = (id) => [...d.tasks, ...d.mine].find((x) => x.id === Number(id));
    const reload = (day = sel) => { history.replaceState(null, "", `#schedule/${day}`); return viewSchedule(day); };
    $("#sched").addEventListener("click", async (e) => {
      const b = e.target.closest("button"); if (!b) return;
      if (b.dataset.day) { sel = b.dataset.day; history.replaceState(null, "", `#schedule/${sel}`); redraw(); return; }
      if (b.dataset.f) { schedFilter = b.dataset.f; $$("#sfilter button").forEach((x) => x.classList.toggle("on", x === b)); redraw(); return; }
      const addDay = sel < d.today ? d.today : sel;   // nothing new is planned in the past
      if (b.dataset.mplan) return mediaPlanModal(Number(b.dataset.mplan), () => reload());
      if ("duties" in b.dataset) return dutiesModal(() => reload());
      if ("add" in b.dataset) return taskModal(d, null, { date: addDay }, reload);
      if (b.dataset.edit) return taskModal(d, find(b.dataset.edit), {}, reload);
      if (b.dataset.plan) { const i = d.ideas.find((x) => x.id === Number(b.dataset.plan)); return taskModal(d, null, { date: addDay, kind: "shoot", title: i.text.slice(0, 120), notes: i.text, idea_id: i.id }, reload); }
      try {
        if (b.dataset.done || b.dataset.undo) {
          await api("POST", `/api/tasks/${b.dataset.done || b.dataset.undo}`, { action: b.dataset.done ? "done" : "undo" });
          toast(b.dataset.done ? "Marked done." : "Back on the calendar."); setOverdueCount(); return reload();
        }
        if (b.dataset.delidea) { if (!confirm("Remove this idea?")) return; await api("POST", `/api/ideas/${b.dataset.delidea}`, { action: "delete" }); return reload(); }
        if (b.id === "ideasave") { await api("POST", "/api/ideas", { text: $("#idea").value }); toast("Idea dropped. Thanks!"); return reload(); }
      } catch (err) { toast(err.message); }
    });
  }

  function taskModal(d, t, pre, done) {
    const v = t || { title: pre.title || "", kind: pre.kind || "task", due_date: pre.date, due_time: "", assignee_ids: pre.kind === "shoot" ? [] : [ME.id], everyone: false, notes: pre.notes || "", reminders: [24] };
    const md = modal(`<h2>${t ? "Edit" : v.kind === "shoot" ? "Plan a shoot" : "Add to the calendar"}</h2>
      <div class="form-grid" style="margin-top:16px">
        <label class="f" style="grid-column:1/-1">What<input id="tt" value="${esc(v.title)}" placeholder="e.g. Shoot the testimony reel" maxlength="120"></label>
        <label class="f">Type<select id="tk"><option value="task">Task</option><option value="shoot" ${v.kind === "shoot" ? "selected" : ""}>Media shoot</option></select></label>
        <div class="f" style="grid-column:1/-1"><b>For</b><label class="checkline" style="display:flex;gap:8px;align-items:center;margin-top:6px"><input type="checkbox" id="tev" ${v.everyone ? "checked" : ""} style="width:18px;height:18px"> The entire media team (anyone who joins it later too)</label>
          <div class="pick" id="tpeople" style="max-height:150px;overflow:auto;margin-top:6px">${d.people.map((p) => `<label><input type="checkbox" value="${p.id}" ${(v.assignee_ids || []).includes(p.id) ? "checked" : ""}>${esc(p.name)}${p.media ? " · media" : ""}</label>`).join("")}</div>
          <p class="sub" style="margin-top:4px">Pick as many people as you like. Everyone chosen gets the reminders.</p></div>
        <label class="f">Date<input type="date" id="td" value="${esc(v.due_date)}"></label>
        <label class="f">Time (optional)<input type="time" id="ttm" value="${esc(v.due_time || "")}"></label>
        <label class="f" style="grid-column:1/-1">Notes<textarea id="tn" rows="3" placeholder="Where, what to bring, the idea…">${esc(v.notes)}</textarea></label></div>
      <div style="margin-top:14px"><b>Reminders</b><p class="sub" style="margin:4px 0 8px">To whoever it's for and whoever planned it (in the app and on their phones), and to the Telegram group.</p>
        <div class="pick">${d.remind_choices.map((h) => `<label><input type="checkbox" value="${h}" ${v.reminders.includes(h) ? "checked" : ""}>${REMIND[h]}</label>`).join("")}</div></div>
      <div style="display:flex;justify-content:space-between;gap:10px;margin-top:20px;flex-wrap:wrap">
        ${t ? `<button class="btn btn-soft" id="tdel" style="color:var(--bad)">${ic("trash")}Delete</button>` : "<span></span>"}
        <div style="display:flex;gap:10px"><button class="btn btn-soft" data-close>Cancel</button><button class="btn btn-primary" id="tsave">${t ? "Save" : "Add it"}</button></div></div>`);
    $("#tsave", md).onclick = async () => {
      const data = { title: $("#tt", md).value, kind: $("#tk", md).value, assignee_ids: $$("#tpeople input:checked", md).map((i) => Number(i.value)), everyone: $("#tev", md).checked, date: $("#td", md).value,
        time: $("#ttm", md).value, notes: $("#tn", md).value, reminders: $$(".pick input:checked", md).map((i) => Number(i.value)), idea_id: pre.idea_id };
      try { await api("POST", t ? `/api/tasks/${t.id}` : "/api/tasks", data); closeModal(); toast(t ? "Saved." : "Added. Reminders go out by themselves."); setOverdueCount(); done(data.date); }
      catch (e) { toast(e.message); }
    };
    if (t) $("#tdel", md).onclick = async () => {
      if (!confirm(`Delete “${t.title}”?`)) return;
      await api("POST", `/api/tasks/${t.id}`, { action: "delete" }); closeModal(); toast("Deleted."); setOverdueCount(); done(t.due_date);
    };
  }

  // The red count by Schedule in the menu: your overdue tasks and shoots.
  function setOverdueCount() {
    const el = $("#overdue-count"); if (!el) return;
    api("GET", "/api/schedule").then((d) => { const n = d.mine.filter((x) => x.state === "overdue").length; el.textContent = n; el.hidden = !n; }).catch(() => {});
  }

  // ---------------------------------------------------------------- leader-based convenience (visits, levels, adding people)
  // The master switches it on in Settings. Leaders then add their people, log visits, and see red flags when someone is slipping.
  const TRACKED_ROLES = ["community", "member", "disciple", "subleader"];
  const localToday = () => { const t = new Date(); return `${t.getFullYear()}-${String(t.getMonth() + 1).padStart(2, "0")}-${String(t.getDate()).padStart(2, "0")}`; };
  const FLAG = { no_visit: "Not visited", level_late: "Over time", level_late_pastor: "Pastors told" };
  const levelCell = (p) => { const f = p.follow; return `<td>${f ? `<span class="chip ${f.flags.length ? "bad pulse" : f.late ? "warn" : ""}">${esc(f.label)}</span><span class="sub" style="display:block">${f.days_at} d${f.limit ? ` of ${f.limit}` : ""}</span>` : ""}</td>`; };

  // "I visited them": counts as a visit, clears the red flag, and moves the person on when enough visits are done.
  function visitedModal(name, send, after) {
    const md = modal(`<h2>Did you visit ${esc(name)}?</h2><p class="sub" style="margin:6px 0 14px">It counts as a visit and clears the red flag. Enough visits move them to the next level.</p>
      <textarea id="vnote" rows="3" placeholder="Visit review (optional): what did you learn? You can add it to your note later instead."></textarea>
      <p class="sub" style="margin-top:6px">A review is saved into your private note on them. Only you can read it.</p>
      <div style="display:flex;justify-content:flex-end;gap:10px;margin-top:14px"><button class="btn btn-soft" data-close>Cancel</button><button class="btn btn-primary" id="vgo">Yes, I visited</button></div>`);
    $("#vgo", md).onclick = async () => {
      try { const r = await send($("#vnote", md).value); closeModal(); toast(r.moved ? `${name.split(" ")[0]} moved to ${r.moved.label}. ${r.moved.prompt}` : "Visit recorded."); setVisitCount(); after(r); }
      catch (e) { toast(e.message); }
    };
  }

  function visitModal(d, v, pre, done) {
    const x = v || { person_id: pre.person_id || "", visit_date: pre.date, start_time: "", end_time: "", notes: "", reminders: [24, 1] };
    const md = modal(`<h2>${v ? "Edit the visit" : "Book a visit"}</h2>
      <div class="form-grid" style="margin-top:16px">
        <label class="f" style="grid-column:1/-1">Who<select id="vp"><option value="">Pick someone</option>${d.people.map((p) => `<option value="${p.id}" ${Number(x.person_id) === p.id ? "selected" : ""}>${esc(who(p))}</option>`).join("")}</select></label>
        <label class="f" style="grid-column:1/-1">Date<input type="date" id="vd" value="${esc(x.visit_date)}"></label>
        <label class="f">From<input type="time" id="vs" value="${esc(x.start_time || "")}"></label>
        <label class="f">To<input type="time" id="ve" value="${esc(x.end_time || "")}"></label>
        <label class="f" style="grid-column:1/-1">Notes<textarea id="vn" rows="2" placeholder="Where, what to talk about…">${esc(x.notes)}</textarea></label></div>
      <div style="margin-top:14px"><b>Remind me</b><p class="sub" style="margin:4px 0 8px">Only you get these. Nobody else can see your visits.</p>
        <div class="pick">${d.remind_choices.map((h) => `<label><input type="checkbox" value="${h}" ${x.reminders.includes(h) ? "checked" : ""}>${REMIND[h]}</label>`).join("")}</div></div>
      <div style="display:flex;justify-content:space-between;gap:10px;margin-top:20px;flex-wrap:wrap">
        ${v ? `<button class="btn btn-soft" id="vdel" style="color:var(--bad)">${ic("trash")}Delete</button>` : "<span></span>"}
        <div style="display:flex;gap:10px"><button class="btn btn-soft" data-close>Cancel</button><button class="btn btn-primary" id="vsave">${v ? "Save" : "Book it"}</button></div></div>`);
    $("#vsave", md).onclick = async () => {
      const data = { person_id: $("#vp", md).value, date: $("#vd", md).value, start: $("#vs", md).value, end: $("#ve", md).value, notes: $("#vn", md).value,
        reminders: $$(".pick input:checked", md).map((i) => Number(i.value)) };
      try { await api("POST", v ? `/api/visits/${v.id}` : "/api/visits", data); closeModal(); toast(v ? "Saved." : "Booked. You'll be reminded."); done(data.date); }
      catch (e) { toast(e.message); }
    };
    if (v) $("#vdel", md).onclick = async () => {
      if (!confirm("Delete this visit?")) return;
      await api("POST", `/api/visits/${v.id}`, { action: "delete" }); closeModal(); toast("Deleted."); done(v.visit_date);
    };
  }

  // The personal visit calendar: same look as the Schedule, but only the signed-in leader's own visits.
  async function viewVisits(arg = "") {
    const d = await api("GET", `/api/visits${arg ? `?month=${arg.slice(0, 7)}` : ""}`);
    let sel = arg.length === 10 ? arg : d.today.startsWith(d.month) ? d.today : `${d.month}-01`;
    const [y, m] = d.month.split("-").map(Number);
    const firstDow = new Date(y, m - 1, 1).getDay(), days = new Date(y, m, 0).getDate();
    const ym = (dt) => `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, "0")}`;
    const dayIso = (n) => `${d.month}-${String(n).padStart(2, "0")}`;
    const clock = (t) => new Date(`2000-01-01T${t}`).toLocaleTimeString("en-GB", { hour: "numeric", minute: "2-digit", hour12: true });
    const span = (v) => v.start_time ? clock(v.start_time) + (v.end_time ? ` – ${clock(v.end_time)}` : "") : "Any time";
    const onDay = (day) => d.visits.filter((x) => x.visit_date === day);
    const dayState = (list) => !list.length ? "none" : list.some((x) => x.state === "overdue") ? "overdue" : list.some((x) => x.state === "scheduled") ? "scheduled" : "done";
    const row = (v, withDate = false) => `<div class="sched-item ${v.state}"><span class="sdot"></span><div class="grow"><b>${esc(v.person)}</b>
        <span>${withDate ? new Date(v.visit_date + "T00:00").toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" }) + " · " : ""}${span(v)}</span>${v.notes ? `<p>${esc(v.notes)}</p>` : ""}</div>
        ${v.state === "done" ? `<span class="chip good">Visited</span><button class="icon-btn" data-delvisit="${v.id}" aria-label="Delete this visit">${ic("trash")}</button>` : `<div class="sched-act"><button class="btn btn-primary btn-sm" data-done="${v.id}">${ic("check")}I visited</button><button class="icon-btn" data-edit="${v.id}" aria-label="Edit">${ic("edit")}</button></div>`}</div>`;
    const grid = () => `${["S", "M", "T", "W", "T", "F", "S"].map((x) => `<span class="cal-dow">${x}</span>`).join("")}${"<span></span>".repeat(firstDow)}
      ${[...Array(days)].map((_, i) => { const day = dayIso(i + 1), list = onDay(day);
        return `<button class="cal-day ${dayState(list)} ${day === d.today ? "today" : ""} ${day === sel ? "sel" : ""}" data-day="${day}" aria-label="${day}, ${list.length} planned"><b>${i + 1}</b>
          ${list.slice(0, 2).map((x) => `<small>${esc(x.person)}</small>`).join("")}${list.length > 2 ? `<small>+${list.length - 2} more</small>` : ""}</button>`; }).join("")}`;
    const panel = () => { const list = onDay(sel);
      return `<div class="card-head"><h3>${new Date(sel + "T00:00").toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" })}</h3><button class="btn btn-primary btn-sm" data-add>${ic("plus")}Book</button></div>
        ${list.length ? `<div class="list">${list.map((x) => row(x)).join("")}</div>` : `<p class="sub">No visits this day.</p>`}`; };
    const flags = d.flags.length ? `<div class="card flagbox" style="margin-bottom:16px"><h3>🔴 ${d.flags.length} ${d.flags.length === 1 ? "person needs" : "people need"} you</h3>
      <div class="list" style="margin-top:8px">${d.flags.map((f) => `<div class="list-row"><span class="grow"><b><a href="#person/${f.user_id}">${esc(f.name)}</a></b><span>${esc(f.text)}</span></span>
        ${f.rule === "no_visit" ? `<button class="btn btn-primary btn-sm" data-fvisit="${f.user_id}" data-name="${esc(f.name)}">I visited</button><button class="btn btn-soft btn-sm" data-fbook="${f.user_id}">Book</button>` : `<a class="btn btn-soft btn-sm" href="#person/${f.user_id}">Open</a>`}</div>`).join("")}</div></div>` : "";
    const monthName = new Date(y, m - 1, 1).toLocaleDateString("en-GB", { month: "long", year: "numeric" });
    view.innerHTML = `<div class="fade-in" id="visits">
      <div class="page-head"><div><h1>Visits</h1><p>Your own visit calendar. Only you can see it. Book a time, get reminded, and say “I visited” when it's done.</p></div>
        <button class="btn btn-primary" data-add>${ic("plus")}Book a visit</button></div>
      ${flags}
      <div class="sched-bar"><div class="legend"><span class="lg scheduled">Coming up</span><span class="lg done">Visited</span><span class="lg overdue">Overdue</span><span class="lg none">Nothing planned</span></div></div>
      <div class="grid g3 sched-grid">
        <div class="cal-card span2"><div class="cal-head"><a class="icon-btn" href="#visits/${ym(new Date(y, m - 2, 1))}" aria-label="Previous month">‹</a><b>${monthName}</b>
          <a class="icon-btn" href="#visits/${ym(new Date(y, m, 1))}" aria-label="Next month">›</a></div><div class="cal" id="cal">${grid()}</div></div>
        <div class="card" id="daypanel">${panel()}</div></div>
      <div class="card" style="margin-top:16px"><h3>${ic("clock")}Coming up</h3>
        ${d.mine.length ? `<div class="list" style="margin-top:8px">${d.mine.map((x) => row(x, true)).join("")}</div>` : `<p class="sub" style="margin-top:8px">Nothing booked yet. Pick a day and tap Book.</p>`}</div></div>`;
    const redraw = () => { $("#cal").innerHTML = grid(); $("#daypanel").innerHTML = panel(); };
    const reload = (day = sel) => { history.replaceState(null, "", `#visits/${day}`); return viewVisits(day); };
    const find = (id) => [...d.visits, ...d.mine].find((x) => x.id === Number(id));
    $("#visits").addEventListener("click", async (e) => {
      const b = e.target.closest("button"); if (!b) return;
      if (b.dataset.day) { sel = b.dataset.day; history.replaceState(null, "", `#visits/${sel}`); redraw(); return; }
      const addDay = sel < d.today ? d.today : sel;
      if ("add" in b.dataset) return visitModal(d, null, { date: addDay }, reload);
      if (b.dataset.fbook) return visitModal(d, null, { date: addDay, person_id: b.dataset.fbook }, reload);
      if (b.dataset.edit) return visitModal(d, find(b.dataset.edit), {}, reload);
      if (b.dataset.delvisit) { if (!confirm("Delete this visit record?")) return; await api("POST", `/api/visits/${b.dataset.delvisit}`, { action: "delete" }); toast("Deleted."); return reload(); }
      if (b.dataset.done) { const v = find(b.dataset.done); return visitedModal(v.person, (notes) => api("POST", `/api/visits/${v.id}`, { action: "done", notes }), () => reload()); }
      if (b.dataset.fvisit) return visitedModal(b.dataset.name, (notes) => api("POST", `/api/people/${b.dataset.fvisit}/visited`, { notes }), () => reload());
    });
  }

  function setVisitCount() {
    const el = $("#visit-count"); if (!el) return;
    api("GET", "/api/visits").then((d) => { el.textContent = d.flags.length; el.hidden = !d.flags.length; }).catch(() => {});
  }

  // A leader adds someone by hand: no sign-in is made, they're simply this leader's person from the start.
  async function addPersonModal() {
    const m = await loadMe();
    const md = modal(`<h2>Add a person</h2><p class="sub" style="margin:6px 0 14px">They'll be in your care from now on. They don't get a sign-in; you keep track of them for now.</p>
      <div class="form-grid">
        <label class="f" style="grid-column:1/-1">Full name<input id="an" maxlength="80" placeholder="e.g. Daniel Okoro"></label>
        <label class="f">Phone (optional)<input id="ap" type="tel" placeholder="080…"></label>
        <label class="f">Email (optional)<input id="ae" type="email" placeholder="only if they have one"></label>
        <label class="f" style="grid-column:1/-1">Department (optional)<select id="ad"><option value="">Not sure yet</option>${m.colleges.map((c) => `<optgroup label="${esc(c.name)}">${c.departments.map((x) => `<option>${esc(x)}</option>`).join("")}</optgroup>`).join("")}</select></label>
        <label class="f">Level<select id="al"><option value="">Not sure yet</option>${ACADEMIC.map((l) => `<option>${l}</option>`).join("")}</select></label>
        <label class="f">Session joined<select id="as"><option value="">This session</option>${[...Array(7)].map((_, i) => { const y = new Date().getFullYear() - 6 + i; return `<option>${y}/${y + 1}</option>`; }).join("")}</select></label>
        <label class="f" style="grid-column:1/-1">They are a<select id="ar"><option value="member">Member</option><option value="community">Community People</option><option value="disciple">Disciple</option></select></label></div>
      <div style="display:flex;justify-content:flex-end;gap:10px;margin-top:18px"><button class="btn btn-soft" data-close>Cancel</button><button class="btn btn-primary" id="ago">Add them</button></div>`);
    $("#ago", md).onclick = async () => {
      try {
        const r = await api("POST", "/api/people/add", { name: $("#an", md).value, phone: $("#ap", md).value, email: $("#ae", md).value, department: $("#ad", md).value, role: $("#ar", md).value, academic_level: $("#al", md).value, session_joined: $("#as", md).value });
        closeModal(); toast("Added. Time to plan your first visit."); location.hash = `#person/${r.id}`;
      } catch (e) { toast(e.message); }
    };
  }

  // On a person's page: where they are on the path, the visit buttons, and the Growth Plan to fill in for them.
  function followCards(p, d) {
    if (!TRACKED_ROLES.includes(p.role)) return "";
    const f = d.follow, first = esc(p.name.split(" ")[0]), today = localToday();
    const of = (n, k) => k ? `${n} of ${k}` : `${n}`;
    const row = (l, v) => `<div class="list-row"><span class="grow"><b>${l}</b></span><b>${v}</b></div>`;
    return `<div class="card" id="followcard"><h3>${ic("handshake")}Follow-up</h3>
        <div style="display:flex;gap:8px;flex-wrap:wrap;margin:10px 0"><span class="chip">${esc(f.label)}</span>${f.flags.map((r) => `<span class="chip bad pulse">${FLAG[r]}</span>`).join("")}${p.managed ? `<span class="chip">Added by hand · no sign-in</span>` : ""}</div>
        <div class="list">${row("Time at this level", `${f.days_at} d${f.limit ? ` / ${f.limit}` : ""}`)}
          ${f.visits_needed ? row("Visits at this level", of(f.visits, f.visits_needed)) : row("Visits so far", f.total_visits)}
          ${f.programs_needed ? row("Programs attended", of(f.programs, f.programs_needed)) : ""}
          ${row("Last visit", f.last_visit_days == null ? "Never" : f.last_visit_days === 0 ? "Today" : `${f.last_visit_days} days ago`)}
          ${f.next ? row("Next level", esc(f.next)) : ""}</div>
        <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:12px"><button class="btn btn-primary btn-sm" id="fvisited">${ic("check")}I visited ${first}</button><button class="btn btn-soft btn-sm" id="fbook">${ic("clock")}Book a visit</button></div>
        <div style="display:flex;gap:8px;margin-top:12px"><select id="flevel">${d.follow_levels.map((l) => `<option value="${l.key}" ${l.key === f.level ? "selected" : ""}>${esc(l.label)}</option>`).join("")}</select>
          <button class="btn btn-soft btn-sm" id="fmove">Move</button>${f.next ? `<button class="btn btn-soft btn-sm" id="fnext">Next level →</button>` : ""}</div></div>
      ${GROWS(p.role) ? `<div class="card" id="fillcard"><h3>${ic("sprout")}Fill ${first}'s Growth Plan</h3>
        <p class="sub" style="margin:4px 0 12px">What you log here counts as theirs. If nothing is logged for a few days, a red flag goes up.</p>
        <div class="form-grid"><label class="f">Activity<select id="gact">${d.activities.map((a) => `<option value="${a.key}">${esc(a.label)}</option>`).join("")}</select></label>
          <label class="f">Amount<input id="gamt" type="number" min="0" step="0.5" placeholder="e.g. 1.5"></label>
          <label class="f">Date<input id="gdate" type="date" value="${today}" max="${today}"></label>
          <label class="f">Note<input id="gnote" maxlength="200" placeholder="optional"></label></div>
        <button class="btn btn-primary btn-block" id="gadd" style="margin-top:12px">Add to their plan</button><div class="list" id="glogs" style="margin-top:12px"></div></div>`
      : `<div class="card"><h3>${ic("sprout")}Growth Plan</h3><p class="sub" style="margin-top:6px">${first}'s Growth Plan starts when they become a Disciple. Until then, visits and levels are what you follow.</p></div>`}`;
  }

  function wireFollow(id, p, d) {
    const again = () => viewPerson(id);
    $("#fvisited").onclick = () => visitedModal(p.name, (notes) => api("POST", `/api/people/${id}/visited`, { notes }), again);
    $("#fbook").onclick = () => visitModal({ people: [{ id: p.id, name: p.name, department: p.department, level: p.level, role: p.role }], remind_choices: [1, 3, 24, 72] }, null, { date: localToday(), person_id: p.id }, () => toast("Booked. It's on your Visits calendar."));
    const move = async (body) => { try { const r = await api("POST", `/api/people/${id}/level`, body); toast(r.moved ? `Moved to ${r.moved.label}.` : "Already there."); again(); } catch (e) { toast(e.message); } };
    $("#fmove").onclick = () => move({ level: $("#flevel").value });
    $("#fnext")?.addEventListener("click", () => move({ advance: true }));
    if (!$("#glogs")) return;
    const names = Object.fromEntries(d.activities.map((a) => [a.key, a.label]));
    const logs = async () => {
      const g = await api("GET", `/api/people/${id}/growth`);
      $("#glogs").innerHTML = g.logs.length ? `<p class="sub">This week</p>${g.logs.map((l) => `<div class="list-row"><span class="grow"><b>${esc(names[l.activity] || l.activity)}: ${num(l.amount)}</b><span>${esc(l.log_date)}${l.note ? " · " + esc(l.note) : ""}</span></span>
        <button class="icon-btn" data-rmlog="${l.id}" aria-label="Remove">${ic("trash")}</button></div>`).join("")}` : `<p class="sub">Nothing logged this week yet.</p>`;
    };
    logs().catch(() => {});
    $("#glogs").addEventListener("click", async (e) => { const b = e.target.closest("[data-rmlog]"); if (!b) return; await api("DELETE", `/api/people/${id}/growth/${b.dataset.rmlog}`); logs(); });
    $("#gadd").onclick = async () => {
      try { await api("POST", `/api/people/${id}/growth`, { activity: $("#gact").value, amount: $("#gamt").value, date: $("#gdate").value, note: $("#gnote").value }); $("#gamt").value = ""; $("#gnote").value = ""; toast("Added to their plan."); logs(); }
      catch (e) { toast(e.message); }
    };
  }

  // Settings: the master's switch, and the days and thresholds anyone with pastor access can edit at any time.
  const followSettingsCard = (f, isMaster) => `<div class="card" style="margin-bottom:16px" id="followcfg"><div class="card-head"><div><h3>${ic("handshake")}Leader-based convenience</h3>
      <p class="sub" style="margin-top:4px">Leaders add their own people, fill in their Growth Plans, book visits on a personal calendar, and get red flags when someone is slipping.</p></div>
      ${isMaster ? `<label class="checkline"><input type="checkbox" id="fmode" ${f.mode ? "checked" : ""}> ${f.mode ? "On" : "Off"}</label>` : `<span class="chip ${f.mode ? "good" : ""}">${f.mode ? "On" : "Off"}</span>`}</div>
      <h4 style="margin:16px 0 4px">How long each level should take</h4><p class="sub" style="margin-bottom:10px">Days allowed at each level before the leader is reminded every 2 days. The visit and program numbers decide when someone moves on by themselves.</p>
      <div class="form-grid">${f.levels.map((l) => l.fixed ? "" : `<div class="f" style="grid-column:1/-1"><b>${esc(l.label)}</b>
        <div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:6px"><label class="f" style="flex:1;min-width:110px">Days allowed<input type="number" min="0" data-lv="${l.key}" data-f="days" value="${l.days}"></label>
          ${l.visits !== undefined ? `<label class="f" style="flex:1;min-width:110px">Visits needed<input type="number" min="1" data-lv="${l.key}" data-f="visits" value="${l.visits}"></label>` : ""}
          ${l.programs !== undefined ? `<label class="f" style="flex:1;min-width:110px">Programs needed<input type="number" min="1" data-lv="${l.key}" data-f="programs" value="${l.programs}"></label>` : ""}</div></div>`).join("")}</div>
      <h4 style="margin:16px 0 4px">Red flags and reminders</h4>
      <div class="form-grid">${Object.entries(f.rules).map(([k, v]) => `<label class="f">${esc(f.rule_labels[k])}<input type="number" min="1" data-rule="${k}" value="${v}"></label>`).join("")}</div>
      <div style="text-align:right;margin-top:14px"><button class="btn btn-primary" id="fsave">Save these</button></div></div>`;

  // ---------------------------------------------------------------- details, private note and delete (on a person's page)
  const ACADEMIC = ["100", "200", "300", "400", "500"];
  const tags = (p) => [p.hoc ? `<span class="chip warn">HOC</span>` : p.influencer ? `<span class="chip warn">Influencer</span>` : "",
    p.on_platform ? "" : `<span class="chip">Not on the platform</span>`, p.on_navigator ? `<span class="chip good">On Navigator</span>` : ""].join(" ");
  const who = (p) => `${p.name} · ${p.department || "No department"} · ${p.level ? p.level + " level" : "No level"} · ${ROLE[p.role] || p.role}`;

  function personExtras(p, d) {
    const y = new Date().getFullYear(), first = esc(p.name.split(" ")[0]);
    const sessions = (a, b) => [...Array(b - a + 1)].map((_, i) => `${a + i}/${a + i + 1}`);
    const opt = (list, v) => `<option value="">Not set</option>` + list.map((s) => `<option ${s === v ? "selected" : ""}>${esc(s)}</option>`).join("");
    return `${d.can_edit_basics ? `<div class="card" id="aboutcard"><h3>${ic("user")}About ${first}</h3>
        <p class="sub" style="margin:4px 0 0">${first} was added by hand, so the leader who added them and their mentors can edit this.</p>
        <div class="form-grid" style="margin-top:12px">
          <label class="f" style="grid-column:1/-1">Full name<input id="abn" maxlength="80" value="${esc(p.name)}"></label>
          <label class="f">Phone<input id="abp" type="tel" value="${esc(p.phone || "")}"></label>
          <label class="f">Email (optional)<input id="abe" type="email" value="${esc(p.email || "")}"></label>
          <label class="f" style="grid-column:1/-1">Department<select id="abd"><option value="">${esc(p.department || "Not set")}</option></select></label></div>
        <button class="btn btn-primary btn-block" id="abtsave" style="margin-top:12px">Save</button></div>` : ""}
      <div class="card" id="detailscard"><h3>${ic("user")}Details</h3>
        <div class="form-grid" style="margin-top:12px">
          <label class="f">Level<select id="dlevel">${opt(ACADEMIC, p.level)}</select></label>
          <label class="f">Session joined<select id="djoin">${opt(sessions(y - 6, y), p.session_joined)}</select></label>
          <label class="f" style="grid-column:1/-1">Expected graduation<select id="dgrad">${opt(sessions(y - 1, y + 6), p.grad_session)}</select></label></div>
        <div style="display:grid;gap:8px;margin-top:14px">
          <label class="checkline"><input type="checkbox" id="dinfl" ${p.influencer ? "checked" : ""}> Influencer: leads or influences their friends</label>
          <label class="checkline"><input type="checkbox" id="dhoc" ${p.hoc ? "checked" : ""}> HOC (also counts as an influencer)</label>
          <label class="checkline"><input type="checkbox" id="dplat" ${p.on_platform ? "checked" : ""}> Has joined this platform</label>
          <label class="checkline"><input type="checkbox" id="dnav" ${p.on_navigator ? "checked" : ""}> Has joined the Navigator app</label></div>
        <button class="btn btn-primary btn-block" id="dsave" style="margin-top:14px">Save details</button></div>
      <div class="card" id="notecard"><h3>${ic("edit")}My private note on ${first}</h3>
        <p class="sub" style="margin:4px 0 10px">Only you can read this. Not even the pastors can. Visit reviews are added here too, and you can edit it any time.</p>
        <textarea id="pnote" rows="6" maxlength="6000" placeholder="e.g. Loves to swim. Mum is unwell, ask after her."></textarea>
        <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;margin-top:10px"><span class="sub" id="notestamp"></span><button class="btn btn-primary btn-sm" id="nsave">Save note</button></div></div>
      ${d.can_delete ? `<div class="card"><h3>${ic("trash")}Delete ${first}</h3><p class="sub" style="margin:4px 0 10px">Removes them and everything logged about them: visits, notes and growth entries. This can't be undone.</p>
        <button class="btn btn-soft btn-block" id="pdel" style="color:var(--bad)">Delete this person</button></div>` : ""}`;
  }

  function wirePersonExtras(id, p) {
    const stamp = (u) => u ? `Saved ${fmtDate(u)}` : "";
    api("GET", `/api/people/${id}/note`).then((n) => { $("#pnote").value = n.body; $("#notestamp").textContent = stamp(n.updated_at); }).catch(() => {});
    $("#nsave").onclick = async () => {
      try { await api("POST", `/api/people/${id}/note`, { body: $("#pnote").value }); toast("Note saved."); $("#notestamp").textContent = "Saved just now"; } catch (e) { toast(e.message); }
    };
    if ($("#abtsave")) {
      loadMe().then((m) => { $("#abd").innerHTML = `<option value="">Not set</option>` + m.colleges.map((c) => `<optgroup label="${esc(c.name)}">${c.departments.map((x) => `<option>${esc(x)}</option>`).join("")}</optgroup>`).join(""); $("#abd").value = p.department || ""; }).catch(() => {});
      $("#abtsave").onclick = async () => {
        try { await api("POST", `/api/people/${id}/profile`, { name: $("#abn").value, phone: $("#abp").value, email: $("#abe").value, department: $("#abd").value }); toast("Saved."); viewPerson(id); }
        catch (e) { toast(e.message); }
      };
    }
    $("#dhoc").onchange = (e) => { if (e.target.checked) $("#dinfl").checked = true; };
    $("#dinfl").onchange = (e) => { if (!e.target.checked && $("#dhoc").checked) { e.target.checked = true; toast("An HOC always counts as an influencer."); } };
    $("#dsave").onclick = async () => {
      try {
        await api("POST", `/api/people/${id}/profile`, { level: $("#dlevel").value, session_joined: $("#djoin").value, grad_session: $("#dgrad").value,
          influencer: $("#dinfl").checked, hoc: $("#dhoc").checked, on_platform: $("#dplat").checked, on_navigator: $("#dnav").checked });
        toast("Saved."); viewPerson(id);
      } catch (e) { toast(e.message); }
    };
    $("#pdel")?.addEventListener("click", () => {
      const md = modal(`<h2>Delete ${esc(p.name)}?</h2><p class="sub" style="margin:6px 0 12px">This removes them and everything logged about them. It can't be undone. Type their full name to confirm.</p>
        <input id="dconf" placeholder="${esc(p.name)}" autocomplete="off">
        <div style="display:flex;justify-content:flex-end;gap:10px;margin-top:14px"><button class="btn btn-soft" data-close>Cancel</button><button class="btn btn-primary" id="dgo" style="background:var(--bad)">Delete for good</button></div>`);
      $("#dgo", md).onclick = async () => {
        try { await api("POST", `/api/people/${id}/delete`, { confirm: $("#dconf", md).value }); closeModal(); toast("Deleted."); location.hash = "#people"; }
        catch (e) { toast(e.message); }
      };
    });
  }

  // ---------------------------------------------------------------- the media team: duties on programs, and the duties list
  const FORMAT = { physical: "Physical", online: "Online", both: "Physical + online" };
  const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

  // Who is in charge of what for one program. Physical events need videography and photography; online ones need the waiting-room audio.
  async function mediaPlanModal(pid, done) {
    const d = await api("GET", `/api/programs/${pid}/media`);
    const p = d.program, people = d.people;
    const peopleBox = (ids = []) => `<div class="pick" style="max-height:150px;overflow:auto;margin-top:6px">${people.map((x) => `<label><input type="checkbox" value="${x.id}" ${ids.includes(x.id) ? "checked" : ""}>${esc(x.name)}${x.media ? " · media" : ""}</label>`).join("")}</div>`;
    const card = (x) => `<div class="card" data-duty="${x.id}" data-custom="${x.custom ? 1 : 0}" style="padding:14px;margin-top:10px">
        <div style="display:flex;justify-content:space-between;gap:8px;align-items:center">
          ${x.custom ? `<input data-dname value="${esc(x.name)}" maxlength="60" style="font-weight:600;flex:1">` : `<b>${esc(x.name)}</b>`}
          <button class="icon-btn" data-hide aria-label="Not needed for this program" title="Not needed for this program">${ic("trash")}</button></div>
        ${x.minutes_before ? `<p class="sub" style="margin-top:4px">Begins ${x.minutes_before} minutes before the program starts.</p>` : ""}
        <label class="checkline" style="display:flex;gap:8px;align-items:center;margin-top:8px"><input type="checkbox" data-every ${x.everyone ? "checked" : ""} style="width:18px;height:18px"> The entire media team (anyone who joins it later too)</label>
        ${peopleBox(x.user_ids)}
        <input data-dnote value="${esc(x.notes)}" placeholder="Notes (optional)" maxlength="300" style="margin-top:8px"></div>`;
    const md = modal(`<h2>Media plan</h2>
      <p class="sub" style="margin:4px 0 12px"><b>${esc(p.title)}</b> · ${esc(when(p.starts_at))}${p.location ? " · " + esc(p.location) : ""}${p.repeat_days.length ? " · 🔁 every " + p.repeat_days.map((i) => DAYS[i]).join(", ") : ""}</p>
      <label class="f">This program is<select id="mfmt">${["physical", "online", "both"].map((f) => `<option value="${f}" ${p.format === f ? "selected" : ""}>${FORMAT[f]}</option>`).join("")}</select></label>
      <p class="sub" style="margin:4px 0 0">The duties below follow this. Physical needs videography and photography, online needs the waiting-room audio.</p>
      <div id="duties" style="margin-top:6px">${d.duties.map(card).join("") || `<p class="sub">No duties yet. Add one below.</p>`}</div>
      <div id="hiddenduties" style="margin-top:10px">${d.hidden.length ? `<p class="sub">Taken off this program: ${d.hidden.map((x) => `<button class="btn btn-soft btn-sm" data-restore="${x.id}">+ ${esc(x.name)}</button>`).join(" ")}</p>` : ""}</div>
      <div id="newduties"></div>
      <button class="btn btn-soft btn-sm" id="adddty" style="margin-top:10px">${ic("plus")}Add a duty</button>
      <div style="margin-top:16px"><b>Tell the media team</b><p class="sub" style="margin:4px 0 8px">Before the program starts. Each person is also told their own duties.</p>
        <div class="pick" id="mrem">${d.remind_choices.map((h) => `<label><input type="checkbox" value="${h}" ${d.media_reminders.includes(h) ? "checked" : ""}>${REMIND[h]}</label>`).join("")}</div></div>
      <div style="display:flex;justify-content:flex-end;gap:10px;margin-top:20px"><button class="btn btn-soft" data-close>Cancel</button><button class="btn btn-primary" id="msave">Save</button></div>`);
    const restore = new Set();
    $("#duties", md).addEventListener("click", (e) => {
      const h = e.target.closest("[data-hide]"); if (!h) return;
      const c = h.closest("[data-duty]"); c.hidden = true; c.dataset.gone = "1";
    });
    $("#hiddenduties", md).addEventListener("click", (e) => { const b = e.target.closest("[data-restore]"); if (!b) return; restore.add(Number(b.dataset.restore)); b.remove(); toast("It's back after you save."); });
    $("#adddty", md).onclick = () => $("#newduties", md).insertAdjacentHTML("beforeend", `<div class="card" data-new style="padding:14px;margin-top:10px">
        <input data-nname maxlength="60" placeholder="What needs doing? e.g. Backdrop setup">
        <label class="f" style="margin-top:8px">Add it to<select data-napp><option value="">This program only</option><option value="physical">Every physical program from now on</option><option value="online">Every online program from now on</option><option value="both">Every program from now on</option></select></label>
        <label class="checkline" style="display:flex;gap:8px;align-items:center;margin-top:8px"><input type="checkbox" data-nevery style="width:18px;height:18px"> The entire media team (anyone who joins it later too)</label>${peopleBox([])}</div>`);
    const ids = (root) => $$(".pick input:checked", root).map((i) => Number(i.value));
    $("#msave", md).onclick = async () => {
      const duties = $$("[data-duty]", md).map((c) => ({ id: Number(c.dataset.duty), user_ids: ids(c), everyone: $("[data-every]", c).checked, notes: $("[data-dnote]", c).value,
        name: c.dataset.custom === "1" ? $("[data-dname]", c).value : undefined, hidden: c.dataset.gone === "1" }));
      restore.forEach((id) => duties.push({ id, hidden: false, user_ids: [], everyone: false }));
      const fresh = $$("[data-new]", md).map((c) => ({ name: $("[data-nname]", c).value, applies: $("[data-napp]", c).value, user_ids: ids(c), everyone: $("[data-nevery]", c).checked })).filter((n) => n.name.trim());
      try {
        await api("POST", `/api/programs/${pid}/media`, { format: $("#mfmt", md).value, duties, new: fresh, media_reminders: $$("#mrem input:checked", md).map((i) => Number(i.value)) });
        closeModal(); toast("Saved. Everyone put in charge has been told."); done();
      } catch (e) { toast(e.message); }
    };
  }

  // The list of duties itself: rename, change where each applies, switch off, add or remove. Everything is editable.
  async function dutiesModal(done) {
    const d = await api("GET", "/api/duty-types");
    const row = (t = {}) => `<div class="card" data-tid="${t.id || ""}" style="padding:12px;margin-top:8px">
        <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center"><input data-tn value="${esc(t.name || "")}" maxlength="60" placeholder="Name" style="flex:2;min-width:160px">
          <select data-ta style="flex:1;min-width:130px">${[["physical", "Physical programs"], ["online", "Online programs"], ["both", "Every program"]].map(([k, l]) => `<option value="${k}" ${(t.applies || "both") === k ? "selected" : ""}>${l}</option>`).join("")}</select>
          <label class="f" style="flex:1;min-width:110px;margin:0"><span class="sub">Minutes before start</span><input type="number" min="0" max="240" data-tm value="${t.minutes_before || 0}"></label></div>
        <div style="display:flex;justify-content:space-between;margin-top:8px"><label class="checkline" style="display:flex;gap:8px;align-items:center"><input type="checkbox" data-tact ${t.active === 0 ? "" : "checked"} style="width:18px;height:18px"> In use</label>
          <button class="icon-btn" data-trm aria-label="Remove this duty">${ic("trash")}</button></div></div>`;
    const md = modal(`<h2>Media duties</h2><p class="sub" style="margin:4px 0 8px">The jobs a program can need. Each new program gets the ones that fit it (physical, online, or both). Change them any time.</p>
      <div id="tlist">${d.types.map(row).join("")}</div>
      <button class="btn btn-soft btn-sm" id="tadd" style="margin-top:10px">${ic("plus")}Add a duty</button>
      <div style="display:flex;justify-content:flex-end;gap:10px;margin-top:20px"><button class="btn btn-soft" data-close>Cancel</button><button class="btn btn-primary" id="tsavedty">Save</button></div>`);
    const gone = [];
    $("#tadd", md).onclick = () => $("#tlist", md).insertAdjacentHTML("beforeend", row());
    $("#tlist", md).addEventListener("click", (e) => {
      const b = e.target.closest("[data-trm]"); if (!b) return;
      const c = b.closest("[data-tid]"); if (c.dataset.tid && !confirm("Remove this duty from the list? Programs that already have it keep it.")) return;
      if (c.dataset.tid) gone.push({ id: Number(c.dataset.tid), delete: true }); c.remove();
    });
    $("#tsavedty", md).onclick = async () => {
      const types = $$("[data-tid]", md).map((c) => ({ id: c.dataset.tid ? Number(c.dataset.tid) : undefined, name: $("[data-tn]", c).value, applies: $("[data-ta]", c).value, minutes_before: $("[data-tm]", c).value, active: $("[data-tact]", c).checked }));
      try { await api("POST", "/api/duty-types", { types: [...types, ...gone] }); closeModal(); toast("Saved."); done(); } catch (e) { toast(e.message); }
    };
  }

  // ---------------------------------------------------------------- routing
  const routes = {
    home: [viewHome, "Home"], ...(ME.role === "subleader" ? { "my-people": [viewMyPeople, "My people"] } : {}), pathway: [viewPathway, "My journey"], growth: [viewGrowth, "My Growth Plan"], profile: [viewProfile, "Profile"], library: [viewLibrary, "Library"], ...(ME.can_schedule ? { schedule: [viewSchedule, "Schedule"] } : {}), programs: [viewPrograms, "Programs"], program: [viewProgram, "Attendance"],
    ...(isLeader ? { overview: [viewOverview, "Overview"], people: [viewPeople, "People"], person: [viewPerson, "Person"], "team-growth": [viewTeamGrowth, "Growth Plan"], verify: [viewVerify, "Verify"], signups: [viewSignups, "New sign-ups"], "leader-plan": [viewLeaderPlan, "Leaders' Growth Plan"], names: [viewNames, "Names & wording"], care: [viewCare, "Care"], teams: [viewTeams, "Teams"], text: [viewText, "Website text"] } : {}),
    ...(FOLLOW && leads ? { visits: [viewVisits, "Visits"] } : {}),
    ...(isPastor ? { leaders: [viewLeaders, "Leaders"], settings: [viewSettings, "Settings"], outbox: [viewOutbox, "Email outbox"] } : {}),
  };
  async function route() {
    const [name, arg] = (location.hash.slice(1) || (isLeader ? "overview" : "home")).split("/");
    const r = routes[name] || routes.home;
    $$("#nav a").forEach((a) => a.classList.toggle("active", a.getAttribute("href") === `#${name === "person" ? "people" : name === "program" ? "programs" : name}`));
    $("#title").textContent = r[1];
    drawer(false);
    try { await r[0](arg); } catch (e) { view.innerHTML = `<div class="card"><div class="empty">${ic("info")}<b>Couldn't load this</b>${esc(e.message)}</div></div>`; }
  }
  addEventListener("hashchange", () => { scrollTo(0, 0); route(); });
  // The master's "Editing finished" (menu): asks first, then every Edit text button goes for everyone. Settings turns it back on.
  $("#finish-editing")?.addEventListener("click", async (e) => {
    e.preventDefault();
    if (document.body.classList.contains("copy-editing")) return;   // while editing, the words in the menu are being edited instead
    if (!confirm("Are you sure editing is finished?\n\nEvery Edit text button disappears for all leaders and pastors, and the wording can't be changed. You can turn it back on later in Settings.")) return;
    try { await api("POST", "/api/copy/lock", { locked: true }); location.href = "/app#home"; location.reload(); } catch (err) { toast(err.message); }
  });

  (async () => {
    const m = await loadMe();
    $("#session-pill").textContent = `${m.session_now} session`;
    $("#bell-dot").hidden = !m.unread;
    if (isLeader) api("GET", "/api/verify").then((d) => setVerifyCount(d.items.length));
    if (isLeader) api("GET", "/api/signups").then((d) => setSignupCount(d.items.length));
    if (isLeader) api("GET", "/api/care").then((d) => setCareCount(d.items.filter((a) => a.status === "open" || a.status === "escalated").length));
    refreshLive(m);
    if (ME.can_schedule) setOverdueCount();
    if (FOLLOW && leads) setVisitCount();
    setInterval(() => { if (!document.hidden) refreshLive().catch(() => {}); }, 60000);
    route();
  })();
})();
