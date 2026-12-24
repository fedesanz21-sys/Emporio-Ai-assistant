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
  function renderWeather(w) {
    const box = $("weather");
    box.hidden = !w || !w.now;
    if (box.hidden) return;
    const n = w.now, today = (w.days || [])[0] || {};
    $("wxNum").textContent = `${n.temp}°`;
    const rain = today.rain_chance != null && today.rain_chance >= 30 ? `${today.rain_chance}% rain` : "";
    $("wxSub").replaceChildren(el("span", "strong", `${n.summary} in ${w.city}`),
      document.createTextNode(today.max != null ? [`${today.max}° / ${today.min}°`, rain].filter(Boolean).join(", ") : `Feels like ${n.feels_like}°`));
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
    if (diff < 0) return diff === -1 ? "Since yesterday" : `${-diff} days ago`;
    if (diff === 0) return `Today, ${hm}`;
    if (diff === 1) return `Tomorrow, ${hm}`;
    if (diff < 7) return `${due.toLocaleDateString("en-GB", { weekday: "long" })}, ${hm}`;
    return due.toLocaleDateString("en-GB", { day: "numeric", month: "short" });
  }

  // ---------- state ----------
  let lastState = "";
  function setState(state) {
    if (window.Music && (state === "thinking" || state === "speaking")) window.Music.touched();
    // Over the lyrics, his answer steps aside soon after he's done.
    if (lastState === "speaking" && state !== "speaking" && theme === "music" && document.documentElement.dataset.mlyrics === "1") {
      clearTimeout(captionTimer);
      captionTimer = setTimeout(hideCaption, 3500);
    }
    lastState = state;
    window.Orb.setState(state);
    const label = STATE_LABEL[state];
    $("stateLabel").textContent = typeof label === "function" ? label() : label ?? state;
  }

  function showCaption(text) {
    const c = $("caption");
    hideCaption();
    clearTimeout(captionTimer);
    setTimeout(() => {
      c.textContent = text;
      c.classList.toggle("long", text.length > 110);
      c.classList.add("show");
      document.documentElement.dataset.answer = "1"; // the greeting (or the song's bar) makes room
    }, 180);
    captionTimer = setTimeout(hideCaption, 25000);
  }
  function hideCaption() {
    $("caption").classList.remove("show");
    delete document.documentElement.dataset.answer;
  }

  // ---------- conversation ----------
  // The last thing said sits next to the Chat drop; the whole conversation opens from it.
  function showLast() {
    const last = (who) => { const all = $("messages").querySelectorAll(`.msg.${who} .text`); return all.length ? all[all.length - 1].textContent : ""; };
    $("chatYou").textContent = last("user");
    $("chatHim").textContent = last("assistant") || "Say “Emporio” or type below.";
  }
  function openConvo(on) {
    $("convo").classList.toggle("open", on);
    $("convo").setAttribute("aria-hidden", String(!on));
    $("chatCard").setAttribute("aria-expanded", String(on));
    if (on) $("messages").scrollTop = $("messages").scrollHeight;
  }
  $("chatCard").addEventListener("click", () => openConvo(!$("convo").classList.contains("open")));
  $("convoClose").addEventListener("click", () => openConvo(false));
  document.addEventListener("click", (e) => { if (!e.target.closest(".convo, #chatCard, .composer")) openConvo(false); });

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
    showLast();
  }

  // ---------- Gmail and Classroom ----------
  // One number on the drop and a line or two next to it. Click for the full view.
  const MAIL_ICON = '<svg viewBox="0 0 24 24"><rect x="3" y="5.5" width="18" height="13" rx="2.5"/><path d="M4 7.5l8 6 8-6"/></svg>';
  const WORK_ICON = '<svg viewBox="0 0 24 24"><path d="M6 3.5h12v17l-6-4-6 4z"/></svg>';
  function setNumber(node, n, icon) {
    if (n == null) node.innerHTML = icon; else node.textContent = String(n);
    node.classList.toggle("two", n != null && String(n).length > 1);
  }

  function renderWidgets(w) {
    renderMail(w || {});
    renderHomework(w || {});
  }

  function renderMail(w) {
    const m = w.mail, sub = $("mailSub");
    if (w.google && m && !m.error) {
      setNumber($("mailNum"), m.today || 0);
      const from = (m.senders || []).slice(0, 2);
      sub.textContent = m.today && from.length
        ? `From ${m.today > from.length ? `${from.join(", ")} and more` : from.join(" and ")}`
        : "You’re all caught up";
      return;
    }
    setNumber($("mailNum"), null, MAIL_ICON);
    sub.textContent = w.google === undefined ? "Loading…"
      : !w.google ? "Say “Emporio, connect my Gmail”" : "Couldn’t load Gmail right now";
  }

  // How much is left, and what's next. Click opens Classroom's to-do.
  function renderHomework(w) {
    const h = w.homework, sub = $("hwSub");
    const total = h ? (h.due_soon || 0) + (h.overdue || 0) : 0;
    if (!h || h.error || (!total && h.hint)) {
      setNumber($("hwNum"), null, WORK_ICON);
      sub.textContent = w.google === undefined ? "Loading…"
        : h && h.needs_sign_in ? "Sign in to Classroom in the Chrome window, then ask again"
        : "Say “Emporio, check my Classroom”";
      return;
    }
    setNumber($("hwNum"), total);
    sub.replaceChildren();
    const next = (h.items || []).find((i) => !i.overdue) || (h.items || [])[0];
    if (next) {
      sub.appendChild(el("span", "strong", next.title));
      sub.appendChild(el("span", null, next.due ? relativeDue(next.due) : (next.due_text || "No due date")));
    } else {
      sub.appendChild(el("span", null, "Nothing to do. You’re clear."));
    }
    if (h.overdue) sub.appendChild(el("span", "late", `${h.overdue} overdue`));
  }
  renderWidgets({});

  $("mailCard").addEventListener("click", () => send({ type: "open_gmail" }));
  $("hwCard").addEventListener("click", () => send({ type: "open_classroom" }));

  // Mic, brain and Google only show up here when one of them needs you.
  function renderHealth(h) {
    const pills = $("pills");
    pills.replaceChildren();
    if (!h) return;
    const add = (label, title) => { const p = el("span", "pill", label); p.title = title || ""; pills.appendChild(p); };
    if (h.mic === "error") add("Microphone problem", h.mic_error);
    if (!h.claude) add("No brain key", "Add a free GEMINI_API_KEY to the settings file (edit_settings)");
    if (!h.google) add("Google not connected", `Run connect_google.${SCRIPT_EXT}`);
  }
  let lastHealth = null;

  function setMuted(m) {
    muted = m;
    const b = $("muteBtn");
    b.classList.toggle("active", m);
    b.setAttribute("aria-pressed", String(m));
    b.title = m ? "Turn the microphone on" : "Mute the microphone";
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
          showLast();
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
          showLast();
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
    if (e.key === "Escape") { send({ type: "stop" }); openConvo(false); }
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
