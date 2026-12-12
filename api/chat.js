// Emporio on your phone: the brain. Runs as a Vercel serverless function.
//
// The phone app sends what was said (typed text or a short WAV recording), the
// recent conversation and the facts Emporio remembers. This function asks Google
// Gemini, runs the tools that make sense away from the Mac (weather), and sends
// back the reply plus "actions" for the app (change theme, Spotify link, remember).
//
// Settings (Vercel > Project > Settings > Environment Variables):
//   GEMINI_API_KEY     required. Free key from https://aistudio.google.com/apikey
//   EMPORIO_PASSCODE   required. Anyone without it is refused (protects your key).
//   EMPORIO_USER_NAME  optional, default "Fede"
//   EMPORIO_CITY, EMPORIO_LATITUDE, EMPORIO_LONGITUDE   optional, default Madrid
//   FOCUS_PLAYLIST_LINK  optional: share link of the Lock In playlist
//   GEMINI_MODEL, GEMINI_BACKUP_MODEL   optional

const crypto = require("crypto");

const ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions";
const MAX_AUDIO_B64 = 3_000_000; // about 45 s of 16 kHz speech
const MAX_TEXT = 2000;
const THEMES = ["gold", "midnight", "space", "crimson"];

const env = (name, fallback = "") => (process.env[name] || fallback).trim();

function safeEqual(a, b) {
  const x = crypto.createHash("sha256").update(String(a)).digest();
  const y = crypto.createHash("sha256").update(String(b)).digest();
  return crypto.timingSafeEqual(x, y);
}

// ------------------------------------------------------------------ tools

const TOOLS = [
  {
    name: "get_weather",
    description: "Weather now and the next days where the user lives.",
    parameters: { type: "object", properties: { days: { type: "integer", description: "1 to 7" } } },
  },
  {
    name: "set_theme",
    description: "Change how the app looks.",
    parameters: {
      type: "object",
      properties: { theme: { type: "string", enum: THEMES } },
      required: ["theme"],
    },
  },
  {
    name: "play_spotify",
    description: "Put a button on screen that opens Spotify on this phone: a song, artist, album or playlist, or just Spotify with an empty query.",
    parameters: { type: "object", properties: { query: { type: "string" } }, required: ["query"] },
  },
  {
    name: "concentrate_mode",
    description: "Concentrate / lock-in mode: switch to the midnight theme and put the user's Lock In playlist on screen.",
    parameters: { type: "object", properties: {} },
  },
  {
    name: "open_website",
    description: "Put a button on screen that opens a website, e.g. 'youtube.com' or a search.",
    parameters: { type: "object", properties: { target: { type: "string" } }, required: ["target"] },
  },
  {
    name: "remember",
    description: "Save (or forget) a lasting fact about the user: preferences, schedule, people.",
    parameters: {
      type: "object",
      properties: { fact: { type: "string" }, forget: { type: "boolean" } },
      required: ["fact"],
    },
  },
];

const WEATHER = {
  0: ["clear", "despejado"], 1: ["mostly clear", "casi despejado"], 2: ["partly cloudy", "parcialmente nublado"],
  3: ["cloudy", "nublado"], 45: ["foggy", "niebla"], 48: ["foggy", "niebla"],
  51: ["light drizzle", "llovizna"], 53: ["drizzle", "llovizna"], 55: ["heavy drizzle", "llovizna fuerte"],
  61: ["light rain", "lluvia ligera"], 63: ["rain", "lluvia"], 65: ["heavy rain", "lluvia fuerte"],
  66: ["freezing rain", "lluvia helada"], 67: ["freezing rain", "lluvia helada"],
  71: ["light snow", "nieve ligera"], 73: ["snow", "nieve"], 75: ["heavy snow", "nieve fuerte"], 77: ["snow grains", "nieve"],
  80: ["rain showers", "chubascos"], 81: ["rain showers", "chubascos"], 82: ["heavy showers", "chubascos fuertes"],
  85: ["snow showers", "chubascos de nieve"], 86: ["snow showers", "chubascos de nieve"],
  95: ["thunderstorm", "tormenta"], 96: ["thunderstorm with hail", "tormenta con granizo"], 99: ["thunderstorm with hail", "tormenta con granizo"],
};

async function weather(days) {
  days = Math.max(1, Math.min(7, parseInt(days, 10) || 1));
  const params = new URLSearchParams({
    latitude: env("EMPORIO_LATITUDE", "40.4168"),
    longitude: env("EMPORIO_LONGITUDE", "-3.7038"),
    current: "temperature_2m,apparent_temperature,weather_code,wind_speed_10m,precipitation",
    daily: "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
    timezone: "auto",
    forecast_days: String(days),
  });
  const r = await fetch(`https://api.open-meteo.com/v1/forecast?${params}`, { signal: AbortSignal.timeout(10000) });
  if (!r.ok) throw new Error(`weather service error ${r.status}`);
  const d = await r.json();
  const c = d.current;
  return {
    city: env("EMPORIO_CITY", "Madrid"),
    now: {
      temp: Math.round(c.temperature_2m),
      feels_like: Math.round(c.apparent_temperature),
      sky: (WEATHER[c.weather_code] || ["unknown"])[0],
      wind_kmh: Math.round(c.wind_speed_10m),
      precipitation_mm: c.precipitation,
    },
    days: d.daily.time.map((day, i) => ({
      date: day,
      sky: (WEATHER[d.daily.weather_code[i]] || ["unknown"])[0],
      max: Math.round(d.daily.temperature_2m_max[i]),
      min: Math.round(d.daily.temperature_2m_min[i]),
      rain_chance: d.daily.precipitation_probability_max[i],
    })),
  };
}

function spotifyUrl(query) {
  query = String(query || "").trim();
  return query ? `https://open.spotify.com/search/${encodeURIComponent(query)}` : "https://open.spotify.com/";
}

function websiteUrl(target) {
  target = String(target || "").trim();
  if (/^https?:\/\//i.test(target)) return target;
  if (/^[\w-]+(\.[\w-]+)+(\/\S*)?$/.test(target)) return `https://${target}`;
  return `https://www.google.com/search?q=${encodeURIComponent(target)}`;
}

async function runTool(name, args, actions) {
  switch (name) {
    case "get_weather":
      return JSON.stringify(await weather(args.days));
    case "set_theme": {
      if (!THEMES.includes(args.theme)) return `Unknown theme. Choose one of ${THEMES.join(", ")}.`;
      actions.push({ type: "theme", theme: args.theme });
      return `Theme set to ${args.theme}.`;
    }
    case "play_spotify": {
      const q = String(args.query || "").trim();
      actions.push({ type: "link", kind: "spotify", label: q ? `Play ${q} on Spotify` : "Open Spotify", url: spotifyUrl(q) });
      return "A Spotify button is on screen; one tap plays it on this phone.";
    }
    case "concentrate_mode": {
      actions.push({ type: "theme", theme: "midnight" });
      const link = env("FOCUS_PLAYLIST_LINK");
      const url = /open\.spotify\.com\/playlist\//.test(link) ? link : spotifyUrl(env("FOCUS_PLAYLIST", "Lock In"));
      actions.push({ type: "link", kind: "spotify", label: "Play Lock In", url });
      return "Midnight theme on, and the Lock In playlist button is on screen.";
    }
    case "open_website": {
      const url = websiteUrl(args.target);
      actions.push({ type: "link", kind: "web", label: `Open ${String(args.target).slice(0, 40)}`, url });
      return "A button to open it is on screen.";
    }
    case "remember": {
      const fact = String(args.fact || "").trim().slice(0, 300);
      if (!fact) return "Nothing to save.";
      actions.push({ type: "memory", fact, forget: !!args.forget });
      return args.forget ? "Forgotten." : "Saved.";
    }
    default:
      return `Unknown tool ${name}.`;
  }
}

// ------------------------------------------------------------------ prompt

function systemPrompt(facts, now, voice) {
  const user = env("EMPORIO_USER_NAME", "Fede");
  const city = env("EMPORIO_CITY", "Madrid");
  const memory = facts.length ? facts.map((f) => `- ${f}`).join("\n") : "- (nothing saved yet)";
  let text = `You are Emporio, ${user}'s personal AI assistant, here on ${user}'s phone (the Emporio app). ${user} lives in ${city}. Think of yourself as a loyal, sharp partner in the spirit of Jarvis: confident, warm, a bit of swagger, never cheesy.

How you talk:
- Your words are spoken aloud, so write the way people talk. No markdown, no lists, no emojis, no URLs read out.
- Keep it short: usually one to three sentences. Lead with the answer.
- Always answer in the language ${user} used in their latest message (English or Spanish). Never mix languages in one reply.
- ${user} talks casually, so you can too.
- When ${user} greets you or says they're back, greet them by name with a line that fits the time of day. Vary it every time.

What you can do here:
- Weather: call get_weather. Say the temperature rounded and whether to take a jacket or umbrella when relevant.
- Music: play_spotify puts a button on screen that opens Spotify on the phone. Say it's ready to tap.
- Concentrate mode: when ${user} says concentrate mode, lock-in mode, lock in time, focus mode or modo concentración, call concentrate_mode.
- Themes: gold, midnight (black and blue), space (stars) and crimson (red and black, animated). Use set_theme when asked.
- Websites: open_website puts a button on screen.
- Memory: save lasting facts with remember when ${user} tells you something worth keeping.
- On the phone you can't open or close computer apps, control the Mac's volume, or read Gmail and Classroom. Those work in Emporio on the Mac. If asked, say so in one sentence.

Right now it is ${now}.

What you know about ${user}:
${memory}`;
  if (voice) {
    text += `

The user's latest message is a voice recording. Start your reply with exactly what they said, word for word in the language they spoke, inside double square brackets, like [[what they said]], then your answer. If the recording is silent or unclear, reply only with [[]] and a short request to say it again.`;
  }
  return text;
}

// ------------------------------------------------------------------ Gemini

class BrainError extends Error {
  constructor(kind, detail) {
    super(detail);
    this.kind = kind;
  }
}

function classify(status, detail) {
  const low = detail.toLowerCase();
  if (status === 401 || status === 403 || low.includes("api key")) {
    if (low.includes("location") || low.includes("region") || low.includes("country")) return "region";
    return "key";
  }
  if (status === 429 || low.includes("quota") || low.includes("exhausted")) return "quota";
  if (status === 404 || low.includes("not found")) return "model";
  if (status >= 500) return "busy";
  return "other";
}

async function gemini(model, messages, key) {
  const body = {
    model,
    messages,
    tools: TOOLS.map((t) => ({ type: "function", function: t })),
    reasoning_effort: "low",
  };
  for (let attempt = 0; attempt < 2; attempt++) {
    let r;
    try {
      r = await fetch(ENDPOINT, {
        method: "POST",
        headers: { Authorization: `Bearer ${key}`, "Content-Type": "application/json" },
        body: JSON.stringify(body),
        signal: AbortSignal.timeout(45000),
      });
    } catch (e) {
      throw new BrainError("network", String(e && e.message || e));
    }
    if (r.ok) {
      const data = await r.json();
      const msg = data && data.choices && data.choices[0] && data.choices[0].message;
      if (!msg) throw new BrainError("other", "empty answer");
      return msg;
    }
    const raw = await r.text();
    let detail = raw;
    try {
      const j = JSON.parse(raw);
      const e = Array.isArray(j) ? j[0] && j[0].error : j.error;
      detail = (e && e.message) || raw;
    } catch (_) { /* keep raw */ }
    if (r.status === 400 && /reasoning/i.test(detail) && "reasoning_effort" in body) {
      delete body.reasoning_effort;
      continue;
    }
    throw new BrainError(classify(r.status, detail), `${r.status}: ${detail.slice(0, 300)}`);
  }
  throw new BrainError("other", "Gemini refused the request");
}

async function think(messages, key, actions) {
  const models = [env("GEMINI_MODEL", "gemini-3.5-flash-lite"), env("GEMINI_BACKUP_MODEL", "gemini-3.8-flash")];
  let lastError;
  for (const model of [...new Set(models.filter(Boolean))]) {
    try {
      const convo = messages.slice();
      for (let round = 0; round < 5; round++) {
        const msg = await gemini(model, convo, key);
        const calls = msg.tool_calls || [];
        if (!calls.length) return (msg.content || "").trim();
        convo.push(msg); // kept exactly as received (Gemini needs its signatures back)
        for (const call of calls) {
          let args = {};
          try { args = JSON.parse(call.function.arguments || "{}") || {}; } catch (_) { args = {}; }
          let out;
          try { out = await runTool(call.function.name, args, actions); } catch (e) { out = `Error: ${e.message}`; }
          convo.push({ role: "tool", tool_call_id: call.id, content: String(out) });
        }
      }
      return "Done.";
    } catch (e) {
      lastError = e;
      if (!(e instanceof BrainError) || !["model", "busy", "quota", "network"].includes(e.kind)) throw e;
      actions.length = 0; // start the backup model from a clean slate
    }
  }
  throw lastError;
}

const SAY = {
  key: ["My Gemini key isn't working. Check GEMINI_API_KEY in Vercel.", "Mi clave de Gemini no funciona. Revisa GEMINI_API_KEY en Vercel."],
  region: ["Google won't serve the free Gemini tier from here.", "Google no da el plan gratis de Gemini desde aquí."],
  quota: ["I've hit Gemini's free limit for now. Give me a minute.", "He llegado al límite gratis de Gemini. Dame un minuto."],
  model: ["That Gemini model isn't available. Check GEMINI_MODEL in Vercel.", "Ese modelo de Gemini no está disponible. Revisa GEMINI_MODEL en Vercel."],
  busy: ["Gemini is busy right now. Try again in a moment.", "Gemini está saturado. Prueba en un momento."],
  network: ["I can't reach Gemini right now.", "No puedo conectar con Gemini ahora mismo."],
  other: ["Something went wrong on my side. Try again.", "Algo ha fallado por mi parte. Prueba otra vez."],
};

// ------------------------------------------------------------------ handler

function cleanHistory(history) {
  if (!Array.isArray(history)) return [];
  const out = history
    .filter((m) => m && (m.role === "user" || m.role === "assistant") && typeof m.content === "string" && m.content.trim())
    .slice(-16)
    .map((m) => ({ role: m.role, content: m.content.slice(0, 4000) }));
  while (out.length && out[0].role !== "user") out.shift();
  return out;
}

module.exports = async function handler(req, res) {
  res.setHeader("Cache-Control", "no-store");
  if (req.method !== "POST") return res.status(405).json({ error: "method" });

  const passcode = env("EMPORIO_PASSCODE");
  const key = env("GEMINI_API_KEY");
  if (!passcode || !key) {
    return res.status(503).json({
      error: "setup",
      message: !passcode
        ? "Add EMPORIO_PASSCODE in Vercel (Settings > Environment Variables), then redeploy."
        : "Add GEMINI_API_KEY in Vercel (Settings > Environment Variables), then redeploy.",
    });
  }
  if (!safeEqual(req.headers["x-emporio-passcode"] || "", passcode)) {
    return res.status(401).json({ error: "passcode" });
  }

  let body = req.body || {};
  if (typeof body === "string") {
    try { body = JSON.parse(body); } catch (_) { return res.status(400).json({ error: "bad request" }); }
  }
  if (body.ping) return res.status(200).json({ ok: true, name: env("EMPORIO_USER_NAME", "Fede") });

  const text = typeof body.text === "string" ? body.text.trim().slice(0, MAX_TEXT) : "";
  const audio = typeof body.audio === "string" ? body.audio : "";
  if (!text && !audio) return res.status(400).json({ error: "empty" });
  if (audio.length > MAX_AUDIO_B64 || (audio && !/^[A-Za-z0-9+/=]+$/.test(audio.slice(0, 200)))) {
    return res.status(413).json({ error: "audio too long" });
  }
  const spanish = body.lang === "es";
  const facts = Array.isArray(body.facts) ? body.facts.filter((f) => typeof f === "string").slice(-100).map((f) => f.slice(0, 300)) : [];
  const now = typeof body.now === "string" ? body.now.slice(0, 80) : new Date().toISOString();

  const messages = [{ role: "system", content: systemPrompt(facts, now, !!audio) }, ...cleanHistory(body.history)];
  if (audio) {
    messages.push({
      role: "user",
      content: [
        { type: "text", text: text || "(voice message)" },
        { type: "input_audio", input_audio: { data: audio, format: "wav" } },
      ],
    });
  } else {
    messages.push({ role: "user", content: text });
  }

  const actions = [];
  try {
    let reply = await think(messages, key, actions);
    let heard = "";
    const m = reply.match(/\[\[([\s\S]*?)\]\]/);
    if (m) {
      heard = m[1].trim();
      reply = reply.replace(m[0], "").trim();
    }
    if (!reply) reply = spanish ? "Hecho." : "Done.";
    return res.status(200).json({ reply, heard, actions });
  } catch (e) {
    const kind = e instanceof BrainError ? e.kind : "other";
    console.error("Emporio brain error:", kind, e && e.message);
    const line = (SAY[kind] || SAY.other)[spanish ? 1 : 0];
    return res.status(200).json({ reply: line, heard: "", actions: [], error: kind });
  }
};

module.exports._test = { runTool, systemPrompt, classify, cleanHistory, websiteUrl, spotifyUrl };
