from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .db import init_db
from .routers import (
    auth_router,
    executor_router,
    harness_router,
    integrations_router,
    intents_router,
    projects_router,
    repo_external_router,
    tasks_router,
)

app = FastAPI(title="HarnessHub Control Plane", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:4173",
        "http://127.0.0.1:4173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def startup() -> None:
    try:
        init_db()
    except Exception:
        pass


app.include_router(auth_router)
app.include_router(projects_router)
app.include_router(repo_external_router)
app.include_router(harness_router)
app.include_router(intents_router)
app.include_router(tasks_router)
app.include_router(executor_router)
app.include_router(integrations_router)

