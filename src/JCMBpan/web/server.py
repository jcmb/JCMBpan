"""FastAPI web server for remote JCMBpan UI."""

from __future__ import annotations

import asyncio
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from JCMBpan import __version__
from JCMBpan.config import load_config, save_config
from JCMBpan.service.receiver_service import ReceiverService
from JCMBpan.web.deps import ensure_web_dependencies

STATIC_DIR = Path(__file__).resolve().parent / "static"


def create_app(service: ReceiverService) -> Any:
    ensure_web_dependencies()
    from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
    from fastapi.responses import FileResponse
    from fastapi.staticfiles import StaticFiles
    from pydantic import BaseModel, Field

    app = FastAPI(title="JCMBpan", version=__version__)
    executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="jcmbpan-io")
    loop_holder: dict[str, asyncio.AbstractEventLoop | None] = {"loop": None}
    clients: set[WebSocket] = set()

    class ConnectBody(BaseModel):
        mode: str = Field(pattern="^(serial|tcp)$")
        serial_port: str = ""
        tcp_host: str = "192.168.1.1"
        tcp_port: int = 5017

    class KeyBody(BaseModel):
        key_id: int

    class ConfigBody(BaseModel):
        poll_hz: int | None = Field(default=None, ge=1, le=20)
        debug: bool | None = None
        connection_mode: str | None = None
        serial_port: str | None = None
        tcp_host: str | None = None
        tcp_port: int | None = None

    async def broadcast(event: str, payload: dict[str, Any]) -> None:
        message = {"event": event, **payload}
        dead: list[WebSocket] = []
        for ws in list(clients):
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            clients.discard(ws)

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
    async def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    @app.get("/api/state")
    async def api_state() -> dict[str, Any]:
        return service.snapshot()

    @app.get("/api/ports")
    async def api_ports() -> dict[str, Any]:
        return {"ports": service.list_ports()}

    @app.get("/api/config")
    async def api_config() -> dict[str, Any]:
        return service.get_config()

    @app.post("/api/config")
    async def api_update_config(body: ConfigBody) -> dict[str, Any]:
        return service.update_config(
            poll_hz=body.poll_hz,
            debug=body.debug,
            connection_mode=body.connection_mode,
            serial_port=body.serial_port,
            tcp_host=body.tcp_host,
            tcp_port=body.tcp_port,
        )

    @app.post("/api/connect")
    async def api_connect(body: ConnectBody) -> dict[str, Any]:
        if service.connected:
            raise HTTPException(status_code=409, detail="Already connected")
        loop = asyncio.get_running_loop()
        try:
            if body.mode == "serial":
                await loop.run_in_executor(executor, lambda: service.connect_serial(body.serial_port))
            else:
                await loop.run_in_executor(
                    executor,
                    lambda: service.connect_tcp(body.tcp_host, body.tcp_port),
                )
        except RuntimeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return service.snapshot()

    @app.post("/api/disconnect")
    async def api_disconnect() -> dict[str, Any]:
        loop = asyncio.get_running_loop()
        farewell = await loop.run_in_executor(executor, service.disconnect)
        return {"farewell": farewell, "state": service.snapshot()}

    @app.post("/api/key")
    async def api_key(body: KeyBody) -> dict[str, Any]:
        if not service.connected:
            raise HTTPException(status_code=409, detail="Not connected")
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(executor, lambda: service.send_key(body.key_id))
        return service.snapshot()

    @app.post("/api/power")
    async def api_power() -> dict[str, Any]:
        if not service.connected:
            raise HTTPException(status_code=409, detail="Not connected")
        loop = asyncio.get_running_loop()
        farewell = await loop.run_in_executor(executor, service.send_power)
        return {"farewell": farewell, "state": service.snapshot()}

    @app.websocket("/ws")
    async def websocket_endpoint(websocket: WebSocket) -> None:
        await websocket.accept()
        clients.add(websocket)
        await websocket.send_json({"event": "snapshot", "snapshot": service.snapshot()})
        try:
            while True:
                await websocket.receive_text()
        except WebSocketDisconnect:
            pass
        finally:
            clients.discard(websocket)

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
    print(f"JCMBpan {__version__} web UI at http://{bind_host}:{bind_port}/")
    if bind_host in ("0.0.0.0", "::"):
        print("Listening on all interfaces — only use on trusted networks.")
    uvicorn.run(app, host=bind_host, port=bind_port, log_level="info")
