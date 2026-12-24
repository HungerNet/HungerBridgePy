"""Checks what a real server sends against HungerBridge's ``api/openapi.yaml`` (HB_OPENAPI)."""

from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import urlparse

import requests
import yaml
from jsonschema import Draft202012Validator

from hungerbridge import stream


def _closed(node):
    """A copy in which an object schema allows only the properties it describes, unless it says otherwise."""
    if isinstance(node, dict):
        out = {key: _closed(value) for key, value in node.items()}
        if isinstance(node.get("properties"), dict) and "additionalProperties" not in node:
            out["additionalProperties"] = False
        return out
    return [_closed(item) for item in node] if isinstance(node, list) else node


class Spec:
    def __init__(self, path: str):
        self.document = _closed(yaml.safe_load(Path(path).read_text(encoding="utf-8")))
        #: What has been checked: ``GET /ping 200`` or ``/server/events player_join``.
        self.seen = set()
        self.problems = []

    def _resolve(self, node):
        while isinstance(node, dict) and "$ref" in node:
            target = self.document
            for key in node["$ref"][2:].split("/"):
                target = target[key]
            node = target
        return node

    def _check(self, what: str, schema: dict, value) -> None:
        self.seen.add(what)
        validator = Draft202012Validator({**schema, "components": self.document["components"]})
        for error in validator.iter_errors(value):
            self.problems.append(f"{what}: {error.json_path}: {error.message[:300]} in {json.dumps(value)[:300]}")

    def checkResponse(self, method: str, path: str, status: int, content_type: str, body) -> None:
        if path.startswith("/pickup/"):
            path = "/pickup/{id}"
        operation = self.document["paths"].get(path, {}).get(method.lower())
        if operation is None:
            response = {"$ref": "#/components/responses/Error"}  # an unknown endpoint
        else:
            response = operation["responses"].get(str(status)) or operation["responses"]["default"]
        content = self._resolve(response)["content"]
        media = content_type.split(";")[0].strip()
        if media not in content:
            self.problems.append(f"{method} {path} {status}: undocumented content type {content_type!r}")
        elif media == "application/json":
            self._check(f"{method} {path} {status}", content[media]["schema"], body())

    def checkEvent(self, path: str, event: str, data: str) -> None:
        events = self.document["paths"][path]["get"]["responses"]["200"]["content"]["text/event-stream"]["x-events"]
        if event not in events:
            self.problems.append(f"{path}: undocumented event {event}")
        else:
            self._check(f"{path} {event}", events[event], json.loads(data))

    def install(self, monkeypatch) -> None:
        """Check every response and stream event from now on."""
        send = requests.Session.send
        events = stream.Stream._events

        def checkedSend(session, request, **kwargs):
            response = send(session, request, **kwargs)
            self.checkResponse(request.method, urlparse(request.url).path, response.status_code,
                               response.headers.get("Content-Type", ""), response.json)
            return response

        def checkedEvents(self_, response):
            for event in events(self_, response):
                self.checkEvent(self_.path, event.event, event.data)
                yield event

        monkeypatch.setattr(requests.Session, "send", checkedSend)
        monkeypatch.setattr(stream.Stream, "_events", checkedEvents)
