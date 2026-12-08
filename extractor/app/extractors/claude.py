"""LLM extractor using a Claude deployment on Microsoft Foundry (e.g. claude-haiku-5-5).

Optional backend: the default image ships only the Azure OpenAI client. Install
`requirements-claude.txt` and set EXTRACTOR_PROVIDER=claude to use it; set it
back to azure_openai to return to the GPT models. Both share the same prompt
(SYSTEM_PROMPT) and the same strict JSON schema, so their output is comparable.

Structured outputs (output_config.format) make the reply JSON shaped like our
contract. Pydantic validates it again and the Laravel side sanitizes it a third
time: LLM output is untrusted.
"""

from __future__ import annotations

import json
import os

from anthropic import AnthropicFoundry
from pydantic import ValidationError

from app.extractors.azure_openai import response_schema
from app.extractors.common import SYSTEM_PROMPT, ExtractionError, truncate
from app.schemas import ExtractionResponse, ResumeFields

DEFAULT_DEPLOYMENT = "claude-haiku-5-5"
# Claude Haiku 5.5 thinks adaptively and defaults to "medium"; extraction is a
# simple task, so start low and raise it only if the benchmark says so.
DEFAULT_EFFORT = "low"
EFFORTS = {"low", "medium", "high", "xhigh", "max"}
# Room for adaptive thinking plus the JSON; still short enough for a non-streaming call.
MAX_TOKENS = 16_000


class ClaudeExtractor:
    def __init__(self, client: AnthropicFoundry, deployment: str, effort: str = DEFAULT_EFFORT) -> None:
        if effort not in EFFORTS:
            raise RuntimeError(f"CLAUDE_EFFORT must be one of {sorted(EFFORTS)}, got {effort!r}")
        self.client = client
        self.deployment = deployment
        self.effort = effort
        self.name = f"claude:{deployment}"

    @classmethod
    def from_env(cls) -> "ClaudeExtractor":
        api_key = os.getenv("ANTHROPIC_FOUNDRY_API_KEY")
        resource = os.getenv("ANTHROPIC_FOUNDRY_RESOURCE")
        base_url = os.getenv("ANTHROPIC_FOUNDRY_BASE_URL")
        if not api_key or not (resource or base_url):
            raise RuntimeError(
                "EXTRACTOR_PROVIDER=claude requires ANTHROPIC_FOUNDRY_API_KEY and "
                "ANTHROPIC_FOUNDRY_RESOURCE (or ANTHROPIC_FOUNDRY_BASE_URL)"
            )
        client = AnthropicFoundry(api_key=api_key, resource=resource, base_url=base_url)
        return cls(
            client,
            os.getenv("CLAUDE_DEPLOYMENT", DEFAULT_DEPLOYMENT),
            os.getenv("CLAUDE_EFFORT", DEFAULT_EFFORT),
        )

    def extract(self, text: str) -> ExtractionResponse:
        text, warnings = truncate(text)

        message = self.client.messages.create(
            model=self.deployment,
            max_tokens=MAX_TOKENS,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": f"<resume>\n{text}\n</resume>"}],
            output_config={
                "effort": self.effort,
                "format": {"type": "json_schema", "schema": response_schema()},
            },
        )

        if message.stop_reason != "end_turn":
            # refusal, max_tokens, ...: the text may be cut off or not match the schema.
            raise ExtractionError(f"モデルの応答が完了しませんでした（stop_reason={message.stop_reason}）。")

        raw = next((b.text for b in message.content if b.type == "text"), "")
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ExtractionError("モデルが構造化データを返しませんでした。") from exc
        if not isinstance(payload, dict):
            raise ExtractionError("モデルが構造化データを返しませんでした。")

        model_warnings = payload.pop("warnings", []) or []

        try:
            fields = ResumeFields.model_validate(payload)
        except ValidationError as exc:
            raise ExtractionError(f"モデルの出力がスキーマに一致しません: {exc.error_count()}件のエラー") from exc

        return ExtractionResponse(
            extractor=self.name,
            reasoning_effort=self.effort,
            fields=fields,
            warnings=warnings + [w for w in model_warnings if isinstance(w, str)],
        )
