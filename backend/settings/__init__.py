"""Módulo de settings.

Reexporta a instância ``settings`` para preservar o contrato histórico
``from backend.settings import settings``: sem isso, o import resolveria
para o submódulo ``backend.settings.settings`` em vez da instância.
"""

from backend.settings.settings import get_settings, settings

__all__ = ["get_settings", "settings"]
