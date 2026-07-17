import uvicorn
from fastapi import FastAPI

from app.config import Environment, get_settings
from app.api import router
from app.schemas import HealthResponse

app = FastAPI(title="Consulting Lifecycle Platform", version="1.0.0")
app.include_router(router)


@app.get(
    "/health",
    response_model=HealthResponse,
    summary="Service health check",
    description="Returns a lightweight process-level health signal without querying PostgreSQL.",
    responses={200: {"description": "The API process is healthy."}},
)
async def health() -> HealthResponse:
    return HealthResponse(status="ok")


def run() -> None:
    settings = get_settings()
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=settings.port,
        reload=False,
        workers=settings.web_concurrency if settings.env == Environment.PRODUCTION else 1,
    )


if __name__ == "__main__":
    run()
