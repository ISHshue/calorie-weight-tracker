"""FastAPI application entrypoint with layered routers, timing middleware, and web UI."""

from contextlib import asynccontextmanager
import time

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.config import BASE_DIR, settings
from app.database import init_db
from app.routers import foods, logs, meal_plan, predict, system


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title=settings.APP_TITLE,
    version=settings.APP_VERSION,
    description=(
        "Personalized Calorie & Weight Analytics Engine featuring Day-by-Day Dynamic "
        "Metabolic Simulation, Residual Bias Calibration, SciPy HiGHS Linear Programming "
        "Meal Optimization, and Two-Tier TTL Caching."
    ),
    lifespan=lifespan,
)


@app.middleware("http")
async def add_process_time_header(request: Request, call_next):
    start = time.perf_counter()
    response = await call_next(request)
    elapsed_ms = (time.perf_counter() - start) * 1000.0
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
