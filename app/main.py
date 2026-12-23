from fastapi import FastAPI
from app.api.events import router as events_router

app = FastAPI(title="RelayForge API")

app.include_router(events_router)


@app.get("/health")
def health():
    return {"status": "ok"}