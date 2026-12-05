"""Anthropic Messages API wrapper: retries, error mapping, token usage and cost logging."""
from __future__ import annotations

import time
from dataclasses import dataclass

from app import config
from app.database import db


class LLMError(Exception):
    def __init__(self, code: str, message: str, retryable: bool = False):
        super().__init__(message)
        self.code = code
        self.user_message = message
        self.retryable = retryable


@dataclass
class Usage:
    input_tokens: int = 0      # all input tokens: uncached + written to cache + read from cache
    output_tokens: int = 0
    cache_write: int = 0       # billed at 1.25x the input price
    cache_read: int = 0        # billed at 0.1x the input price

    def cost(self, model: str) -> float:
        return cost_usd(model, self.input_tokens, self.output_tokens, self.cache_write, self.cache_read)


def cost_usd(model: str, input_tokens: int, output_tokens: int, cache_write: int = 0, cache_read: int = 0) -> float:
    """input_tokens includes cached tokens; cache writes cost 1.25x and cache reads 0.1x the base input price (Anthropic prompt caching)."""
    p_in, p_out = config.model_price(model)
    uncached = max(0, input_tokens - cache_write - cache_read)
    return round((uncached + 1.25 * cache_write + 0.1 * cache_read) / 1e6 * p_in + output_tokens / 1e6 * p_out, 6)


def _with_cache_breakpoints(system: str, messages: list[dict], tools: list[dict] | None):
    """Mark the tools, the system prompt and the newest message as cacheable so each agent turn re-reads the
    growing conversation from cache instead of paying full price for it again. The caller's lists are not modified."""
    cc = {"type": "ephemeral"}
    sys_blocks = [{"type": "text", "text": system, "cache_control": cc}]
    tools_out = None
    if tools:
        tools_out = [dict(t) for t in tools]
        tools_out[-1] = {**tools_out[-1], "cache_control": cc}
    msgs = list(messages)
    if msgs:
        last = dict(msgs[-1])
        content = last["content"]
        if isinstance(content, str):
            content = [{"type": "text", "text": content}]
        content = [dict(b) for b in content]
        if content:
            content[-1] = {**content[-1], "cache_control": cc}
        last["content"] = content
        msgs[-1] = last
    return sys_blocks, msgs, tools_out


def block_to_dict(b) -> dict | None:
    t = getattr(b, "type", None) if not isinstance(b, dict) else b.get("type")
    g = (lambda k: b.get(k)) if isinstance(b, dict) else (lambda k: getattr(b, k, None))
    if t == "text":
        return {"type": "text", "text": g("text") or ""}
    if t == "tool_use":
        return {"type": "tool_use", "id": g("id"), "name": g("name"), "input": g("input") or {}}
    return None  # thinking or other blocks are not replayed or shown


class LLMClient:
    """Thin wrapper so the agent loop can be tested with a scripted client."""

    def __init__(self, model: str | None = None, sdk_client=None):
        self.model = model or config.ANTHROPIC_MODEL
        self._client = sdk_client

    def _sdk(self):
        if self._client is None:
            if not config.api_key_configured():
                raise LLMError("missing_api_key", "No Anthropic API key is configured. Set ANTHROPIC_API_KEY in backend/.env and restart the server.")
            import anthropic
            self._client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY, timeout=config.ANTHROPIC_TIMEOUT_S, max_retries=0)
        return self._client

    def create(self, *, system: str, messages: list[dict], tools: list[dict] | None = None, tool_choice: dict | None = None,
               max_tokens: int | None = None, purpose: str = "agent", run_id: str | None = None, engagement_id: str | None = None):
        client = self._sdk()
        if config.PROMPT_CACHING:
            system_arg, messages, tools = _with_cache_breakpoints(system, messages, tools)
        else:
            system_arg = system
        kwargs = {"model": self.model, "max_tokens": max_tokens or config.AGENT_MAX_TOKENS, "system": system_arg, "messages": messages}
        if tools:
            kwargs["tools"] = tools
        if tool_choice:
            kwargs["tool_choice"] = tool_choice
        attempt, delay = 0, 2.0
        while True:
            t0 = time.time()
            try:
                resp = client.messages.create(**kwargs)
                u = getattr(resp, "usage", None)
                cw = getattr(u, "cache_creation_input_tokens", 0) or 0
                cr = getattr(u, "cache_read_input_tokens", 0) or 0
                usage = Usage((getattr(u, "input_tokens", 0) or 0) + cw + cr, getattr(u, "output_tokens", 0) or 0, cw, cr)
                self._log(purpose, run_id, engagement_id, usage, int((time.time() - t0) * 1000), "ok", None)
                return resp, usage
            except LLMError:
                raise
            except Exception as e:  # map SDK errors to user-facing ones
                err = self._map(e)
                self._log(purpose, run_id, engagement_id, Usage(), int((time.time() - t0) * 1000), "error", f"{err.code}: {config.redact(str(e))[:300]}")
                attempt += 1
                if err.retryable and attempt <= config.ANTHROPIC_MAX_RETRIES:
                    time.sleep(delay)
                    delay *= 2
                    continue
                raise err

    @staticmethod
    def _map(e: Exception) -> LLMError:
        name = type(e).__name__
        status = getattr(e, "status_code", None)
        msg = str(e)
        if name == "AuthenticationError" or status == 401:
            return LLMError("invalid_api_key", "The Anthropic API key was rejected. Check ANTHROPIC_API_KEY and restart the server.")
        if name == "PermissionDeniedError" or status == 403:
            return LLMError("permission_denied", "The API key does not have access to this model or feature.")
        if name == "NotFoundError" or status == 404:
            return LLMError("model_not_found", f"Model '{config.ANTHROPIC_MODEL}' was not found. Set ANTHROPIC_MODEL to a model your key can use.")
        if name == "RateLimitError" or status == 429:
            return LLMError("rate_limited", "The Anthropic API rate limit was reached. The run will retry; if it keeps failing, wait a minute.", True)
        if name in ("APITimeoutError",):
            return LLMError("timeout", "The Anthropic API did not respond in time.", True)
        if name in ("APIConnectionError",):
            return LLMError("network_error", "Could not reach the Anthropic API. Check the network connection.", True)
        if status and status >= 500:
            return LLMError("api_unavailable", "The Anthropic API is temporarily unavailable.", True)
        if name == "BadRequestError" or status == 400:
            if "too long" in msg.lower() or "context" in msg.lower():
                return LLMError("token_limit", "The conversation exceeded the model's context window. Start a new run or narrow the scope.")
            return LLMError("bad_request", f"The API rejected the request: {config.redact(msg)[:200]}")
        return LLMError("unknown_error", f"Unexpected error calling the Anthropic API ({name}).")

    def _log(self, purpose, run_id, engagement_id, usage: Usage, latency_ms: int, status: str, error: str | None) -> None:
        try:
            with db.session() as conn:
                conn.execute("INSERT INTO api_usage(run_id, engagement_id, purpose, model, input_tokens, output_tokens, cache_read_tokens, cache_write_tokens,"
                             " cost_usd, latency_ms, status, error, prompt_version, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                             (run_id, engagement_id, purpose, self.model, usage.input_tokens, usage.output_tokens, usage.cache_read, usage.cache_write,
                              usage.cost(self.model), latency_ms, status, error, config.PROMPT_VERSION, db.now()))
        except Exception:
            pass


_default: LLMClient | None = None


def get_client() -> LLMClient:
    global _default
    if _default is None:
        _default = LLMClient()
    return _default


def set_client(c: LLMClient | None) -> None:  # used by tests
    global _default
    _default = c
