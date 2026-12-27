"""Fausse API Claude : le vrai SDK lit des réponses écrites d'avance, sans réseau ni coût."""

import json
from collections.abc import Callable
from typing import Any

import anthropic
import httpx2


def text(content: str) -> dict[str, Any]:
    return {"type": "text", "text": content}


def tool(name: str, **arguments: Any) -> dict[str, Any]:
    return {"type": "tool_use", "name": name, "input": arguments}


class FakeClaude:
    """Renvoie une réponse par appel et garde les demandes reçues."""

    def __init__(self, *replies: Any) -> None:
        # Une réponse : une liste de blocs, un `stop_reason` seul, ou une réponse HTTP d'erreur.
        self.replies = list(replies)
        self.requests: list[dict[str, Any]] = []
        self.client = anthropic.Anthropic(
            api_key="test",
            base_url="https://claude.test",
            max_retries=0,
            http_client=httpx2.Client(transport=httpx2.MockTransport(self._answer)),
        )

    def _answer(self, request: httpx2.Request) -> httpx2.Response:
        asked = json.loads(request.content)
        self.requests.append(asked)
        reply = self.replies.pop(0)
        if isinstance(reply, Callable):
            reply = reply(asked)
        if isinstance(reply, httpx2.Response):
            return reply
        if isinstance(reply, Exception):
            raise reply
        blocks = [] if isinstance(reply, str) else reply
        used = any(block["type"] == "tool_use" for block in blocks)
        stop = reply if isinstance(reply, str) else "tool_use" if used else "end_turn"
        return httpx2.Response(
            200, headers={"content-type": "text/event-stream"}, text=self._events(blocks, stop)
        )

    def _events(self, blocks: list[dict[str, Any]], stop: str) -> str:
        rank = len(self.requests)
        usage = {
            "input_tokens": 1000,
            "cache_creation_input_tokens": 2000,
            "cache_read_input_tokens": 10_000,
            "output_tokens": 0,
        }
        message = {
            "id": f"msg_{rank}",
            "type": "message",
            "role": "assistant",
            "model": self.requests[-1]["model"],
            "content": [],
            "stop_reason": None,
            "stop_sequence": None,
            "usage": usage,
        }
        events: list[dict[str, Any]] = [{"type": "message_start", "message": message}]
        thinking = {"type": "thinking", "thinking": "", "signature": f"signature-{rank}"}
        for index, block in enumerate([thinking, *blocks]):
            start, delta = dict(block), None
            if block["type"] == "text":
                start["text"] = ""
                delta = {"type": "text_delta", "text": block["text"]}
            elif block["type"] == "tool_use":
                start |= {"id": f"toolu_{rank}_{index}", "input": {}}
                delta = {"type": "input_json_delta", "partial_json": json.dumps(block["input"])}
            events.append({"type": "content_block_start", "index": index, "content_block": start})
            if delta:
                events.append({"type": "content_block_delta", "index": index, "delta": delta})
            events.append({"type": "content_block_stop", "index": index})
        events += [
            {
                "type": "message_delta",
                "delta": {"stop_reason": stop, "stop_sequence": None},
                "usage": {"output_tokens": 500},
            },
            {"type": "message_stop"},
        ]
        return "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events)
