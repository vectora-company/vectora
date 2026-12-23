from __future__ import annotations

import httpx
import pytest

from backend.core.types.contracts import JsonObject, JsonValue
from backend.models.decision.systemone.errors import SystemOneCapabilityError
from backend.models.decision.systemone.laya_local import LayaLocalAdapter
from backend.models.decision.systemone.settings import (
    SystemOneSettings,
    get_systemone_provider,
)
from backend.models.decision.systemone.types import (
    ChoiceAnswer,
    ChoiceQuestion,
    NoulAnswer,
    NoulQuestion,
    ScoreAnswer,
    ScoreQuestion,
    SystemOneRequest,
)
from tests.json_values import dig


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status_code", "body", "expected"),
    [
        (200, {"status": "ok", "model_ready": True}, "ready"),
        (200, {"status": "ok", "model_ready": False}, "not_ready"),
        (200, {"status": "loading", "model_ready": True}, "not_ready"),
        (200, {"status": "ok"}, "invalid_response"),
        (200, {"status": "ok", "model_ready": "true"}, "invalid_response"),
        (200, [], "invalid_response"),
        (401, {}, "unauthorized"),
        (403, {}, "unauthorized"),
        (500, {}, "unavailable"),
    ],
)
async def test_laya_health_probe(
    status_code: int, body: JsonValue, expected: str
) -> None:
    """O teste usa a credencial salva e exige que o modelo esteja pronto."""

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/health"
        assert request.headers["Authorization"] == "Bearer test-key"
        return httpx.Response(status_code, json=body)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        adapter = LayaLocalAdapter(
            "http://laya:8123", api_key="test-key", client=client
        )
        assert await adapter.probe_health() == expected


@pytest.mark.asyncio
async def test_laya_health_probe_network_failure() -> None:
    """Falhas de rede são reportadas sem expor dados da requisição."""

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("offline", request=request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        adapter = LayaLocalAdapter(client=client)
        assert await adapter.probe_health() == "unavailable"
        assert not await adapter.health()


def _request() -> SystemOneRequest:
    """Executa a operação request."""
    return SystemOneRequest(
        model="convaiinnovations/laya",
        state="A produção está indisponível e o cliente ameaça cancelar.",
        questions={
            "department": ChoiceQuestion(
                instructions="Escolha a fila.",
                options=["infra", "billing"],
                criteria={
                    "infra": "incidentes e indisponibilidade",
                    "billing": "cobrança",
                },
            ),
            "urgency": ScoreQuestion(
                criterion="Urgência do incidente",
                min_score=0,
                max_score=2,
                levels=["baixa", "média", "crítica"],
            ),
            "churn": NoulQuestion(criterion="O cliente ameaça cancelar?"),
        },
    )


@pytest.mark.asyncio
async def test_laya_serializes_typed_questions_and_normalizes_response() -> None:
    """Verifica o comportamento de laya serializes typed questions and normalizes response."""
    seen: JsonObject = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        """Executa a operação handler."""
        import json

        seen["payload"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "answers": {
                    "department": {
                        "choice": "infra",
                        "probabilities": {"infra": 0.9, "billing": 0.1},
                        "answer_confidence": 0.9,
                    },
                    "urgency": {"score": 2, "probabilities": [0.01, 0.04, 0.95]},
                    "churn": {"noul": 0.8, "answer_confidence": 0.8},
                },
                "usage": {"input_tokens": 12, "output_tokens": 3},
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        response = await LayaLocalAdapter(client=client).decide(_request())

    questions = dig(seen["payload"], "questions")
    assert dig(questions, "department", "criteria", "infra") == (
        "incidentes e indisponibilidade"
    )
    assert dig(questions, "urgency", "criteria") == ["baixa", "média", "crítica"]
    assert isinstance(response.answers["department"], ChoiceAnswer)
    assert response.answers["department"].selection == "infra"
    assert isinstance(response.answers["urgency"], ScoreAnswer)
    assert response.answers["urgency"].score == 2
    assert isinstance(response.answers["churn"], NoulAnswer)
    assert response.answers["churn"].probability == 0.8
    assert response.metadata.usage.prompt_tokens == 12
    assert response.metadata.usage.completion_tokens == 3


@pytest.mark.asyncio
async def test_laya_rejects_media() -> None:
    """Verifica o comportamento de laya rejects media."""
    request = _request()
    request.media_urls = ["file:///tmp/image.png"]
    with pytest.raises(SystemOneCapabilityError, match=r"não.*imagens|não aceita"):
        await LayaLocalAdapter().decide(request)


def test_laya_provider_factory() -> None:
    """Verifica o comportamento de laya provider factory."""
    provider = get_systemone_provider(
        SystemOneSettings(provider="laya-local", laya_base_url="http://laya:8000")
    )
    assert isinstance(provider, LayaLocalAdapter)
    assert provider.provider_id == "laya-local"


def test_laya_normalizes_normalized_score_without_levels() -> None:
    """Converte score normalizado do Laya para a escala configurada."""
    request = SystemOneRequest(
        model="convaiinnovations/laya",
        state="state",
        questions={
            "score": ScoreQuestion(
                criterion="score", min_score=1, max_score=5, levels=None
            )
        },
    )
    normalized = LayaLocalAdapter._normalize_response(
        {"answers": {"score": {"score": 0.5}}}, request
    )
    answers = normalized["answers"]
    assert isinstance(answers, dict)
    score = answers["score"]
    assert isinstance(score, dict)
    assert score["score"] == 3.0
