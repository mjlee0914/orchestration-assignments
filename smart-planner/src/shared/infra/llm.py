# gpt-6-luna factory

from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel
from shared.core.config import settings

def get_llm() -> BaseChatModel:
    return init_chat_model(
        model=settings.LLM_MODEL,
        model_provider=settings.LLM_PROVIDER,
        api_key=settings.API_KEY,
        reasoning_effort=settings.REASONING_EFFORT,
    )