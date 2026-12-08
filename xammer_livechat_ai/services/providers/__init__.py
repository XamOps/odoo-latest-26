# -*- coding: utf-8 -*-
from .base import AiProvider, ProviderError, ProviderResult, Usage
from .gemini import GeminiProvider

#: Provider registry. To add a provider, implement AiProvider in a new module and register it here.
PROVIDERS = {
    GeminiProvider.code: GeminiProvider,
}


def get_provider(code, **kwargs):
    cls = PROVIDERS.get(code)
    if not cls:
        raise ProviderError('config_error', 'Unknown AI provider')
    return cls(**kwargs)
