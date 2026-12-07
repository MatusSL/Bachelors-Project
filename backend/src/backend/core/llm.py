import os

from dotenv import load_dotenv
from langchain_openai import ChatOpenAI

load_dotenv()

DEFAULT_LMSTUDIO_BASE_URL = "http://localhost:1234/v1"
DEFAULT_QWEN_MODEL = "qwen2.5-7b-instruct"
DEFAULT_GPT_MODEL = "openai/gpt-oss-20b"


def qwen_model_id() -> str:
    return os.getenv("LMSTUDIO_QWEN_MODEL", DEFAULT_QWEN_MODEL)


def gpt_model_id() -> str:
    return os.getenv("LMSTUDIO_GPT_MODEL", DEFAULT_GPT_MODEL)


def lmstudio_model(model: str, temperature: float) -> ChatOpenAI:
    return ChatOpenAI(
        model=model,
        temperature=temperature,
        base_url=os.getenv("LMSTUDIO_BASE_URL", DEFAULT_LMSTUDIO_BASE_URL),
        api_key="lm-studio",
        max_retries=0,
    )
