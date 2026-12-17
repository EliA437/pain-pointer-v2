from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from openai import AsyncOpenAI
from pydantic import BaseModel

from app.core.config import get_settings
from app.models import Job


class LLMError(Exception):
    pass


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0


@lru_cache
def get_openai_client() -> AsyncOpenAI:
    return AsyncOpenAI(api_key=get_settings().openai_api_key, max_retries=3)


async def parse_structured[T: BaseModel](
    client: Any, *, instructions: str, input: str, schema: type[T]
) -> tuple[T, Usage]:
    """One OpenAI call that must return JSON matching `schema`."""
    response = await client.responses.parse(
        model=get_settings().openai_model,
        instructions=instructions,
        input=input,
        text_format=schema,
        reasoning={"effort": "low"},
    )
    if response.output_parsed is None:
        raise LLMError("The model returned no structured output")
    usage = response.usage
    return response.output_parsed, Usage(
        input_tokens=getattr(usage, "input_tokens", 0) or 0,
        output_tokens=getattr(usage, "output_tokens", 0) or 0,
    )


async def record_usage(job: Job, usage: Usage) -> None:
    await Job.find_one(Job.id == job.id).update(
        {"$inc": {"input_tokens": usage.input_tokens, "output_tokens": usage.output_tokens}}
    )
