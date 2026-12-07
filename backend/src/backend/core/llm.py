from langchain_openai import ChatOpenAI

from backend.config import get_settings


def chat_model(model: str, temperature: float) -> ChatOpenAI:
    settings = get_settings()
    return ChatOpenAI(
        model=model,
        temperature=temperature,
        base_url=settings.llm_base_url,
        api_key=settings.llm_api_key,
        max_retries=0,
    )
