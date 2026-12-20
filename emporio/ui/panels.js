// On-demand pages: they only appear when you ask Emporio for them.
(function () {
  const $ = (id) => document.getElementById(id);
  const layer = $("panelLayer");
  const chartTip = $("chartTip");
  let onClose = () => {};
  let send = () => {};
  let current = null;
  let lastData = null;

  function el(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }

  const RANGE_LABEL = { "1d": "Today", "5d": "Last 5 days", "1mo": "Last month", "6mo": "Last 6 months", "1y": "Last year", "5y": "Last 5 years" };

  function money(v, cur) {
    if (v == null || isNaN(v)) return "–";
    const digits = Math.abs(v) >= 1000 ? 0 : Math.abs(v) >= 1 ? 2 : 4;
    try {
      return new Intl.NumberFormat(undefined, { style: "currency", currency: cur || "USD", maximumFractionDigits: digits, minimumFractionDigits: Math.min(digits, 2) }).format(v);
    } catch (_) {
      return `${v.toFixed(digits)} ${cur || ""}`;
    }
  }

  function pct(v) {
    if (v == null || isNaN(v)) return "";
    return `${v >= 0 ? "▲" : "▼"} ${Math.abs(v).toFixed(2)}%`;
  }

  function accent() {
    const v = getComputedStyle(document.documentElement).getPropertyValue("--accent-rgb").trim();
    return v || "216, 185, 122";
  }

  // ------------------------------------------------------------- charts
  function drawChart(canvas, points, range, currency, up) {
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const w = canvas.clientWidth, h = canvas.clientHeight;
    canvas.width = Math.round(w * dpr);
    canvas.height = Math.round(h * dpr);
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    if (!points || points.length < 2) return;
    const xs = points.map((p) => p[0]), ys = points.map((p) => p[1]);
    const x0 = xs[0], x1 = xs[xs.length - 1];
    let y0 = Math.min(...ys), y1 = Math.max(...ys);
    const padY = (y1 - y0) * 0.12 || Math.abs(y1) * 0.01 || 1;
    y0 -= padY; y1 += padY;
    const X = (x) => ((x - x0) / (x1 - x0 || 1)) * (w - 4) + 2;
    const Y = (y) => h - 4 - ((y - y0) / (y1 - y0)) * (h - 8);
    const line = up ? "127, 209, 160" : "229, 140, 124";
    const gold = accent();

    // baseline at the first price
    ctx.strokeStyle = `rgba(${gold}, 0.18)`;
    ctx.setLineDash([3, 4]);
    ctx.beginPath();
    ctx.moveTo(0, Y(ys[0]));
    ctx.lineTo(w, Y(ys[0]));
    ctx.stroke();
    ctx.setLineDash([]);

    const grad = ctx.createLinearGradient(0, 0, 0, h);
    grad.addColorStop(0, `rgba(${line}, 0.22)`);
    grad.addColorStop(1, `rgba(${line}, 0)`);
    ctx.beginPath();
    points.forEach((p, i) => (i ? ctx.lineTo(X(p[0]), Y(p[1])) : ctx.moveTo(X(p[0]), Y(p[1]))));
    ctx.lineTo(X(x1), h);
    ctx.lineTo(X(x0), h);
    ctx.closePath();
    ctx.fillStyle = grad;
    ctx.fill();

    ctx.beginPath();
    points.forEach((p, i) => (i ? ctx.lineTo(X(p[0]), Y(p[1])) : ctx.moveTo(X(p[0]), Y(p[1]))));
    ctx.strokeStyle = `rgb(${line})`;
    ctx.lineWidth = 1.6;
    ctx.lineJoin = "round";
    ctx.stroke();

    const last = points[points.length - 1];
    ctx.fillStyle = `rgb(${line})`;
    ctx.beginPath();
    ctx.arc(X(last[0]), Y(last[1]), 3, 0, Math.PI * 2);
    ctx.fill();

    // hover: nearest point
    canvas.onmousemove = (e) => {
      const r = canvas.getBoundingClientRect();
      const mx = e.clientX - r.left;
      let best = points[0], bd = Infinity;
      for (const p of points) {
        const d = Math.abs(X(p[0]) - mx);
        if (d < bd) { bd = d; best = p; }
      }
      const t = new Date(best[0]);
      const fmt = range === "1d" || range === "5d"
        ? t.toLocaleString([], { weekday: "short", hour: "2-digit", minute: "2-digit" })
        : t.toLocaleDateString([], { day: "numeric", month: "short", year: range === "5y" || range === "1y" ? "numeric" : undefined });
      chartTip.replaceChildren(document.createTextNode(money(best[1], currency)), el("small", null, fmt));
      chartTip.style.left = `${e.clientX + 14}px`;
      chartTip.style.top = `${e.clientY - 36}px`;
      chartTip.classList.add("show");
    };
    canvas.onmouseleave = () => chartTip.classList.remove("show");
  }

  // -------------------------------------------------------- investments
  function renderInvestments(data) {
    $("panelTitle").textContent = "Investments";
    $("panelSub").textContent = RANGE_LABEL[data.range] || data.range || "";
    const body = $("panelBody");
    body.replaceChildren();
    if (data.empty || !data.items.length) {
      body.appendChild(el("div", "empty", "Nothing saved yet. Tell Emporio what you own or want to follow, like “Emporio, I own 0.1 Bitcoin” or “watch Tesla for me”."));
      return;
    }
    const held = data.items.filter((i) => i.value != null && !i.error);
    if (held.length) {
      const strip = el("div", "summary-strip");
      const byCur = {};
      for (const i of held) byCur[i.currency] = (byCur[i.currency] || 0) + i.value;
      for (const [cur, total] of Object.entries(byCur)) {
        const box = el("div");
        box.appendChild(el("div", "s-label", `Holdings value (${cur})`));
        box.appendChild(el("div", "s-value", money(total, cur)));
        strip.appendChild(box);
      }
      body.appendChild(strip);
    }
    const grid = el("div", "inv-grid");
    const charts = [];
    data.items.forEach((i, idx) => {
      const card = el("div", "inv");
      card.style.animationDelay = `${idx * 60}ms`;
      const top = el("div", "inv-top");
      const left = el("div");
      const name = el("div", "inv-name", i.name || i.symbol);
      name.appendChild(el("span", "inv-tag", i.held ? "Owned" : "Watching"));
      left.appendChild(name);
      left.appendChild(el("div", "inv-sym", i.symbol));
      top.appendChild(left);
      if (!i.error) {
        const right = el("div");
        right.appendChild(el("div", "inv-price", money(i.price, i.currency)));
        right.appendChild(el("div", "inv-chg " + ((i.change_pct || 0) >= 0 ? "up" : "down"), pct(i.change_pct)));
        top.appendChild(right);
      }
      card.appendChild(top);
      if (i.error) {
        card.appendChild(el("div", "inv-err", "Couldn’t load prices right now."));
      } else {
        const c = el("canvas");
        card.appendChild(c);
        charts.push([c, i]);
        const foot = el("div", "inv-foot");
        foot.appendChild(el("span", null, i.quantity ? `${i.quantity} × ${money(i.price, i.currency)}${i.value != null ? " = " + money(i.value, i.currency) : ""}` : ""));
        foot.appendChild(el("span", null, i.gain_pct != null ? `Since you bought: ${pct(i.gain_pct)}` : i.source || ""));
        card.appendChild(foot);
      }
      grid.appendChild(card);
    });
    body.appendChild(grid);
    requestAnimationFrame(() => {
      for (const [c, i] of charts) drawChart(c, i.points, data.range, i.currency, (i.change_pct || 0) >= 0);
    });
  }

  // ----------------------------------------------------------- projects
  function renderProjects(data) {
    $("panelTitle").textContent = "Projects";
    const items = data.items || [];
    const activeCount = items.filter((p) => p.status !== "done").length;
    $("panelSub").textContent = `${activeCount} in progress`;
    const body = $("panelBody");
    body.replaceChildren();
    if (!items.length) {
      body.appendChild(el("div", "empty", "No projects yet. Say “Emporio, add a project called…” and tell him the next step and deadline."));
      return;
    }
    const grid = el("div", "proj-grid");
    items.forEach((p, idx) => {
      const card = el("div", "proj" + (p.status === "done" ? " done" : ""));
      card.style.animationDelay = `${idx * 60}ms`;
      const head = el("div", "proj-head");
      head.appendChild(el("div", "proj-name", p.name));
      head.appendChild(el("span", "proj-status", p.status || "active"));
      card.appendChild(head);
      if (p.description) card.appendChild(el("div", "proj-desc", p.description));
      if (p.next_step && p.status !== "done") {
        const n = el("div", "proj-next");
        n.appendChild(el("b", null, "Next step"));
        n.appendChild(document.createTextNode(p.next_step));
        card.appendChild(n);
      }
      const meta = el("div", "proj-meta");
      if (p.deadline) {
        const d = p.days_left;
        const txt = d == null ? `Due ${p.deadline}` : d < 0 ? `Overdue by ${-d} day${d === -1 ? "" : "s"}` : d === 0 ? "Due today" : d === 1 ? "Due tomorrow" : `Due in ${d} days`;
        meta.appendChild(el("span", d != null && d <= 2 && p.status !== "done" ? "urgent" : null, txt));
      }
      if (p.priority && p.priority !== "normal") meta.appendChild(el("span", null, `${p.priority} priority`));
      if (p.link) meta.appendChild(el("span", null, "Linked to Claude"));
      if (p.updated) meta.appendChild(el("span", null, `Updated ${p.updated}`));
      card.appendChild(meta);
      grid.appendChild(card);
    });
    body.appendChild(grid);
  }

  // ---------------------------------------------------------- Gmail view
  // Gmail inside Emporio: important and other emails, click one to read it here.
  let gmailTab = "important";
  let openEmailId = null;

  function renderGmail(d) {
    $("panelTitle").textContent = "Gmail";
    const body = $("panelBody");
    if (d.loading && body.querySelector(".gmail")) return;  // keep the old list while it refreshes
    body.replaceChildren();
    if (d.loading) {
      $("panelSub").textContent = "Loading";
      const sk = el("div", "gmail");
      for (let i = 0; i < 7; i++) sk.appendChild(el("div", "skeleton"));
      body.appendChild(sk);
      return;
    }
    if (d.error) {
      $("panelSub").textContent = "";
      body.appendChild(el("div", "empty", d.error));
      return;
    }
    const lists = { important: d.important || [], other: d.other || [] };
    const unread = (k) => lists[k].filter((e) => e.unread).length;
    $("panelSub").textContent = d.unread_important ? `${d.unread_important} unread important` : "All caught up";

    const wrap = el("div", "gmail");
    const seg = el("div", "segmented");
    const thumb = el("span", "seg-thumb");
    seg.appendChild(thumb);
    const tabs = {};
    for (const [key, label] of [["important", "Important"], ["other", "Everything else"]]) {
      const b = el("button", "seg-btn" + (gmailTab === key ? " on" : ""));
      b.appendChild(document.createTextNode(label));
      const n = unread(key);
      if (n) b.appendChild(el("span", "seg-count", String(n)));
      b.addEventListener("click", () => { gmailTab = key; openEmailId = null; draw(); });
      seg.appendChild(b);
      tabs[key] = b;
    }
    wrap.appendChild(seg);
    const list = el("div", "mail-list");
    wrap.appendChild(list);
    body.appendChild(wrap);

    function draw() {
      for (const k in tabs) tabs[k].classList.toggle("on", k === gmailTab);
      seg.classList.toggle("right", gmailTab === "other");
      list.replaceChildren();
      const items = lists[gmailTab];
      if (!items.length) list.appendChild(el("div", "empty", "Nothing here."));
      items.forEach((e, idx) => {
        const row = el("div", "mail" + (e.unread ? " unread" : ""));
        row.style.animationDelay = `${Math.min(idx, 12) * 28}ms`;
        row.dataset.id = e.id;
        const top = el("div", "mail-top");
        top.appendChild(el("span", "mail-from", e.from));
        top.appendChild(el("span", "mail-when", e.when || ""));
        row.appendChild(top);
        row.appendChild(el("div", "mail-subject", e.subject));
        row.appendChild(el("div", "mail-snippet", e.snippet || ""));
        const full = el("div", "mail-full");
        row.appendChild(full);
        row.addEventListener("click", (ev) => {
          if (ev.target.closest(".mail-full")) return;
          const opening = !row.classList.contains("open");
          list.querySelectorAll(".mail.open").forEach((r) => r.classList.remove("open"));
          openEmailId = opening ? e.id : null;
          if (!opening) return;
          row.classList.add("open");
          row.classList.remove("unread");
          if (!full.dataset.loaded) {
            full.replaceChildren(el("div", "skeleton"), el("div", "skeleton short"));
            send({ type: "read_email", id: e.id });
          }
        });
        list.appendChild(row);
      });
    }
    draw();
  }

  function emailBody(id, email) {
    const row = document.querySelector(`.mail[data-id="${CSS.escape(id)}"]`);
    if (!row) return;
    const full = row.querySelector(".mail-full");
    full.replaceChildren();
    full.dataset.loaded = "1";
    if (!email || email.error) {
      full.appendChild(el("div", "mail-text", (email && email.error) || "Couldn’t open this email."));
      return;
    }
    full.appendChild(el("div", "mail-text", email.body || "(This email has no text.)"));
    const a = el("button", "mail-open", "Open in Gmail");
    a.addEventListener("click", () => send({ type: "open_link", url: `https://mail.google.com/mail/u/0/#inbox/${id}` }));
    full.appendChild(a);
  }

  // An email he wrote for you: shown before it's sent, and once it's sent.
  function renderEmail(d) {
    const sent = d.status === "sent";
    $("panelTitle").textContent = sent ? "Email sent" : "New email";
    $("panelSub").textContent = sent ? "" : "Not sent yet";
    const body = $("panelBody");
    body.replaceChildren();
    const box = el("div", "mail-draft" + (sent ? " sent" : ""));
    const to = el("div", "field");
    to.appendChild(document.createTextNode("To "));
    to.appendChild(el("b", null, d.to_name && d.to_name !== d.to ? `${d.to_name} <${d.to}>` : d.to || ""));
    box.appendChild(to);
    const subj = el("div", "field");
    subj.appendChild(document.createTextNode("Subject "));
    subj.appendChild(el("b", null, d.subject || "(no subject)"));
    box.appendChild(subj);
    box.appendChild(el("div", "body", d.body || ""));
    box.appendChild(el("div", "hint", sent ? "Sent from your Gmail." :
      "Say “send it” to send, or tell me what to change."));
    body.appendChild(box);
  }

  // ------------------------------------------------------------- public
  function open(panel, data) {
    current = panel;
    lastData = data;
    if (panel === "investments") renderInvestments(data || {});
    else if (panel === "projects") renderProjects(data || {});
    else if (panel === "email") renderEmail(data || {});
    else if (panel === "gmail") renderGmail(data || {});
    layer.classList.add("open");
    layer.setAttribute("aria-hidden", "false");
  }

  function close(notify = true) {
    if (!current) return;
    current = null;
    layer.classList.remove("open");
    layer.setAttribute("aria-hidden", "true");
    chartTip.classList.remove("show");
    if (notify) onClose();
  }

  $("panelClose").addEventListener("click", () => close());
  layer.addEventListener("click", (e) => { if (e.target === layer) close(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && current) close(); });
  let resizeTimer = null;
  window.addEventListener("resize", () => {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(() => { if (current === "investments") renderInvestments(lastData || {}); }, 150);
  });

  window.Panels = {
    show(msg) {
      if (!msg || !msg.panel) close(false);
      else open(msg.panel, msg.data);
    },
    update(panel, data) { if (current === panel) open(panel, data); },
    onClose(fn) { onClose = fn; },
    setSend(fn) { send = fn; },
    emailBody,
    get current() { return current; },
  };
})();
