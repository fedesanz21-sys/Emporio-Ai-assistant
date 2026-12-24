"""The free Gemini / Groq brain, with the internet faked."""

from __future__ import annotations

import json

import pytest

from emporio import brain as brain_mod
from emporio import free_brain as fb
from emporio.config import settings


class FakeResp:
    def __init__(self, status, data):
        self.status_code = status
        self._data = data
        self.text = json.dumps(data)

    @property
    def ok(self):
        return 200 <= self.status_code < 300

    def json(self):
        return self._data

    def close(self):
        pass


def answer(content=None, tool_calls=None, **extra):
    msg = {"role": "assistant", "content": content}
    if tool_calls:
        msg["tool_calls"] = tool_calls
    msg.update(extra)
    return FakeResp(200, {"choices": [{"message": msg, "finish_reason": "stop"}]})


def call(name, args, cid="c1", **extra):
    c = {"id": cid, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}
    c.update(extra)
    return c


@pytest.fixture
def keys(monkeypatch):
    monkeypatch.setattr(settings, "gemini_api_key", "g-key")
    monkeypatch.setattr(settings, "groq_api_key", "")
    monkeypatch.setattr(settings, "brain_provider", "auto")
    monkeypatch.setattr(fb.time, "sleep", lambda s: None)


def make(monkeypatch, responses, provider=None):
    b = fb.FreeBrain(provider=provider)
    sent = []

    def post(url, headers=None, json=None, timeout=None, stream=False):
        sent.append({"url": url, "headers": headers, "body": json})
        r = responses.pop(0)
        return r(json) if callable(r) else r

    monkeypatch.setattr(b.session, "post", post)
    return b, sent


def test_tool_loop_and_signature_kept(keys, monkeypatch):
    ran = []
    monkeypatch.setattr(fb, "run_tool", lambda n, a: ran.append((n, a)) or "Sunny, 20 degrees.")
    sig = {"google": {"thought_signature": "abc"}}
    b, sent = make(monkeypatch, [
        answer(None, [call("get_weather", {"days": 1}, extra_content=sig)]),
        answer("Sunny and 20."),
    ])
    assert b.respond("what's the weather", "en") == "Sunny and 20."
    assert ran == [("get_weather", {"days": 1})]
    assert sent[0]["url"] == fb.GEMINI_URL
    assert sent[0]["headers"]["Authorization"] == "Bearer g-key"
    assert sent[0]["body"]["model"] == settings.gemini_model
    assert sent[0]["body"]["reasoning_effort"] == "minimal"  # least thinking: fastest
    second = sent[1]["body"]["messages"]
    assert second[0]["role"] == "system"
    assert second[2]["tool_calls"][0]["extra_content"] == sig  # Gemini's signature went back
    assert second[3] == {"role": "tool", "tool_call_id": "c1", "name": "get_weather", "content": "Sunny, 20 degrees."}
    assert "spoken in English" in second[1]["content"]


def test_tools_are_openai_style_without_claude_bits():
    tools = fb.openai_tools()
    assert len(tools) == len(brain_mod.TOOLS)
    text = json.dumps(tools)
    assert "additionalProperties" not in text and '"strict"' not in text
    assert tools[0]["type"] == "function" and "parameters" in tools[0]["function"]


def test_missing_args_get_defaults():
    out = fb.fill_defaults("add_investment", {"asset": "BTC"})
    assert out == {"asset": "BTC", "held": False, "quantity": 0, "avg_price": 0}
    assert "kind" not in fb.fill_defaults("play_spotify", {"query": "x"})  # enums left to the tool


def test_busy_model_falls_back_to_backup(keys, monkeypatch):
    b, sent = make(monkeypatch, [
        FakeResp(429, [{"error": {"code": 429, "message": "Resource exhausted"}}]),
        answer("Hey Fede."),
    ])
    assert b.respond("hey") == "Hey Fede."
    assert [s["body"]["model"] for s in sent] == [settings.gemini_model, settings.gemini_backup_model]


def test_falls_back_to_groq_when_gemini_is_out(keys, monkeypatch):
    monkeypatch.setattr(settings, "groq_api_key", "q-key")
    over = FakeResp(429, {"error": {"message": "quota"}})
    b, sent = make(monkeypatch, [over, over, answer("Groq here.", reasoning="hidden thoughts")])
    assert b.respond("yo") == "Groq here."
    assert sent[2]["url"] == fb.GROQ_URL and sent[2]["body"]["model"] == settings.groq_model


def test_groq_gets_only_standard_fields(keys, monkeypatch):
    msg = {"role": "assistant", "content": None, "extra_content": {"x": 1},
           "tool_calls": [{"id": "a", "type": "function", "function": {}, "extra_content": {"y": 2}}]}
    out = fb._for_provider(msg, "groq")
    assert "extra_content" not in out and "extra_content" not in out["tool_calls"][0]
    assert fb._for_provider({"role": "tool", "name": "x", "tool_call_id": "a", "content": ""}, "groq") == \
        {"role": "tool", "tool_call_id": "a", "content": ""}
    assert fb._for_provider(msg, "gemini") is msg


def test_all_over_limit_says_so(keys, monkeypatch):
    over = FakeResp(429, {"error": {"message": "quota"}})
    b, sent = make(monkeypatch, [over] * 4)
    assert "free limit" in b.respond("hey")
    assert len(sent) == 4  # both models, then one more try after a short wait
    assert b.messages == []


def test_bad_key_message(keys, monkeypatch):
    bad = FakeResp(400, [{"error": {"code": 400, "message": "API key not valid. Please pass a valid API key.", "status": "INVALID_ARGUMENT"}}])
    b, _ = make(monkeypatch, [bad, bad])
    assert "key isn't working" in b.respond("hey")


def test_region_message(keys, monkeypatch):
    r = FakeResp(400, [{"error": {"message": "User location is not supported for the API use.", "status": "FAILED_PRECONDITION"}}])
    b, _ = make(monkeypatch, [r, r])
    assert "Groq" in b.respond("hey")


def test_reasoning_field_refused_is_dropped(keys, monkeypatch):
    def check(body):
        if "reasoning_effort" in body:
            return FakeResp(400, {"error": {"message": "reasoning_effort is not supported"}})
        return answer("ok")

    b, sent = make(monkeypatch, [check, check, check, check])
    assert b.respond("hi") == "ok"
    assert [x["body"].get("reasoning_effort") for x in sent] == ["minimal", "low", None]
    b.respond("again")
    assert "reasoning_effort" not in sent[3]["body"]  # remembered


def test_minimal_refused_falls_back_to_low(keys, monkeypatch):
    def check(body):
        if body.get("reasoning_effort") == "minimal":
            return FakeResp(400, {"error": {"message": "reasoning_effort minimal is not supported"}})
        return answer("ok")

    b, sent = make(monkeypatch, [check, check, check])
    assert b.respond("hi") == "ok"
    b.respond("again")
    assert [x["body"].get("reasoning_effort") for x in sent] == ["minimal", "low", "low"]


def test_think_tags_removed(keys, monkeypatch):
    b, _ = make(monkeypatch, [answer("<think>hmm</think>It's 9 degrees.")])
    assert b.respond("weather?") == "It's 9 degrees."


def test_bad_json_arguments_reported_to_model(keys, monkeypatch):
    bad_call = {"id": "z", "type": "function", "function": {"name": "set_theme", "arguments": "{oops"}}
    b, sent = make(monkeypatch, [answer(None, [bad_call]), answer("Sorry, done now.")])
    assert b.respond("space") == "Sorry, done now."
    assert sent[1]["body"]["messages"][-1]["content"].startswith("ERROR")


def test_window_starts_at_user_turn(keys, monkeypatch):
    b, _ = make(monkeypatch, [])
    for i in range(10):
        b.messages += [
            {"role": "user", "content": f"q{i}"},
            {"role": "assistant", "content": None, "tool_calls": [{"id": str(i)}]},
            {"role": "tool", "tool_call_id": str(i), "content": "r"},
        ]
    w = b._window()
    assert len(w) <= fb._WINDOW and w[0]["role"] == "user" and isinstance(w[0]["content"], str)


def test_make_brain_picks_provider(monkeypatch):
    monkeypatch.setattr(settings, "brain_provider", "auto")
    monkeypatch.setattr(settings, "gemini_api_key", "g")
    monkeypatch.setattr(settings, "groq_api_key", "")
    assert settings.active_brain == "gemini"
    assert isinstance(brain_mod.make_brain(), fb.FreeBrain)
    monkeypatch.setattr(settings, "gemini_api_key", "")
    monkeypatch.setattr(settings, "groq_api_key", "q")
    assert settings.active_brain == "groq"
    monkeypatch.setattr(settings, "groq_api_key", "")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    assert settings.active_brain == ""
    with pytest.raises(RuntimeError):
        brain_mod.make_brain()
    monkeypatch.setenv("ANTHROPIC_API_KEY", "a")
    monkeypatch.setattr(settings, "brain_provider", "claude")
    assert isinstance(brain_mod.make_brain(), brain_mod.Brain)
    monkeypatch.setattr(settings, "brain_provider", "gemini")
    assert settings.active_brain == ""  # chosen, but no key


def test_simple_action_skips_second_call(keys, monkeypatch):
    monkeypatch.setattr(fb, "run_tool", lambda n, a: "Opened Spotify.")
    b, sent = make(monkeypatch, [answer(None, [call("open_app", {"name": "Spotify"})])])
    assert b.respond("open spotify", "en") == "Opened Spotify."
    assert len(sent) == 1  # no second trip to the AI
    assert b.messages[-1] == {"role": "assistant", "content": "Opened Spotify."}


def test_simple_action_in_spanish(keys, monkeypatch):
    monkeypatch.setattr(fb, "run_tool", lambda n, a: "Done: next on Spotify.")
    b, sent = make(monkeypatch, [answer(None, [call("media_control", {"action": "next", "steps": 1})])])
    assert b.respond("pasa de canción", "es") == "Siguiente."


def test_failed_action_still_asks_the_ai(keys, monkeypatch):
    monkeypatch.setattr(fb, "run_tool", lambda n, a: "I couldn't find an app called 'Fortnite' on this Mac.")
    b, sent = make(monkeypatch, [answer(None, [call("open_app", {"name": "Fortnite"})]),
                                 answer("You don't have Fortnite installed.")])
    assert b.respond("open fortnite") == "You don't have Fortnite installed."
    assert len(sent) == 2


def test_recording_goes_to_gemini_only_for_this_turn(keys, monkeypatch):
    import base64

    import numpy as np

    b, sent = make(monkeypatch, [answer("Hey Fede."), answer("Sure.")])
    audio = np.zeros(16000, dtype="float32")
    b.respond("yo imperio im back", "en", audio)
    user = sent[0]["body"]["messages"][1]
    assert user["content"][1]["type"] == "text" and "yo imperio im back" in user["content"][1]["text"]
    part = user["content"][0]
    assert part["type"] == "input_audio" and part["input_audio"]["format"] == "wav"
    assert base64.b64decode(part["input_audio"]["data"])[:4] == b"RIFF"
    b.respond("thanks")
    second = sent[1]["body"]["messages"]
    assert all(isinstance(m.get("content"), (str, type(None))) for m in second[1:])  # audio dropped
    assert not any(k.startswith("_") for m in second for k in m)


def test_refused_recording_falls_back_to_text(keys, monkeypatch):
    import numpy as np

    def check(body):
        if isinstance(body["messages"][-1]["content"], list):
            return FakeResp(400, {"error": {"message": "audio not supported"}})
        return answer("ok")

    b, sent = make(monkeypatch, [check, check, check])
    assert b.respond("hi", "en", np.zeros(800, dtype="float32")) == "ok"
    assert b._no_audio
    b.respond("again", "en", np.zeros(800, dtype="float32"))
    assert isinstance(sent[-1]["body"]["messages"][-1]["content"], str)


def test_groq_never_gets_audio(keys, monkeypatch):
    import numpy as np

    monkeypatch.setattr(settings, "gemini_api_key", "")
    monkeypatch.setattr(settings, "groq_api_key", "q")
    b, sent = make(monkeypatch, [answer("yo")], provider="groq")
    b.respond("hey", "en", np.zeros(800, dtype="float32"))
    assert isinstance(sent[0]["body"]["messages"][-1]["content"], str)


def test_note_records_instant_command(keys, monkeypatch):
    b, sent = make(monkeypatch, [answer("You said next.")])
    b.note("next song", "Next one.")
    b.respond("what did I just ask?")
    roles = [m["role"] for m in sent[0]["body"]["messages"]]
    assert roles == ["system", "user", "assistant", "user"]


# ------------------------------------------------------------- streaming

class StreamResp(FakeResp):
    def __init__(self, chunks):
        super().__init__(200, {})
        self.lines = [b"data: " + json.dumps(c).encode() for c in chunks] + [b"", b"data: [DONE]"]

    def iter_lines(self):
        yield from self.lines


def delta(**d):
    return {"choices": [{"index": 0, "delta": d}]}


def test_streamed_text_arrives_piece_by_piece(keys, monkeypatch):
    got = []
    b, sent = make(monkeypatch, [StreamResp([delta(content="Yo Fede, "), delta(content="qué tal? "),
                                             delta(content="Hace sol.")])])
    reply = b.respond("hola", "es", on_text=got.append)
    assert got == ["Yo Fede, ", "qué tal? ", "Hace sol."]
    assert reply == "Yo Fede, qué tal? Hace sol."
    assert sent[0]["body"]["stream"] is True


def test_streamed_tool_call_with_signature(keys, monkeypatch):
    ran = []
    monkeypatch.setattr(fb, "run_tool", lambda n, a: ran.append((n, a)) or "Sunny.")
    sig = {"google": {"thought_signature": "sig"}}
    b, sent = make(monkeypatch, [
        StreamResp([delta(tool_calls=[{"index": 0, "id": "t1", "type": "function",
                                        "function": {"name": "get_weather", "arguments": '{"da'},
                                        "extra_content": sig}]),
                    delta(tool_calls=[{"index": 0, "function": {"arguments": 'ys": 2}'}}])]),
        StreamResp([delta(content="Sunny tomorrow.")]),
    ])
    assert b.respond("weather?", "en", on_text=lambda t: None) == "Sunny tomorrow."
    assert ran == [("get_weather", {"days": 2})]
    call0 = sent[1]["body"]["messages"][2]["tool_calls"][0]
    assert call0["extra_content"] == sig and call0["id"] == "t1"
    assert json.loads(call0["function"]["arguments"]) == {"days": 2}


def test_stream_error_before_text_tries_next_model(keys, monkeypatch):
    bad = StreamResp([{"error": {"message": "overloaded"}}])
    b, sent = make(monkeypatch, [bad, StreamResp([delta(content="Backup here.")])])
    assert b.respond("hey", on_text=lambda t: None) == "Backup here."
    assert sent[1]["body"]["model"] == settings.gemini_backup_model


def test_non_streaming_when_no_listener(keys, monkeypatch):
    b, sent = make(monkeypatch, [answer("plain")])
    assert b.respond("hey") == "plain"
    assert "stream" not in sent[0]["body"]


def test_warm_opens_the_connection_once(keys, monkeypatch):
    import threading as th

    b = fb.FreeBrain()
    calls = []
    done = th.Event()

    class R:
        def close(self):
            done.set()

    def get(url, params=None, headers=None, timeout=None):
        calls.append((url, headers))
        return R()

    monkeypatch.setattr(b.session, "get", get)
    b.warm()
    assert done.wait(2)
    b.warm()  # again right away: skipped
    assert len(calls) == 1
    assert calls[0][0].startswith("https://generativelanguage.googleapis.com/")
    assert calls[0][1] == {"x-goog-api-key": "g-key"}


# ------------------------------------------- a slow model doesn't keep you waiting

class SlowStream:
    """A streamed answer whose first word takes a while."""

    status_code, ok = 200, True

    def __init__(self, text, delay):
        self.said, self.delay = text, delay

    def iter_lines(self):
        import time

        time.sleep(self.delay)
        for word in self.said.split():
            yield ("data: " + json.dumps({"choices": [{"delta": {"content": word + " "}}]})).encode()
        yield b"data: [DONE]"

    def close(self):
        pass


def _racing(monkeypatch, delays):
    from emporio import free_brain as fb

    monkeypatch.setattr(settings, "gemini_api_key", "g")
    monkeypatch.setattr(settings, "gemini_model", "main")
    monkeypatch.setattr(settings, "gemini_backup_model", "backup")
    monkeypatch.setattr(settings, "groq_api_key", "")
    monkeypatch.setattr(fb, "_SECOND_OPINION_S", 0.1)
    b = fb.FreeBrain(provider="gemini")
    asked = []

    def post(route):
        asked.append(route.model)
        return SlowStream(f"From {route.model}.", delays[route.model])

    monkeypatch.setattr(b, "_post", post)
    return b, asked


def test_quick_answer_asks_one_model(monkeypatch):
    b, asked = _racing(monkeypatch, {"main": 0, "backup": 0})
    said = []
    assert b.respond("hi", on_text=said.append) == "From main." and asked == ["main"]
    assert "".join(said).split() == ["From", "main."]


def test_slow_model_is_overtaken(monkeypatch):
    b, asked = _racing(monkeypatch, {"main": 0.8, "backup": 0})
    said = []
    assert b.respond("hi", on_text=said.append) == "From backup." and asked == ["main", "backup"]
    import time

    time.sleep(1)  # the slow one finishes too late: nothing of it is said
    assert "".join(said).split() == ["From", "backup."]


def test_interrupted_answer_is_dropped(monkeypatch):
    import time

    b, _ = _racing(monkeypatch, {"main": 0.5, "backup": 0.5})
    said, started = [], time.time()
    out = b.respond("tell me a story", on_text=said.append, cancelled=lambda: time.time() - started > 0.15)
    assert out == "" and said == [] and time.time() - started < 0.4
    assert b.messages[-1]["content"] == "(interrupted)"
