"""FastAPI application entrypoint with layered routers, timing & telemetry middleware, and web UI."""

from contextlib import asynccontextmanager
import threading
import time

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.config import BASE_DIR, settings
from app.database import init_db
from app.routers import foods, logs, meal_plan, predict, system


class RequestTelemetry:
    """Thread-safe lightweight HTTP latency counter for `/api/v1/metrics`."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._api_requests = 0
        self._total_latency_ms = 0.0

    def record(self, path: str, elapsed_ms: float) -> None:
        if not path.startswith("/api/"):
            return
        with self._lock:
            self._api_requests += 1
            self._total_latency_ms += elapsed_ms

    def snapshot(self) -> dict[str, float | int]:
        with self._lock:
            avg_ms = (
                self._total_latency_ms / self._api_requests if self._api_requests > 0 else 0.0
            )
            return {
                "api_requests": self._api_requests,
                "avg_latency_ms": round(avg_ms, 2),
            }


request_telemetry = RequestTelemetry()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title=settings.APP_TITLE,
    version=settings.APP_VERSION,
    description=(
        "Personalized Calorie & Weight Analytics Engine featuring Day-by-Day Dynamic "
        "Metabolic Simulation, Residual Bias Calibration, SciPy HiGHS Two-Stage Linear "
        "Programming Meal Optimization, and Two-Tier TTL Caching."
    ),
    lifespan=lifespan,
)


@app.middleware("http")
async def add_process_time_header(request: Request, call_next):
    start = time.perf_counter()
    response = await call_next(request)
    elapsed_ms = (time.perf_counter() - start) * 1000.0
    request_telemetry.record(request.url.path, elapsed_ms)
    response.headers["X-Process-Time-Ms"] = f"{elapsed_ms:.2f}"
    return response


app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))

app.include_router(predict.router)
app.include_router(logs.router)
app.include_router(meal_plan.router)
app.include_router(foods.router)
app.include_router(system.router)


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def render_dashboard(request: Request):
    return templates.TemplateResponse(request, "index.html")
