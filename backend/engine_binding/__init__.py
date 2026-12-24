"""Adaptador tipado do backend Python para a Engine compartilhada."""

from backend.engine_binding.core import (
    EngineBindingUnavailableError,
    EngineContractError,
    assert_engine_contracts,
    engine_module,
)

__all__ = [
    "EngineBindingUnavailableError",
    "EngineContractError",
    "assert_engine_contracts",
    "engine_module",
]
