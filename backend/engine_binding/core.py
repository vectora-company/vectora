"""Fronteira única com o binding Python da Engine.

O binding expõe dicionários JSON validados no Rust. Este módulo concentra
import, versões de contrato e construção de settings para que o restante do
backend nunca espalhe ``dict[str, Any]`` nem dependa de nomes não declarados.
"""

from __future__ import annotations

import importlib
from dataclasses import dataclass
from types import ModuleType

from pydantic import BaseModel, ConfigDict, Field

from backend.core.types.contracts import JsonObject

ENGINE_REVISION = "31d66eb"

EXPECTED_CONTRACTS: dict[str, int] = {
    "chat_contract_version": 1,
    "embedding_contract_version": 1,
    "rerank_contract_version": 1,
    "transcription_contract_version": 1,
    "image_generation_contract_version": 1,
    "run_contract_version": 1,
    "conversation_event_contract_version": 1,
    "conversation_store_contract_version": 1,
    "tool_contract_version": 1,
    "tool_dispatch_contract_version": 1,
    "tool_policy_contract_version": 1,
    "model_tool_loop_contract_version": 3,
    "tool_result_contract_version": 2,
    "evidence_gate_contract_version": 1,
    "host_identity_contract_version": 1,
}


class EngineBindingUnavailableError(RuntimeError):
    """Binding nativo ausente ou incompatível com o processo."""


class EngineContractError(RuntimeError):
    """Versão de contrato da Engine diverge da esperada pelo backend."""


class ProviderSettings(BaseModel):
    """Settings tipados de um protocolo da Engine."""

    model_config = ConfigDict(extra="forbid")

    protocol: str
    base_url: str | None = None
    api_key: str | None = Field(default=None, repr=False)
    headers: dict[str, str] = Field(default_factory=dict)

    def to_engine(self) -> JsonObject:
        """Serializa no envelope ``protocol`` + ``settings`` do binding."""
        settings: JsonObject = {}
        if self.base_url:
            settings["base_url"] = self.base_url
        if self.api_key:
            settings["api_key"] = self.api_key
        if self.headers:
            settings["headers"] = dict(self.headers)
        return {"protocol": self.protocol, "settings": settings}

    def to_native_chat(self) -> JsonObject:
        """Serializa no formato plano de ``native_chat_*``."""
        payload: JsonObject = {"provider": self.protocol}
        if self.base_url:
            payload["base_url"] = self.base_url
        if self.api_key:
            payload["api_key"] = self.api_key
        if self.headers:
            payload["headers"] = dict(self.headers)
        return payload


@dataclass(frozen=True, slots=True)
class EngineContracts:
    """Versões conferidas na inicialização do adaptador."""

    versions: dict[str, int]


_cached_module: ModuleType | None = None
_cached_contracts: EngineContracts | None = None


def engine_module() -> ModuleType:
    """Importa o binding uma vez, falhando alto se ele não estiver presente."""
    global _cached_module
    if _cached_module is None:
        try:
            _cached_module = importlib.import_module("vectora_engine")
        except Exception as exc:
            raise EngineBindingUnavailableError(
                "binding Python da Engine indisponível; sincronize as "
                "dependências com Rust e protoc disponíveis"
            ) from exc
    return _cached_module


def assert_engine_contracts(module: ModuleType | None = None) -> EngineContracts:
    """Confere todas as versões consultáveis antes de qualquer chamada."""
    global _cached_contracts
    if module is None and _cached_contracts is not None:
        return _cached_contracts
    binding = module or engine_module()
    versions: dict[str, int] = {}
    for name, expected in EXPECTED_CONTRACTS.items():
        getter = getattr(binding, name, None)
        if getter is None:
            raise EngineContractError(f"Engine sem contrato consultável: {name}")
        actual = int(getter())
        versions[name] = actual
        if actual != expected:
            raise EngineContractError(
                f"contrato {name} esperado v{expected}, Engine devolveu v{actual}"
            )
    contracts = EngineContracts(versions=versions)
    if module is None:
        _cached_contracts = contracts
    return contracts


def provider_settings(
    protocol: str,
    *,
    base_url: str | None = None,
    api_key: str | None = None,
    headers: dict[str, str] | None = None,
) -> ProviderSettings:
    """Constrói settings validados sem vazar credencial em repr/log."""
    return ProviderSettings(
        protocol=protocol,
        base_url=base_url,
        api_key=api_key or None,
        headers=headers or {},
    )
