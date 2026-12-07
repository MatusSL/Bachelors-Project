import logging
import time
from collections.abc import Callable
from typing import Any, TypeVar

from langchain.messages import AIMessage, HumanMessage
from langchain_core.exceptions import LangChainException
from langchain_core.runnables import Runnable
from openai import APIConnectionError, APIStatusError
from pydantic import ValidationError

from backend.schemas.constants import LLMResponse
from backend.schemas.exceptions import AgentExecutionError


logger = logging.getLogger(__name__)

_MAX_ATTEMPTS = 3
_RETRY_DELAYS = [1, 2]

T = TypeVar("T")


class Runner:
    def invoke_agent(self, agent: Runnable, user_input: str) -> str:
        response: LLMResponse = self._with_retries(
            lambda: agent.invoke({"messages": [HumanMessage(content=user_input)]})
        )
        try:
            return self._extract_content(response)
        except ValueError as e:
            raise AgentExecutionError() from e

    def invoke_structured(self, runnable: Runnable, prompt: str) -> Any:
        result = self._with_retries(lambda: runnable.invoke([HumanMessage(content=prompt)]))
        if result is None:
            logger.error("Model returned no structured output.")
            raise AgentExecutionError()
        return result

    def _with_retries(self, call: Callable[[], T]) -> T:
        last_error: Exception | None = None

        for attempt in range(_MAX_ATTEMPTS):
            try:
                return call()

            except APIStatusError as e:
                if e.status_code < 500:
                    logger.error("Model server returned non-retryable error %s.", e.status_code, exc_info=e)
                    raise AgentExecutionError() from e
                logger.warning(
                    "Model server returned %s on attempt %d/%d.",
                    e.status_code, attempt + 1, _MAX_ATTEMPTS,
                    exc_info=e,
                )
                last_error = e

            except APIConnectionError as e:
                logger.warning(
                    "Could not reach the model server on attempt %d/%d.",
                    attempt + 1, _MAX_ATTEMPTS,
                    exc_info=e,
                )
                last_error = e

            except (LangChainException, ValidationError) as e:
                logger.error("Model output could not be used.", exc_info=e)
                raise AgentExecutionError() from e

            if attempt < _MAX_ATTEMPTS - 1:
                time.sleep(_RETRY_DELAYS[attempt])

        logger.error("All %d attempts failed.", _MAX_ATTEMPTS, exc_info=last_error)
        raise AgentExecutionError() from last_error

    def _extract_content(self, response: LLMResponse) -> str:
        try:
            last_message = response["messages"][-1]
        except (KeyError, IndexError) as e:
            logger.error("Invalid LLM response: missing or malformed 'messages'.")
            raise ValueError() from e

        if not isinstance(last_message, AIMessage):
            logger.error("Invalid LLM response: last message is not from the model.")
            raise ValueError()

        content = last_message.content
        if isinstance(content, list):
            return " ".join(str(c) for c in content)
        return content
