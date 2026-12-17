"""Sample agent with intentional SDK compliance & hygiene issues for Sentinel testing."""

from openminion import Agent
from openminion.modules.llm import ProviderError  # Intentional internal import

# Intentional hardcoded placeholder secret to verify scanner detection
OPENAI_API_KEY = "demo-placeholder-key-123456"


def build_agent() -> Agent:
    return Agent(instructions="Be helpful.")
