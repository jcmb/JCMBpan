"""Log API request content for debugging."""

from __future__ import annotations

import logging

from starlette.requests import Request
from starlette.responses import Response

LOG = logging.getLogger("jcmbpan.web")


async def log_api_requests(request: Request, call_next) -> Response:
    if request.method == "POST" and request.url.path.startswith("/api/"):
        body = await request.body()
        LOG.info(
            "POST %s query=%r content-type=%r content-length=%r body=%r",
            request.url.path,
            request.url.query,
            request.headers.get("content-type"),
            request.headers.get("content-length"),
            body[:2000],
        )

        async def receive():
            return {"type": "http.request", "body": body, "more_body": False}

        request = Request(request.scope, receive)

    response = await call_next(request)

    if request.method == "POST" and request.url.path.startswith("/api/"):
        LOG.info("POST %s -> %s", request.url.path, response.status_code)

    return response
