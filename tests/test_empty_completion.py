"""
Reponse vide d'un modele : jamais renvoyee a l'utilisateur.

Un modele qui raisonne peut epuiser `max_tokens` avant d'ecrire le moindre
caractere. L'agent doit alors reessayer avec plus de marge, puis ecarter le
modele — pas rendre une bulle vide.

Tests hors ligne : aucun appel reseau, aucun token consomme.
"""

import asyncio
from types import SimpleNamespace

import agent


class _Response:
    def __init__(self, content=None, tool_calls=None):
        self.choices = [
            SimpleNamespace(
                message=SimpleNamespace(content=content, tool_calls=tool_calls),
                finish_reason="length" if not content else "stop",
            )
        ]
        self.usage = SimpleNamespace(prompt_tokens=10, completion_tokens=10)


class _Completions:
    def __init__(self, responses):
        self._responses = list(responses)
        self.calls = []

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        return self._responses.pop(0)


class _Client:
    def __init__(self, responses):
        self.chat = SimpleNamespace(completions=_Completions(responses))


def _prepare(monkeypatch, budget=300):
    monkeypatch.setattr(agent, "completion_budget", lambda base, _model: base)
    monkeypatch.setattr(agent, "reasoning_kwargs", lambda _model: {})
    monkeypatch.setattr(agent, "_llm_log", lambda *args, **kwargs: None)
    monkeypatch.setattr(agent, "_get_max_tokens_tool", lambda: budget)


def _try(client):
    model_info = {"model": "eco", "timeout": 5.0, "provider": "go"}
    messages = [{"role": "user", "content": "salut"}]

    async def run():
        return await agent._try_model_async(
            model_info, messages, [], "test", client=client
        )

    return asyncio.run(run())


def test_empty_then_content_retries_with_more_room(monkeypatch):
    _prepare(monkeypatch, budget=300)
    client = _Client([_Response(content=""), _Response(content="Bonjour !")])

    assert _try(client) == "Bonjour !"
    calls = client.chat.completions.calls
    assert len(calls) == 2
    assert calls[0]["max_tokens"] == 300
    assert calls[1]["max_tokens"] == 600


def test_always_empty_drops_the_model(monkeypatch):
    _prepare(monkeypatch, budget=300)
    client = _Client([_Response(content=""), _Response(content="")])

    assert _try(client) is None
    assert len(client.chat.completions.calls) == 2


def test_valid_answer_does_not_retry(monkeypatch):
    _prepare(monkeypatch, budget=300)
    client = _Client([_Response(content="Voici la reponse.")])

    assert _try(client) == "Voici la reponse."
    assert len(client.chat.completions.calls) == 1


def test_empty_synthesis_is_a_failure(monkeypatch):
    _prepare(monkeypatch, budget=500)
    client = _Client([_Response(content="")])

    async def run():
        return await agent._synthesize_async(client, "eco", [], 5.0)

    assert asyncio.run(run()) is None
