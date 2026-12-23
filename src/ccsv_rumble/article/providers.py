"""SDK-specific article requests. Only the shared generator parses article JSON."""

from dataclasses import dataclass
from typing import Any, Protocol

from .. import config


class ArticleResponseError(Exception):
    """A provider response problem safe to include in the archive."""


class TokenLimitReached(Exception):
    """The generator can retry a truncated response once."""


@dataclass(frozen=True)
class Completion:
    text: str
    model: str


class ArticleProvider(Protocol):
    model: str

    def generate(self, system: str, user: str, schema: dict, max_tokens: int) -> Completion: ...


@dataclass
class AnthropicProvider:
    client: Any
    model: str = config.ANTHROPIC_ARTICLE_MODEL

    def generate(self, system: str, user: str, schema: dict, max_tokens: int) -> Completion:
        response = self.client.beta.messages.create(
            model=self.model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": user}],
            output_config={"format": {"type": "json_schema", "schema": schema}},
            betas=[config.ARTICLE_FALLBACK_BETA],
            fallbacks="default",
        )
        if response.stop_reason == "max_tokens":
            raise TokenLimitReached
        if response.stop_reason == "refusal":
            category = getattr(getattr(response, "stop_details", None), "category", None)
            raise ArticleResponseError(f"model declined the request (category={category})")
        text = next((b.text for b in response.content if b.type == "text"), "")
        return Completion(text, response.model)


@dataclass
class OpenAIProvider:
    client: Any
    model: str = config.OPENAI_ARTICLE_MODEL

    def generate(self, system: str, user: str, schema: dict, max_tokens: int) -> Completion:
        response = self.client.responses.create(
            model=self.model,
            instructions=system,
            input=user,
            max_output_tokens=max_tokens,
            store=False,
            text={
                "format": {
                    "type": "json_schema",
                    "name": "article",
                    "strict": True,
                    "schema": schema,
                }
            },
        )
        if (
            response.status == "incomplete"
            and response.incomplete_details
            and response.incomplete_details.reason == "max_output_tokens"
        ):
            raise TokenLimitReached
        if response.status != "completed":
            raise ArticleResponseError(f"OpenAI response status: {response.status}")
        for item in response.output:
            if item.type == "message" and any(block.type == "refusal" for block in item.content):
                raise ArticleResponseError("model declined the request")
        return Completion(response.output_text, response.model)
