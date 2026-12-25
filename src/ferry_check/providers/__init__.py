"""Provider registry."""

from ferry_check.providers.alp import AlpProvider
from ferry_check.providers.base import Provider, ProviderError
from ferry_check.providers.ferizy import FerizyProvider

REGISTRY: dict[str, type[Provider]] = {
    AlpProvider.key: AlpProvider,
    FerizyProvider.key: FerizyProvider,
}

__all__ = ["REGISTRY", "Provider", "ProviderError", "AlpProvider", "FerizyProvider"]
