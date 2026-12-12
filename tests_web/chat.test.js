// Tests for the phone brain (api/chat.js), with Gemini and the weather faked.
// Run: node --test tests_web/
const test = require("node:test");
const assert = require("node:assert");

const handler = require("../api/chat.js");

function call(body, headers = {}, method = "POST") {
  return new Promise((resolve) => {
    const res = {
      code: 200, headers: {}, body: null,
      setHeader(k, v) { this.headers[k] = v; },
      status(c) { this.code = c; return this; },
      json(b) { this.body = b; resolve(this); return this; },
    };
    handler({ method, headers, body }, res);
  });
}

function fakeFetch(script) {
  const seen = [];
  global.fetch = async (url, opts) => {
    seen.push({ url: String(url), body: opts && opts.body ? JSON.parse(opts.body) : null });
    const step = script.shift();
    if (!step) throw new Error("unexpected fetch " + url);
    return {
      ok: step.status === 200, status: step.status,
      json: async () => step.json, text: async () => JSON.stringify(step.json),
    };
  };
  return seen;
}

const ok = (msg) => ({ status: 200, json: { choices: [{ message: msg }] } });
const H = { "x-emporio-passcode": "secret" };

test.beforeEach(() => {
  process.env.GEMINI_API_KEY = "g-key";
  process.env.EMPORIO_PASSCODE = "secret";
  delete process.env.FOCUS_PLAYLIST_LINK;
  delete process.env.GEMINI_MODEL;
});

test("refuses without setup, wrong passcode or GET", async () => {
  delete process.env.EMPORIO_PASSCODE;
  let r = await call({ text: "hi" }, H);
  assert.equal(r.code, 503); assert.match(r.body.message, /EMPORIO_PASSCODE/);
  process.env.EMPORIO_PASSCODE = "secret";
  delete process.env.GEMINI_API_KEY;
  r = await call({ text: "hi" }, H);
  assert.equal(r.code, 503); assert.match(r.body.message, /GEMINI_API_KEY/);
  process.env.GEMINI_API_KEY = "g";
  r = await call({ text: "hi" }, { "x-emporio-passcode": "nope" });
  assert.equal(r.code, 401);
  r = await call({}, H, "GET");
  assert.equal(r.code, 405);
});

test("ping checks the passcode and gives the name", async () => {
  const r = await call({ ping: true }, H);
  assert.equal(r.code, 200); assert.equal(r.body.ok, true); assert.equal(r.body.name, "Fede");
});

test("text chat: key stays on the server, reply comes back", async () => {
  const seen = fakeFetch([ok({ role: "assistant", content: "Yo Fede, what's good?" })]);
  const r = await call({ text: "yo emporio", history: [{ role: "assistant", content: "old" }, { role: "user", content: "hey" }, { role: "assistant", content: "hi" }], facts: ["Plays football on Tuesdays"] }, H);
  assert.equal(r.body.reply, "Yo Fede, what's good?");
  const sent = seen[0].body;
  assert.equal(sent.model, "gemini-3.5-flash-lite");
  assert.equal(sent.messages[1].role, "user"); // history starts at a user turn
  assert.match(sent.messages[0].content, /Plays football on Tuesdays/);
  assert.equal(sent.messages.at(-1).content, "yo emporio");
  assert.ok(!JSON.stringify(r.body).includes("g-key"));
});

test("voice: audio goes to Gemini and the transcript is split out", async () => {
  const seen = fakeFetch([ok({ role: "assistant", content: "[[qué tiempo hace]] Hace sol, 18 grados." })]);
  const r = await call({ audio: "UklGRiQAAABXQVZF", lang: "es" }, H);
  assert.equal(r.body.heard, "qué tiempo hace");
  assert.equal(r.body.reply, "Hace sol, 18 grados.");
  const last = seen[0].body.messages.at(-1);
  assert.equal(last.content[1].type, "input_audio");
  assert.equal(last.content[1].input_audio.format, "wav");
  assert.match(seen[0].body.messages[0].content, /double square brackets/);
});

test("tools: weather runs on the server, signatures kept, actions returned", async () => {
  const call1 = { role: "assistant", content: null, tool_calls: [
    { id: "c1", type: "function", function: { name: "get_weather", arguments: "{\"days\":1}" }, extra_content: { google: { thought_signature: "sig" } } },
    { id: "c2", type: "function", function: { name: "set_theme", arguments: "{\"theme\":\"crimson\"}" } },
    { id: "c3", type: "function", function: { name: "play_spotify", arguments: "{\"query\":\"Blinding Lights\"}" } },
    { id: "c4", type: "function", function: { name: "remember", arguments: "{\"fact\":\"Likes The Weeknd\"}" } },
  ] };
  const meteo = { status: 200, json: { current: { temperature_2m: 17.6, apparent_temperature: 16, weather_code: 1, wind_speed_10m: 9, precipitation: 0 },
    daily: { time: ["2026-12-12"], weather_code: [3], temperature_2m_max: [19.2], temperature_2m_min: [8.1], precipitation_probability_max: [10] } } };
  const seen = fakeFetch([ok(call1), meteo, ok({ role: "assistant", content: "18 degrees and clear. Crimson's on, and your song is ready." })]);
  const r = await call({ text: "weather, crimson mode and play blinding lights" }, H);
  assert.match(r.body.reply, /18 degrees/);
  assert.deepEqual(r.body.actions.map((a) => a.type), ["theme", "link", "memory"]);
  assert.equal(r.body.actions[1].url, "https://open.spotify.com/search/Blinding%20Lights");
  assert.match(seen[1].url, /api\.open-meteo\.com/);
  const second = seen[2].body.messages;
  const echoed = second.find((m) => m.tool_calls);
  assert.equal(echoed.tool_calls[0].extra_content.google.thought_signature, "sig");
  const weatherOut = JSON.parse(second.find((m) => m.tool_call_id === "c1").content);
  assert.equal(weatherOut.now.temp, 18);
});

test("concentrate mode uses the playlist link when set", async () => {
  process.env.FOCUS_PLAYLIST_LINK = "https://open.spotify.com/playlist/37i9dQZF1DX8Uebhn9wzrS";
  fakeFetch([ok({ role: "assistant", content: null, tool_calls: [{ id: "x", type: "function", function: { name: "concentrate_mode", arguments: "{}" } }] }),
    ok({ role: "assistant", content: "Lock-in mode. Let's work." })]);
  const r = await call({ text: "lock in time" }, H);
  assert.deepEqual(r.body.actions[0], { type: "theme", theme: "midnight" });
  assert.equal(r.body.actions[1].url, process.env.FOCUS_PLAYLIST_LINK);
});

test("falls back to the backup model, and explains errors kindly", async () => {
  const seen = fakeFetch([{ status: 429, json: { error: { message: "Resource exhausted" } } }, ok({ role: "assistant", content: "Backup here." })]);
  let r = await call({ text: "hi" }, H);
  assert.equal(r.body.reply, "Backup here.");
  assert.equal(seen[1].body.model, "gemini-3.8-flash");
  fakeFetch([{ status: 400, json: { error: { message: "API key not valid. Please pass a valid API key." } } }]);
  r = await call({ text: "hola qué tal", lang: "es" }, H);
  assert.equal(r.body.error, "key");
  assert.match(r.body.reply, /GEMINI_API_KEY/);
  assert.ok(!r.body.reply.includes("g-key"));
});

test("reasoning setting is dropped if the model refuses it", async () => {
  const seen = fakeFetch([{ status: 400, json: { error: { message: "reasoning_effort is not supported" } } }, ok({ role: "assistant", content: "ok" })]);
  const r = await call({ text: "hi" }, H);
  assert.equal(r.body.reply, "ok");
  assert.ok("reasoning_effort" in seen[0].body && !("reasoning_effort" in seen[1].body));
});

test("rejects oversized audio and empty requests", async () => {
  let r = await call({ audio: "A".repeat(3_000_001) }, H);
  assert.equal(r.code, 413);
  r = await call({ text: "   " }, H);
  assert.equal(r.code, 400);
});

test("website links", () => {
  const { websiteUrl } = handler._test;
  assert.equal(websiteUrl("youtube.com"), "https://youtube.com");
  assert.equal(websiteUrl("https://x.com/a"), "https://x.com/a");
  assert.match(websiteUrl("best pizza madrid"), /^https:\/\/www\.google\.com\/search\?q=best%20pizza%20madrid$/);
});
