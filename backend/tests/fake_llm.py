"""A scripted stand-in for the Anthropic client, used ONLY in automated tests of the loop mechanics.
It never runs in the application; the app always calls the real API."""
from types import SimpleNamespace as NS
import itertools

from app.services.llm import LLMClient, Usage

_ids = itertools.count(1)


def text(t):
    return NS(type="text", text=t)


def tool(name, **inp):
    return NS(type="tool_use", id=f"toolu_{next(_ids):04d}", name=name, input=inp)


class ScriptedClient(LLMClient):
    def __init__(self, script):
        super().__init__(model="claude-sonnet-5-5", sdk_client=object())
        self.script = list(script)
        self.calls = []

    def create(self, **kw):
        self.calls.append(kw)
        if not self.script:
            return NS(content=[text("Done.")], stop_reason="end_turn"), Usage(10, 5)
        step = self.script.pop(0)
        if isinstance(step, Exception):
            raise step
        if callable(step):
            step = step(kw)
        if isinstance(step, dict):  # {"blocks": [...], "stop": "max_tokens"} simulates a reply cut off at the output limit
            return NS(content=step["blocks"], stop_reason=step["stop"]), Usage(1200, 300)
        blocks = step if isinstance(step, list) else [step]
        stop = "tool_use" if any(getattr(b, "type", "") == "tool_use" for b in blocks) else "end_turn"
        return NS(content=blocks, stop_reason=stop), Usage(1200, 300)
