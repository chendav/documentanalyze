from __future__ import annotations

from fastapi import FastAPI

from src.api.routes import documents, memory, review


def create_app() -> FastAPI:
    app = FastAPI(title="AIInvestment Disclosure Structuring API")
    app.include_router(documents.router, prefix="/api")
    app.include_router(review.router, prefix="/api")
    app.include_router(memory.router, prefix="/api")
    return app


app = create_app()
