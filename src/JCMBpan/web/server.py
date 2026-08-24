"""FastAPI web server for remote JCMBpan UI."""

from __future__ import annotations

import asyncio
import json
import logging
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from JCMBpan import __version__
from JCMBpan.config import load_config, save_config
from JCMBpan.service.receiver_service import ReceiverService
from JCMBpan.web.deps import ensure_web_dependencies
from JCMBpan.web.query_params import optional_str, parse_bool, parse_int
from JCMBpan.web.request_log import log_api_requests

STATIC_DIR = Path(__file__).resolve().parent / "static"
LOG = logging.getLogger("jcmbpan.web")
NO_CACHE = {"Cache-Control": "no-store, must-revalidate"}
SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}
SSE_KEEPALIVE_S = 25.0


def _asset_version(filename: str) -> str:
    path = STATIC_DIR / filename
    try:
        return str(int(path.stat().st_mtime))
    except OSError:
        return __version__.replace(".", "")


def _render_index_html() -> str:
    html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    return (
        html.replace("__STYLE_V__", _asset_version("style.css"))
        .replace("__APP_V__", _asset_version("app.js"))
        .replace("__VERSION__", __version__)
    )


def create_app(service: ReceiverService) -> Any:
    ensure_web_dependencies()
    from fastapi import FastAPI, HTTPException
    from fastapi.exceptions import RequestValidationError
    from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
    from starlette.requests import Request

    app = FastAPI(title="JCMBpan", version=__version__)
    app.middleware("http")(log_api_requests)

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(req: Request, exc: RequestValidationError) -> JSONResponse:
        body = await req.body()
        LOG.error(
            "422 validation POST %s query=%r content-type=%r body=%r errors=%s",
            req.url.path,
            req.url.query,
            req.headers.get("content-type"),
            body[:2000],
            exc.errors(),
        )
        return JSONResponse(status_code=422, content={"detail": exc.errors()})

    @app.exception_handler(HTTPException)
    async def http_exception_handler(req: Request, exc: HTTPException) -> JSONResponse:
        if exc.status_code == 422:
            body = await req.body()
            LOG.error(
                "422 response POST %s query=%r content-type=%r body=%r detail=%r",
                req.url.path,
                req.url.query,
                req.headers.get("content-type"),
                body[:2000],
                exc.detail,
            )
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})
    executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="jcmbpan-io")
    loop_holder: dict[str, asyncio.AbstractEventLoop | None] = {"loop": None}
    sse_clients: list[asyncio.Queue[str]] = []

    async def broadcast(event: str, payload: dict[str, Any]) -> None:
        message = json.dumps({"event": event, **payload}, separators=(",", ":"))
        dead: list[asyncio.Queue[str]] = []
        for queue in list(sse_clients):
            try:
                queue.put_nowait(message)
            except asyncio.QueueFull:
                try:
                    queue.get_nowait()
                    queue.put_nowait(message)
                except Exception:
                    dead.append(queue)
        for queue in dead:
            try:
                sse_clients.remove(queue)
            except ValueError:
                pass

    def on_service_event(event: str, payload: dict[str, Any]) -> None:
        loop = loop_holder["loop"]
        if loop is None or not loop.is_running():
            return
        asyncio.run_coroutine_threadsafe(broadcast(event, payload), loop)

    service.subscribe(on_service_event)

    @app.on_event("startup")
    async def _startup() -> None:
        loop_holder["loop"] = asyncio.get_running_loop()

    @app.on_event("shutdown")
    async def _shutdown() -> None:
        service.shutdown()
        executor.shutdown(wait=False, cancel_futures=True)

    @app.get("/")
    async def index() -> HTMLResponse:
        return HTMLResponse(_render_index_html(), headers=NO_CACHE)

    @app.get("/static/{filename}")
    async def static_asset(filename: str) -> FileResponse:
        if filename not in {"app.js", "style.css"}:
            raise HTTPException(status_code=404, detail="Not found")
        path = STATIC_DIR / filename
        if not path.is_file():
            raise HTTPException(status_code=404, detail="Not found")
        media = "text/javascript" if filename.endswith(".js") else "text/css"
        return FileResponse(path, media_type=media, headers=NO_CACHE)

    @app.get("/api/state")
    async def api_state() -> dict[str, Any]:
        return service.snapshot()

    @app.get("/api/events")
    async def api_events() -> StreamingResponse:
        queue: asyncio.Queue[str] = asyncio.Queue(maxsize=64)
        sse_clients.append(queue)

        async def event_stream():
            try:
                initial = json.dumps(
                    {"event": "snapshot", "snapshot": service.snapshot()},
                    separators=(",", ":"),
                )
                yield f"data: {initial}\n\n"
                while True:
                    try:
                        data = await asyncio.wait_for(queue.get(), timeout=SSE_KEEPALIVE_S)
                    except asyncio.TimeoutError:
                        yield ": keepalive\n\n"
                        continue
                    yield f"data: {data}\n\n"
            finally:
                try:
                    sse_clients.remove(queue)
                except ValueError:
                    pass

        return StreamingResponse(event_stream(), media_type="text/event-stream", headers=SSE_HEADERS)

    @app.get("/api/ports")
    async def api_ports() -> dict[str, Any]:
        return {"ports": service.list_ports()}

    @app.get("/api/config")
    async def api_config() -> dict[str, Any]:
        return service.get_config()

    @app.get("/api/version")
    async def api_version() -> dict[str, str]:
        return {"version": __version__}

    @app.post("/api/config")
    async def api_update_config(
        poll_hz: str = "",
        debug: str = "",
        connection_mode: str = "",
        serial_port: str = "",
        tcp_host: str = "",
        tcp_port: str = "",
    ) -> dict[str, Any]:
        LOG.info(
            "api_update_config poll_hz=%r debug=%r connection_mode=%r tcp_host=%r tcp_port=%r",
            poll_hz,
            debug,
            connection_mode,
            tcp_host,
            tcp_port,
        )
        return service.update_config(
            poll_hz=parse_int(poll_hz, "poll_hz", minimum=1, maximum=20),
            debug=parse_bool(debug),
            connection_mode=optional_str(connection_mode),
            serial_port=optional_str(serial_port),
            tcp_host=optional_str(tcp_host),
            tcp_port=parse_int(tcp_port, "tcp_port", minimum=1, maximum=65535),
        )

    @app.post("/api/connect")
    async def api_connect(
        mode: str = "",
        serial_port: str = "",
        tcp_host: str = "",
        tcp_port: str = "",
        poll_hz: str = "",
    ) -> dict[str, Any]:
        if service.connected:
            raise HTTPException(status_code=409, detail="Already connected")

        hz = parse_int(poll_hz, "poll_hz", minimum=1, maximum=20)
        if hz is not None:
            service.update_config(poll_hz=hz)

        LOG.info(
            "api_connect mode=%r serial_port=%r tcp_host=%r tcp_port=%r poll_hz=%r",
            mode,
            serial_port,
            tcp_host,
            tcp_port,
            hz if hz is not None else service.get_config().get("poll_hz"),
        )

        connect_mode = optional_str(mode)
        if not connect_mode:
            raise HTTPException(status_code=400, detail="mode is required (serial or tcp)")
        if connect_mode not in ("serial", "tcp"):
            raise HTTPException(status_code=400, detail="mode must be serial or tcp")

        loop = asyncio.get_running_loop()
        try:
            if connect_mode == "serial":
                port = optional_str(serial_port) or ""
                LOG.info("Connecting serial %s", port)
                await loop.run_in_executor(executor, lambda p=port: service.connect_serial(p))
            else:
                host = optional_str(tcp_host) or ""
                port_num = parse_int(tcp_port, "tcp_port", minimum=1, maximum=65535)
                if not host:
                    raise HTTPException(status_code=400, detail="tcp_host is required")
                if port_num is None:
                    raise HTTPException(status_code=400, detail="tcp_port is required")
                LOG.info("Connecting TCP %s:%s", host, port_num)
                await loop.run_in_executor(
                    executor,
                    lambda h=host, p=int(port_num): service.connect_tcp(h, p),
                )
        except HTTPException:
            raise
        except (RuntimeError, ValueError, OSError) as exc:
            LOG.warning("Connect failed: %s", exc)
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return service.snapshot()

    @app.post("/api/disconnect")
    async def api_disconnect() -> dict[str, Any]:
        loop = asyncio.get_running_loop()
        farewell = await loop.run_in_executor(executor, service.disconnect)
        return {"farewell": farewell, "state": service.snapshot()}

    @app.post("/api/key")
    async def api_key(key_id: str = "") -> dict[str, Any]:
        if not service.connected:
            raise HTTPException(status_code=409, detail="Not connected")
        key = parse_int(key_id, "key_id", minimum=0, maximum=65535)
        if key is None:
            raise HTTPException(status_code=400, detail="key_id is required")
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(executor, lambda: service.send_key(key))
        return service.snapshot()

    @app.post("/api/power")
    async def api_power() -> dict[str, Any]:
        if not service.connected:
            raise HTTPException(status_code=409, detail="Not connected")
        loop = asyncio.get_running_loop()
        farewell = await loop.run_in_executor(executor, service.send_power)
        return {"farewell": farewell, "state": service.snapshot()}

    return app


def run_web(*, host: str | None = None, port: int | None = None, debug: bool = False) -> None:
    ensure_web_dependencies()

    import uvicorn

    cfg = load_config()
    bind_host = host if host is not None else str(cfg.get("web_host", "0.0.0.0"))
    bind_port = port if port is not None else int(cfg.get("web_port", 7010))
    if host is not None or port is not None:
        merged = load_config()
        if host is not None:
            merged["web_host"] = bind_host
        if port is not None:
            merged["web_port"] = bind_port
        save_config(merged)

    service = ReceiverService(debug=debug)
    app = create_app(service)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s:%(name)s:%(message)s")
    LOG.setLevel(logging.INFO)
    print(f"JCMBpan {__version__} web UI at http://{bind_host}:{bind_port}/")
    if bind_host in ("0.0.0.0", "::"):
        print("Listening on all interfaces — only use on trusted networks.")
    uvicorn.run(app, host=bind_host, port=bind_port, log_level="info")
