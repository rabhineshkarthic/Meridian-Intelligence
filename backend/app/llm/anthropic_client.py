"""Anthropic Claude provider.

One streamed Messages API call per analysis, constrained to the compact output
JSON schema. Before it, a free token-counting call measures the exact prompt
size so the budget check uses Anthropic's own count. No server-side model
fallback is requested and automatic retries are off by default, so a request
is never silently re-sent or moved to a more expensive model.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field

import anthropic
import httpx2
from pydantic import ValidationError

from app import config
from app.llm.prompt import SYSTEM_PROMPT
from app.llm.schema import AnalysisOutput
from app.llm.wire import WireOutput, extract_json, to_analysis


def _strip_titles(node):
    """Pydantic adds a 'title' to every property; it carries no meaning for the model, so leave it out."""
    if isinstance(node, dict):
        return {k: _strip_titles(v) for k, v in node.items() if not (k == "title" and isinstance(v, str))}
    if isinstance(node, list):
        return [_strip_titles(v) for v in node]
    return node


# The model returns the flat wire format (see wire.py); Python converts it to AnalysisOutput after parsing.
OUTPUT_SCHEMA = _strip_titles(anthropic.transform_schema(WireOutput))
SCHEMA_HASH = hashlib.sha256(json.dumps(OUTPUT_SCHEMA, sort_keys=True).encode()).hexdigest()[:16]
RAW_FORMAT = "wire-v1"


class LLMError(Exception):
    """An error with a message safe to show to the analyst."""

    def __init__(self, kind: str, message: str, usage: "Usage | None" = None):
        super().__init__(message)
        self.kind = kind
        self.message = message
        self.usage = usage


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    served_by: str | None = None

    @property
    def reported(self) -> bool:
        return bool(self.input_tokens or self.output_tokens or self.cache_read_tokens or self.cache_write_tokens)

    def cost_usd(self, model_id: str) -> float:
        from app.budget import usage_cost_usd

        return usage_cost_usd(model_id, self.input_tokens, self.output_tokens, self.cache_read_tokens, self.cache_write_tokens)


@dataclass
class LLMResult:
    output: AnalysisOutput
    usage: Usage
    raw: dict = field(default_factory=dict)
    skipped: list = field(default_factory=list)


def _client() -> anthropic.Anthropic:
    s = config.settings
    if s.demo_mode:
        raise LLMError("not_configured", "Live AI analysis is disabled in the shared demo.")
    if not s.anthropic_api_key:
        raise LLMError("not_configured", "No Anthropic API key is configured. Add ANTHROPIC_API_KEY to backend/.env and restart the backend.")
    return anthropic.Anthropic(
        api_key=s.anthropic_api_key,
        timeout=httpx2.Timeout(float(s.request_timeout_s), connect=15.0),
        max_retries=s.max_retries,
    )


def _usage(msg) -> Usage:
    u = msg.usage
    return Usage(
        input_tokens=getattr(u, "input_tokens", 0) or 0,
        output_tokens=getattr(u, "output_tokens", 0) or 0,
        cache_read_tokens=getattr(u, "cache_read_input_tokens", 0) or 0,
        cache_write_tokens=getattr(u, "cache_creation_input_tokens", 0) or 0,
        served_by=getattr(msg, "model", None),
    )


def request_params(documents_xml: str, task: str, model: str, system: str | None = None, schema: dict | None = None) -> dict:
    """Request body for one analysis. Staged analysis passes its own system prompt and output schema; the single-pass
    analysis uses SYSTEM_PROMPT and OUTPUT_SCHEMA."""
    s = config.settings
    system = system or SYSTEM_PROMPT
    schema = schema or OUTPUT_SCHEMA
    docs_block: dict = {"type": "text", "text": documents_xml}
    if s.prompt_cache:
        # Stable prefix (system + documents) is cached; the question varies after it.
        docs_block["cache_control"] = {"type": "ephemeral"}
    output_config: dict = {"effort": s.effort}
    if s.output_mode == "schema":
        # Structured outputs: the API constrains the response to OUTPUT_SCHEMA.
        output_config["format"] = {"type": "json_schema", "schema": schema}
    else:
        # Prompt-only JSON (fallback if the API will not compile the schema): no grammar is compiled; the
        # response is parsed and validated against the same schema here, and rejected if it does not match.
        task = f"{task}\n\nReply with only a JSON object (no code fence, no other text) that matches this JSON schema:\n{json.dumps(schema)}"
    return dict(
        model=model,
        system=system,
        thinking={"type": "adaptive"},
        output_config=output_config,
        messages=[{"role": "user", "content": [docs_block, {"type": "text", "text": task}]}],
    )


def count_prompt_tokens(documents_xml: str, task: str, model: str, system: str | None = None, schema: dict | None = None) -> int:
    """Exact prompt size from Anthropic's token-counting endpoint (free; no text is generated)."""
    client = _client()
    try:
        return int(client.messages.count_tokens(**request_params(documents_xml, task, model, system, schema)).input_tokens)
    except anthropic.AuthenticationError as e:
        raise LLMError("auth", "The Anthropic API rejected the API key (401). Check ANTHROPIC_API_KEY.") from e
    except anthropic.PermissionDeniedError as e:
        raise LLMError("permission", f"The API key does not have access to {model} (403).") from e
    except anthropic.NotFoundError as e:
        raise LLMError("model", f"Model '{model}' was not found for this API key (404).") from e
    except anthropic.APIError as e:
        raise LLMError(
            "count_failed",
            f"Meridian Intelligence could not confirm the prompt size with Anthropic ({type(e).__name__}), so the paid request was not sent.",
        ) from e


PROBE_MAX_TOKENS = 64
PROBE_DOCUMENTS = '<documents>\n<document id="D1" title="Probe" date="not stated">\n<passage id="D1-1" location="¶1">Schema compilation probe.</passage>\n</document>\n</documents>'
PROBE_TASK = "<research_question>\nSchema probe\n</research_question>\n\nReturn the analysis in the required JSON format."


def probe_schema(model: str) -> Usage:
    """Checks that the API accepts and compiles the output schema, using a one-line document and a
    64-token output cap. Billed (well under $0.001 at Haiku 5.5 prices). Stopping at max_tokens is expected."""
    client = _client()
    params = request_params(PROBE_DOCUMENTS, PROBE_TASK, model)
    params["max_tokens"] = PROBE_MAX_TOKENS
    try:
        with client.messages.stream(**params) as stream:
            msg = stream.get_final_message()
    except anthropic.BadRequestError as e:
        raise LLMError("bad_request", f"The Anthropic API rejected the schema (400): {_api_message(e)}") from e
    except anthropic.APIStatusError as e:
        raise LLMError("api", f"Anthropic API error {e.status_code}: {_api_message(e)}") from e
    except anthropic.APIConnectionError as e:
        raise LLMError("connection", "Could not reach the Anthropic API, or the connection dropped.") from e
    return _usage(msg)


def run_analysis(documents_xml: str, task: str, model: str, max_tokens: int | None = None) -> LLMResult:
    msg, usage, max_tok = _send(request_params(documents_xml, task, model), model, max_tokens)
    text = "".join(b.text for b in msg.content if getattr(b, "type", None) == "text")
    try:
        data = extract_json(text)
        output, skipped = to_analysis(WireOutput.model_validate(data))
    except json.JSONDecodeError as e:
        raise LLMError("invalid_output", f"The model response was not valid JSON ({e.msg} at character {e.pos}).", usage) from e
    except ValidationError as e:
        # Field paths and messages only: the offending values may contain source text.
        detail = "; ".join(f"{'.'.join(str(x) for x in err['loc'])}: {err['msg']}" for err in e.errors()[:5])
        raise LLMError("invalid_output", f"The model response did not match the analysis schema: {detail}", usage) from e
    return LLMResult(output=output, usage=usage, raw=data, skipped=skipped)


@dataclass
class StageResult:
    data: dict
    usage: Usage


def run_stage(documents_xml: str, task: str, model: str, system: str, schema: dict, model_cls, max_tokens: int) -> StageResult:
    """One stage of a staged analysis: a single paid request with its own instructions and output schema. The response is
    validated against `model_cls`; the parsed JSON is returned for the stage to convert."""
    msg, usage, _ = _send(request_params(documents_xml, task, model, system, schema), model, max_tokens)
    text = "".join(b.text for b in msg.content if getattr(b, "type", None) == "text")
    try:
        data = extract_json(text)
        model_cls.model_validate(data)
    except json.JSONDecodeError as e:
        raise LLMError("invalid_output", f"The model response was not valid JSON ({e.msg} at character {e.pos}).", usage) from e
    except ValidationError as e:
        detail = "; ".join(f"{'.'.join(str(x) for x in err['loc'])}: {err['msg']}" for err in e.errors()[:5])
        raise LLMError("invalid_output", f"The model response did not match the stage schema: {detail}", usage) from e
    return StageResult(data=data, usage=usage)


def _send(params: dict, model: str, max_tokens: int | None):
    """Streams one Messages request. No retries beyond the configured SDK setting, no fallback model."""
    s = config.settings
    client = _client()
    params["max_tokens"] = max_tokens or s.max_output_tokens
    try:
        with client.messages.stream(**params) as stream:
            msg = stream.get_final_message()
    except anthropic.AuthenticationError as e:
        raise LLMError("auth", "The Anthropic API rejected the API key (401). Check ANTHROPIC_API_KEY.") from e
    except anthropic.PermissionDeniedError as e:
        raise LLMError("permission", f"The API key does not have access to {model} (403).") from e
    except anthropic.NotFoundError as e:
        raise LLMError("model", f"Model '{model}' was not found for this API key (404).") from e
    except anthropic.RateLimitError as e:
        raise LLMError("rate_limit", "Rate limited by the Anthropic API (429). Nothing was generated. Wait a minute and run the analysis again.") from e
    except anthropic.RequestTooLargeError as e:
        raise LLMError("too_large", "The request is too large for the API. Select fewer or shorter sources.") from e
    except anthropic.BadRequestError as e:
        raise LLMError("bad_request", f"The Anthropic API rejected the request (400): {_api_message(e)}") from e
    except anthropic.APITimeoutError as e:
        raise LLMError("timeout", f"The Anthropic API did not respond within {s.request_timeout_s}s.") from e
    except anthropic.APIConnectionError as e:
        raise LLMError("connection", "Could not reach the Anthropic API, or the connection dropped. Check the network connection.") from e
    except anthropic.APIStatusError as e:
        kind = "overloaded" if e.status_code == 529 else "api"
        raise LLMError(kind, f"Anthropic API error {e.status_code}: {_api_message(e)}") from e

    usage = _usage(msg)
    if msg.stop_reason == "refusal":
        raise LLMError("refusal", "The model declined to analyse these documents (safety refusal).", usage)
    if msg.stop_reason == "max_tokens":
        err = LLMError(
            "truncated",
            f"The analysis was cut off at the output limit ({params['max_tokens']} tokens). Select fewer sources or raise MERIDIAN_MAX_OUTPUT_TOKENS.",
            usage,
        )
        err.partial_text = "".join(b.text for b in msg.content if getattr(b, "type", None) == "text")  # type: ignore[attr-defined]
        raise err
    return msg, usage, params["max_tokens"]


def _api_message(e: anthropic.APIStatusError) -> str:
    body = getattr(e, "body", None)
    if isinstance(body, dict):
        err = body.get("error")
        if isinstance(err, dict) and err.get("message"):
            return str(err["message"])[:300]
    return str(e)[:300]


def check_models() -> dict:
    """Ask the Models API which configured model IDs this key can use. Costs no tokens."""
    client = _client()
    try:
        available = {m.id for m in client.models.list()}
    except anthropic.AuthenticationError as e:
        raise LLMError("auth", "The Anthropic API rejected the API key (401).") from e
    except anthropic.APIConnectionError as e:
        raise LLMError("connection", "Could not reach the Anthropic API.") from e
    except anthropic.APIStatusError as e:
        raise LLMError("api", f"Anthropic API error {e.status_code}: {_api_message(e)}") from e
    return {m: (m in available) for m in config.settings.allowed_models}
