"""Provider registry."""

from ferry_check.providers.alp import AlpProvider
from ferry_check.providers.base import Provider, ProviderError
from ferry_check.providers.ferizy import FerizyProvider
from ferry_check.providers.ferizycom import FerizyComProvider

REGISTRY: dict[str, type[Provider]] = {
    AlpProvider.key: AlpProvider,
    FerizyProvider.key: FerizyProvider,
    FerizyComProvider.key: FerizyComProvider,
}

__all__ = ["REGISTRY", "Provider", "ProviderError", "AlpProvider", "FerizyProvider", "FerizyComProvider"]
