"""Create the AyakoDev HTTP application."""

from pathlib import Path

from fastapi import FastAPI
from pydantic import BaseModel, ConfigDict, Field

from .contracts import FaultConfig
from .graph import run_request
from .test_registry import TestRegistry


class RunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_query: str
    fault_config: FaultConfig
    selected_tests: list[str] = Field(default_factory=list)
    request_id: str | None = None


def build_app(
    cat_python: str | Path | None = None,
    repo_root: str | Path | None = None,
    *,
    max_retries: int = 1,
    registry: TestRegistry | None = None,
) -> FastAPI:
    app = FastAPI()

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/run")
    def run(request: RunRequest) -> dict:
        return run_request(
            request.user_query,
            request.fault_config,
            selected_tests=request.selected_tests,
            request_id=request.request_id,
            cat_python=cat_python,
            repo_root=repo_root,
            max_retries=max_retries,
            registry=registry,
        )

    return app
