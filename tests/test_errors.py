"""Emporio says the real reason when Claude fails."""

from __future__ import annotations

import anthropic
import httpx
import pytest

from emporio import brain


def _err(cls, status, message):
    req = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    resp = httpx.Response(status, request=req, json={"error": {"message": message}})
    return cls(message, response=resp, body={"error": {"message": message}})


@pytest.fixture
def b(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    return brain.Brain()


def test_no_credit(b):
    e = _err(anthropic.BadRequestError, 400,
             "Your credit balance is too low to access the Anthropic API. Please go to Plans & Billing to upgrade or purchase credits.")
    assert "out of credit" in b._error_line(e)


def test_bad_model(b):
    e = _err(anthropic.NotFoundError, 404, "model: claude-x")
    assert "isn't available" in b._error_line(e)


def test_overloaded(b):
    e = _err(anthropic.InternalServerError, 529, "Overloaded")
    assert "overloaded" in b._error_line(e)


def test_other_error_is_specific(b):
    e = _err(anthropic.UnprocessableEntityError, 422, "something odd")
    assert b._error_line(e) == "Claude returned an error: something odd"


def test_bad_key(b):
    e = _err(anthropic.AuthenticationError, 401, "invalid x-api-key")
    assert "key isn't working" in b._error_line(e)


def test_falls_back_to_plain_request(b, monkeypatch):
    calls = []

    def fallback():
        calls.append("beta")
        raise _err(anthropic.BadRequestError, 400, "fallbacks: unknown field")

    def plain():
        calls.append("plain")
        return "response"

    monkeypatch.setattr(b, "_fallback_request", fallback)
    monkeypatch.setattr(b, "_plain_request", plain)
    assert b._request() == "response"
    assert b._request() == "response"
    assert calls == ["beta", "plain", "plain"]  # remembered after the first rejection


def test_credit_error_is_not_retried(b, monkeypatch):
    def fallback():
        raise _err(anthropic.BadRequestError, 400, "Your credit balance is too low")

    monkeypatch.setattr(b, "_fallback_request", fallback)
    monkeypatch.setattr(b, "_plain_request", lambda: pytest.fail("should not retry"))
    with pytest.raises(anthropic.BadRequestError):
        b._request()


def test_respond_speaks_credit_problem(b, monkeypatch):
    def fallback():
        raise _err(anthropic.BadRequestError, 400, "Your credit balance is too low")

    monkeypatch.setattr(b, "_fallback_request", fallback)
    assert "out of credit" in b.respond("hey")
    assert b.messages == []
