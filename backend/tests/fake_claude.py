"""Fausse API Claude, sur cet ordinateur : le vrai Claude Code y lit des réponses écrites d'avance.

Rien ne sort sur internet et aucun compte n'est utilisé.
"""

import json
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from typing import Any

from app.coach.claude_code import ANSWER_TOOL, SERVER, ClaudeCode

PREFIX = f"mcp__{SERVER}__"
# Outil interne de Claude Code, jamais appelé.
IGNORED_TOOLS = {"DeferredToolPlaceholder"}


def text(content: str) -> dict[str, Any]:
    return {"type": "text", "text": content}


def tool(name: str, **arguments: Any) -> dict[str, Any]:
    return {"type": "tool_use", "name": name, "input": arguments}


@dataclass(frozen=True)
class HttpError:
    # 0 : la connexion est coupée.
    status: int
    headers: dict[str, str] = field(default_factory=dict)


class FakeClaude:
    """Renvoie une réponse par appel et garde les demandes reçues, sous une forme simplifiée."""

    def __init__(self, *replies: Any) -> None:
        # Une réponse : une liste de blocs, un `stop_reason` seul, une erreur, ou une fonction.
        self.replies = list(replies)
        self.requests: list[dict[str, Any]] = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_: Any) -> None:
                pass

            def do_POST(self) -> None:
                body = self.rfile.read(int(self.headers["content-length"]))
                reply = fake._reply(json.loads(body), dict(self.headers))
                if isinstance(reply, HttpError):
                    if reply.status:
                        error = {"type": "error", "error": {"type": "error", "message": "raté"}}
                        self._send(reply.status, "application/json", json.dumps(error), reply)
                    return
                self._send(200, "text/event-stream", reply)

            def _send(
                self, status: int, kind: str, content: str, error: HttpError | None = None
            ) -> None:
                self.send_response(status)
                self.send_header("content-type", kind)
                for name, value in (error.headers if error else {}).items():
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(content.encode())

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        Thread(target=server.serve_forever, daemon=True).start()
        self.client = ClaudeCode(
            environment={
                "ANTHROPIC_BASE_URL": f"http://127.0.0.1:{server.server_port}",
                "NO_PROXY": "127.0.0.1",
                "CLAUDE_CODE_OAUTH_TOKEN": "test",
                "CLAUDE_CONFIG_DIR": tempfile.mkdtemp(prefix="pokeria-test-"),
                "CLAUDE_CODE_MAX_RETRIES": "0",
            }
        )

    def _reply(self, asked: dict[str, Any], headers: dict[str, str]) -> HttpError | str:
        request = _simplified(asked) | {"headers": headers}
        self.requests.append(request)
        reply = self.replies.pop(0)
        if isinstance(reply, Callable):
            reply = reply(request)
        if isinstance(reply, HttpError):
            return reply
        blocks = [] if isinstance(reply, str) else [_sent(block, request) for block in reply]
        used = any(block["type"] == "tool_use" for block in blocks)
        stop = reply if isinstance(reply, str) else "tool_use" if used else "end_turn"
        return self._events(blocks, stop)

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
        for index, block in enumerate(blocks):
            start = dict(block)
            if block["type"] == "text":
                start["text"] = ""
                deltas = [{"type": "text_delta", "text": block["text"]}]
            else:
                start |= {"id": f"toolu_{rank}_{index}", "input": {}}
                # En deux morceaux, comme une vraie réponse encore incomplète.
                written = json.dumps(block["input"])
                middle = len(written) // 2
                deltas = [
                    {"type": "input_json_delta", "partial_json": piece}
                    for piece in (written[:middle], written[middle:])
                ]
            events += [
                {"type": "content_block_start", "index": index, "content_block": start},
                *(
                    {"type": "content_block_delta", "index": index, "delta": delta}
                    for delta in deltas
                ),
                {"type": "content_block_stop", "index": index},
            ]
        events += [
            {
                "type": "message_delta",
                "delta": {"stop_reason": stop, "stop_sequence": None},
                "usage": {"output_tokens": 500},
            },
            {"type": "message_stop"},
        ]
        return "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events)


def _sent(block: dict[str, Any], request: dict[str, Any]) -> dict[str, Any]:
    """Le bloc tel que le modèle l'écrit : outils préfixés, réponse finale rendue par un outil."""
    if block["type"] == "tool_use":
        return block | {"name": PREFIX + block["name"]}
    if ANSWER_TOOL in request["tools"]:
        return {"type": "tool_use", "name": ANSWER_TOOL, "input": json.loads(block["text"])}
    return block


def _simplified(asked: dict[str, Any]) -> dict[str, Any]:
    """Retire ce que Claude Code ajoute autour de nos messages et de nos outils."""
    messages = []
    for message in asked["messages"]:
        if message["role"] == "system":
            continue
        content = message["content"]
        if not isinstance(content, str):
            content = [_block(block) for block in content]
            if len(content) == 1 and content[0]["type"] == "text":
                content = content[0]["text"]
        messages.append({"role": message["role"], "content": content})
    return {
        "model": asked["model"],
        "system": "\n\n".join(block["text"] for block in asked["system"]),
        "output_config": asked["output_config"],
        "tools": {
            tool["name"].removeprefix(PREFIX): tool
            for tool in asked["tools"]
            if tool["name"] not in IGNORED_TOOLS
        },
        "messages": messages,
    }


def _block(block: dict[str, Any]) -> dict[str, Any]:
    block = {key: value for key, value in block.items() if key != "cache_control"}
    if block["type"] == "tool_result" and isinstance(block["content"], list):
        block["content"] = "".join(part["text"] for part in block["content"])
    return block
