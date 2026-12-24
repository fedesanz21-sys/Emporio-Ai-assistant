(function () {
  const $ = (id) => document.getElementById(id);
  const IS_MAC = /Mac/i.test(navigator.platform || navigator.userAgent);
  const SCRIPT_EXT = IS_MAC ? "command" : "bat";
  const names = { user: "Fede", assistant: "Emporio" };
  let muted = false;
  let socket = null;
  let captionTimer = null;

  const STATE_LABEL = {
    starting: "Starting up",
    idle: "",
    listening: "", // the normal resting state: nothing to say
    hearing: "Hearing you",
    thinking: "Thinking",
    speaking: "Speaking",
    muted: "Microphone off",
  };

  const TOOL_LABEL = {
    open_app: (a) => `Opening ${a.name}`,
    open_website: (a) => `Opening ${a.target}`,
    play_spotify: (a) => (a.query ? `Spotify · ${a.query}` : "Starting Spotify"),
    media_control: (a) => `Media · ${String(a.action).replace("_", " ")}`,
    now_playing: () => "Checking what’s playing",
    check_email: () => "Checking Gmail",
    read_email: () => "Reading an email",
    check_homework: () => "Checking Classroom",
    check_classroom: () => "Reading Classroom",
    show_gmail: () => "Opening Gmail",
    draft_email: (a) => `Writing an email${a.to ? " to " + a.to : ""}`,
    send_email: () => "Sending the email",
    remember: (a) => (a.forget ? "Forgetting a note" : "Saving to memory"),
    close_app: (a) => `Closing ${a.name}`,
    pc_status: () => "Checking the PC",
    get_weather: () => "Checking the weather",
    show_investments: () => "Loading investments",
    add_investment: (a) => `Saving ${a.asset}`,
    remove_investment: (a) => `Removing ${a.asset}`,
    show_projects: () => "Opening projects",
    manage_project: (a) => `Project · ${a.name}`,
    open_project: (a) => `Opening ${a.name}`,
    set_theme: (a) => `Theme · ${a.theme}`,
    lyrics: (a) => ({ lyrics: "Lyrics on", both: "Cover and lyrics", cover: "Lyrics off" }[a.view] || "Lyrics"),
    concentrate_mode: () => "Lock-in mode · Lock In",
    music_saver: () => "Music screensaver",
    close_panel: () => "Closing the page",
  };

  // ---------- theme ----------
  let theme = "music";
  function applyTheme(t, tell) {
    if (!["music", "midnight", "silver", "space"].includes(t)) return;
    theme = t;
    document.documentElement.dataset.theme = t;
    try { localStorage.setItem("emporio-theme", t); } catch (_) {}
    document.querySelectorAll("[data-theme-opt]").forEach((b) => b.classList.toggle("active", b.dataset.themeOpt === t));
    // Let the CSS variables settle, then recolor the orb.
    requestAnimationFrame(() => window.Orb.refreshPalette());
    window.Sky.setActive(t === "space");
    if (window.Silver) window.Silver.setActive(t === "silver");
    if (window.Music) window.Music.setActive(t === "music");
    if (tell) send({ type: "theme", theme: t });
  }
  {
    let saved = null;
    try { saved = localStorage.getItem("emporio-theme"); } catch (_) {}
    applyTheme("music", false); // the default, and what a look that's gone falls back to
    if (saved) applyTheme(saved, false);
  }

  // ---------- weather ----------
  const WX_ICONS = {
    clear: '<circle cx="12" cy="12" r="4.2"/><path d="M12 2.5v2.2M12 19.3v2.2M2.5 12h2.2M19.3 12h2.2M5.3 5.3l1.6 1.6M17.1 17.1l1.6 1.6M5.3 18.7l1.6-1.6M17.1 6.9l1.6-1.6"/>',
    night: '<path d="M19.5 14.5A8 8 0 0 1 9.5 4.5a8 8 0 1 0 10 10z"/>',
    partly: '<path d="M8.5 6.2a4 4 0 0 1 6.9 2"/><path d="M6 3.6v1.4M2.6 8.5H4M3.6 4.5l1 1"/><path d="M7 19.5h10a3.5 3.5 0 0 0 .4-7 5 5 0 0 0-9.6 1.2A2.9 2.9 0 0 0 7 19.5z"/>',
    cloud: '<path d="M6.5 18.5h11a4 4 0 0 0 .5-8 5.5 5.5 0 0 0-10.6 1.3A3.4 3.4 0 0 0 6.5 18.5z"/>',
    rain: '<path d="M6.5 14.5h11a4 4 0 0 0 .5-8 5.5 5.5 0 0 0-10.6 1.3A3.4 3.4 0 0 0 6.5 14.5z"/><path d="M8 17.5l-1 2.5M12 17.5l-1 2.5M16 17.5l-1 2.5"/>',
    snow: '<path d="M6.5 14.5h11a4 4 0 0 0 .5-8 5.5 5.5 0 0 0-10.6 1.3A3.4 3.4 0 0 0 6.5 14.5z"/><path d="M8 18.5h.01M12 20h.01M16 18.5h.01"/>',
    storm: '<path d="M6.5 14.5h11a4 4 0 0 0 .5-8 5.5 5.5 0 0 0-10.6 1.3A3.4 3.4 0 0 0 6.5 14.5z"/><path d="M12.5 15.5l-2 3.5h3l-2 3"/>',
    fog: '<path d="M4 9h16M6 13h12M4 17h16"/>',
  };
  function renderWeather(w) {
    const box = $("weather");
    box.replaceChildren();
    if (!w || !w.now) return;
    const n = w.now, today = (w.days || [])[0] || {};
    const iconKey = !n.is_day && (n.icon === "clear" || n.icon === "partly") ? "night" : n.icon;
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.innerHTML = WX_ICONS[iconKey] || WX_ICONS.cloud;
    box.appendChild(svg);
    box.appendChild(el("span", "w-temp", `${n.temp}°`));
    const d = el("span", "w-desc");
    d.appendChild(el("b", null, `${n.summary} · ${w.city}`));
    const rain = today.rain_chance != null && today.rain_chance >= 30 ? ` · ${today.rain_chance}% rain` : "";
    d.appendChild(el("span", null, today.max != null ? `High ${today.max}° · Low ${today.min}°${rain}` : `Feels like ${n.feels_like}°`));
    box.appendChild(d);
  }

  // ---------- clock ----------
  function tick() {
    const now = new Date();
    $("time").textContent = now.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false });
    $("date").textContent = now.toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" });
    const h = now.getHours();
    const part = h < 5 ? "Late night" : h < 12 ? "Good morning" : h < 19 ? "Good afternoon" : "Good evening";
    $("greeting").textContent = `${part}, ${names.user}.`;
  }
  tick();
  setInterval(tick, 1000);

  // ---------- helpers ----------
  function el(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }

  function toast(text) {
    const t = $("toast");
    t.textContent = text;
    t.classList.add("show");
    clearTimeout(toast._t);
    toast._t = setTimeout(() => t.classList.remove("show"), 4000);
  }

  function relativeDue(iso) {
    if (!iso) return "No due date";
    const due = new Date(iso);
    const now = new Date();
    const day = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
    const diff = Math.round((day(due) - day(now)) / 86400000);
    const hm = due.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false });
    if (diff < 0) return diff === -1 ? "Overdue · yesterday" : `Overdue · ${-diff} days`;
    if (diff === 0) return `Today · ${hm}`;
    if (diff === 1) return `Tomorrow · ${hm}`;
    if (diff < 7) return `${due.toLocaleDateString("en-GB", { weekday: "long" })} · ${hm}`;
    return due.toLocaleDateString("en-GB", { day: "numeric", month: "short" });
  }

  // ---------- state ----------
  let lastState = "";
  function setState(state) {
    if (window.Music && (state === "thinking" || state === "speaking")) window.Music.touched();
    // Over the lyrics, his answer steps aside soon after he's done.
    if (lastState === "speaking" && state !== "speaking" && theme === "music" && document.documentElement.dataset.mlyrics === "1") {
      clearTimeout(captionTimer);
      captionTimer = setTimeout(() => $("caption").classList.remove("show"), 3500);
    }
    lastState = state;
    window.Orb.setState(state);
    const label = STATE_LABEL[state];
    $("stateLabel").textContent = typeof label === "function" ? label() : label ?? state;
  }

  function showCaption(text) {
    const c = $("caption");
    c.classList.remove("show");
    clearTimeout(captionTimer);
    setTimeout(() => {
      c.textContent = text;
      c.classList.add("show");
    }, 180);
    captionTimer = setTimeout(() => c.classList.remove("show"), 25000);
  }

  // ---------- conversation ----------
  function addMessage(role, text, opts = {}) {
    const box = $("messages");
    const m = el("div", `msg ${role}`);
    if (role !== "tool") {
      m.appendChild(el("div", "who", `${role === "user" ? names.user : names.assistant}${opts.time ? " · " + opts.time : ""}`));
    }
    m.appendChild(el("div", "text", text));
    box.appendChild(m);
    while (box.children.length > 60) box.removeChild(box.firstChild);
    box.scrollTop = box.scrollHeight;
  }

  // ---------- widgets ----------
  // Simple cards: one number and one line. Click for the full view.
  function renderWidgets(w) {
    const mailBody = $("mailBody"), hwBody = $("hwBody");
    mailBody.replaceChildren();
    hwBody.replaceChildren();
    $("mailMeta").textContent = "";
    $("hwMeta").textContent = "";

    if (!w || w.google === undefined) {
      mailBody.appendChild(el("div", "placeholder", "Loading…"));
      hwBody.appendChild(el("div", "placeholder", "Loading…"));
      return;
    }
    if (!w.google) {
      mailBody.appendChild(el("div", "placeholder", "Say “Emporio, connect my Gmail”."));
    } else if (w.mail && !w.mail.error) {
      const m = w.mail;
      mailBody.appendChild(stat(m.today, m.today === 1 ? "important email today" : "important emails today"));
      const line = m.today && m.senders && m.senders.length
        ? `From ${m.senders.slice(0, 2).join(" and ")}${m.today > m.senders.slice(0, 2).length ? " and more" : ""}`
        : "You’re all caught up.";
      mailBody.appendChild(el("div", "card-line", line));
    } else {
      mailBody.appendChild(el("div", "placeholder", "Couldn’t load Gmail right now."));
    }
    renderHomework(w.homework, hwBody);
  }

  function stat(n, label) {
    const box = el("div", "stat");
    const num = el("div", "stat-num", String(n == null ? "–" : n));
    box.appendChild(num);
    box.appendChild(el("div", "stat-label", label));
    return box;
  }

  // The Classroom card: how much is left, and what's next. Click opens Classroom's to-do.
  function renderHomework(h, hwBody) {
    if (!h || h.error) {
      const msg = h && h.needs_sign_in
        ? "Sign in to Classroom in the Chrome window, then say “Emporio, check my Classroom”."
        : "Say “Emporio, check my Classroom”.";
      hwBody.appendChild(el("div", "placeholder", msg));
      return;
    }
    if (h.updated) $("hwMeta").textContent = h.updated;
    const total = (h.due_soon || 0) + (h.overdue || 0);
    if (!total && h.hint) {
      hwBody.appendChild(el("div", "placeholder", "Say “Emporio, check my Classroom”."));
      return;
    }
    const box = stat(total, total === 1 ? "thing to do" : "things to do");
    if (h.overdue) box.appendChild(el("span", "badge danger", `${h.overdue} overdue`));
    hwBody.appendChild(box);
    const next = (h.items || []).find((i) => !i.overdue) || (h.items || [])[0];
    if (next) {
      const line = el("div", "card-line");
      line.appendChild(el("span", "due", next.due ? relativeDue(next.due) : (next.due_text || "No due date")));
      line.appendChild(document.createTextNode(` · ${next.title}`));
      hwBody.appendChild(line);
    } else {
      hwBody.appendChild(el("div", "card-line", "Nothing to do. You’re clear."));
    }
  }

  function tapCard(id, fn) {
    const card = $(id);
    card.addEventListener("click", fn);
    card.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); fn(); } });
  }
  tapCard("mailCard", () => send({ type: "open_gmail" }));
  tapCard("hwCard", () => send({ type: "open_classroom" }));

  // Show only whole rows that fit in a card; never a half-cut line.
  function fitRows() {
    for (const body of [$("mailBody"), $("hwBody")]) {
      const limit = body.getBoundingClientRect().bottom;
      for (const row of body.querySelectorAll(".row")) row.style.display = "";
      for (const row of body.querySelectorAll(".row")) {
        if (row.getBoundingClientRect().bottom > limit + 1) row.style.display = "none";
      }
    }
  }
  window.addEventListener("resize", fitRows);
  // Refit whenever the cards change size (weather line loading, fonts arriving).
  if (window.ResizeObserver) {
    const ro = new ResizeObserver(() => requestAnimationFrame(fitRows));
    ro.observe($("mailBody"));
    ro.observe($("hwBody"));
  }
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(fitRows);

  function renderHealth(h) {
    const pills = $("pills");
    pills.replaceChildren();
    const add = (label, ok, title) => {
      const p = el("span", "pill " + (ok ? "ok" : "bad"));
      p.appendChild(el("i"));
      p.appendChild(document.createTextNode(label));
      if (title) p.title = title;
      pills.appendChild(p);
    };
    if (!h) return;
    add("Mic", h.mic === "on" && !muted, h.mic_error || (muted ? "Microphone muted" : ""));
    add("Brain", !!h.claude, h.claude ? `Thinking with ${h.brain || "AI"}` : "Add a free GEMINI_API_KEY to the settings file (edit_settings)");
    add("Google", !!h.google, h.google ? "" : `Run connect_google.${SCRIPT_EXT}`);
  }
  let lastHealth = null;

  function setMuted(m) {
    muted = m;
    const b = $("muteBtn");
    b.classList.toggle("active", m);
    b.querySelector("span").textContent = m ? "Mic off" : "Mic on";
    renderHealth(lastHealth);
  }

  // ---------- socket ----------
  function connect() {
    socket = new WebSocket(`ws://${location.host}/ws`);
    socket.onmessage = (ev) => {
      const msg = JSON.parse(ev.data);
      switch (msg.type) {
        case "snapshot":
          Object.assign(names, msg.names || {});
          tick();
          $("messages").replaceChildren();
          for (const m of msg.history) addMessage(m.role, m.text, { time: m.time });
          lastHealth = msg.health;
          setMuted(!!msg.muted);
          renderWidgets(msg.widgets || {});
          renderWeather(msg.weather);
          if (msg.location) window.Sky.setLocation(msg.location);
          if (msg.music && window.Music) window.Music.update(msg.music);
          if (msg.theme) applyTheme(msg.theme, false);
          window.Panels.show(msg.panel);
          setState(msg.state);
          {
            const last = msg.history[msg.history.length - 1];
            if (last && last.role === "assistant") showCaption(last.text);
          }
          break;
        case "state":
          setState(msg.state);
          break;
        case "message":
          addMessage(msg.role, msg.text, { time: msg.time });
          if (window.Music) window.Music.touched();
          if (msg.role === "assistant") showCaption(msg.text);
          break;
        case "heard": {
          // What you really said (Gemini heard it better than the quick local guess).
          const mine = $("messages").querySelectorAll(".msg.user .text");
          if (mine.length) mine[mine.length - 1].textContent = msg.text;
          break;
        }
        case "tool": {
          const f = TOOL_LABEL[msg.name];
          addMessage("tool", f ? f(msg.args || {}) : msg.name);
          break;
        }
        case "speech":
          window.Orb.speak(msg.envelope, msg.rate);
          break;
        case "widgets":
          renderWidgets(msg.widgets);
          break;
        case "health":
          lastHealth = msg.health;
          renderHealth(msg.health);
          if (msg.health.mic === "error") toast("Microphone problem: " + (msg.health.mic_error || "check Windows sound settings"));
          break;
        case "notice":
          toast(msg.text);
          break;
        case "weather":
          renderWeather(msg.weather);
          break;
        case "theme":
          applyTheme(msg.theme, false);
          break;
        case "panel":
          window.Panels.show(msg);
          break;
        case "email_body":
          window.Panels.emailBody(msg.id, msg.email);
          break;
        case "music":
          if (window.Music) window.Music.update(msg);
          break;
        case "music_view":
          if (window.Music) window.Music.setView(msg.view);
          break;
        case "music_saver":
          // After the theme switch has settled.
          if (window.Music) setTimeout(() => window.Music.setSaver(!!msg.on), 60);
          break;
        case "called":
          if (window.Music) window.Music.called();
          break;
      }
    };
    socket.onclose = () => {
      setState("idle");
      $("stateLabel").textContent = "Reconnecting…";
      setTimeout(connect, 1500);
    };
  }
  connect();

  function send(obj) {
    if (socket && socket.readyState === WebSocket.OPEN) socket.send(JSON.stringify(obj));
  }
  if (window.Music) window.Music.setSender(send);

  // ---------- controls ----------
  $("composer").addEventListener("submit", (e) => {
    e.preventDefault();
    const input = $("input");
    const text = input.value.trim();
    if (!text) return;
    send({ type: "text", text });
    input.value = "";
  });
  $("muteBtn").addEventListener("click", () => {
    setMuted(!muted);
    send({ type: "mute", muted });
  });
  $("stopBtn").addEventListener("click", () => send({ type: "stop" }));

  const themePop = $("themePop"), themeBtn = $("themeBtn");
  function togglePop(open) {
    themePop.classList.toggle("open", open);
    themeBtn.setAttribute("aria-expanded", String(open));
  }
  themeBtn.addEventListener("click", (e) => {
    e.stopPropagation();
    togglePop(!themePop.classList.contains("open"));
  });
  document.querySelectorAll("[data-theme-opt]").forEach((b) =>
    b.addEventListener("click", () => {
      applyTheme(b.dataset.themeOpt, true);
      togglePop(false);
    })
  );
  document.addEventListener("click", (e) => {
    if (!e.target.closest(".theme-wrap")) togglePop(false);
  });
  window.Panels.onClose(() => send({ type: "panel_closed" }));
  window.Panels.setSend(send);
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") send({ type: "stop" });
    if (e.key === "F11" && window.pywebview) { e.preventDefault(); window.pywebview.api.toggle_fullscreen(); }
  });

  // Window buttons only exist inside the app window, not in a normal browser tab.
  function enableWindowControls() {
    const wc = $("winControls");
    if (IS_MAC) {
      // Mac style: red, yellow and green dots on the left, in that order.
      document.documentElement.classList.add("mac");
      const close = wc.querySelector('[data-win="close"]');
      wc.prepend(close);
      // The green dot means full screen on a Mac.
      const green = wc.querySelector('[data-win="toggle_maximize"]');
      green.dataset.win = "toggle_fullscreen";
      green.setAttribute("aria-label", "Full screen");
      const top = document.querySelector(".topbar");
      top.insertBefore(wc, top.firstChild);
    }
    wc.hidden = false;
    // Keep clicks on the buttons from starting a window drag.
    $("winControls").addEventListener("mousedown", (e) => e.stopPropagation());
    document.querySelectorAll("[data-win]").forEach((b) =>
      b.addEventListener("click", () => window.pywebview.api[b.dataset.win]())
    );
  }
  if (window.pywebview && window.pywebview.api) enableWindowControls();
  else window.addEventListener("pywebviewready", enableWindowControls);
})();
