"""Server-selected cloud provider; never accept arbitrary provider/model from clients."""
import os
from dataclasses import dataclass

@dataclass(frozen=True)
class CloudProvider:
    name: str
    model: str
    key_env: str
    base_url: str
    display_name: str

PROVIDERS = {
    'groq': CloudProvider('groq', 'qwen/qwen3.8-27b', 'GROQ_API_KEY', 'https://api.groq.com/openai/v1', 'Groq'),
    'openrouter': CloudProvider('openrouter', 'openrouter/free', 'OPENROUTER_API_KEY', 'https://openrouter.ai/api/v1', 'OpenRouter'),
}

def selected_provider():
    name = os.getenv('REGRESSAI_PROVIDER', '').strip().lower()
    if not name:
        name = 'groq' if os.getenv('GROQ_API_KEY') else 'openrouter'
    if name not in PROVIDERS:
        raise ValueError('REGRESSAI_PROVIDER must be groq or openrouter')
    return PROVIDERS[name]
