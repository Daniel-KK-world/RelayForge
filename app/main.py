from fastapi import FastAPI
from app.api.events import router as events_router
from app.api.endpoints import router as endpoints_router
from app.api.deliveries import router as deliveries_router
from app.api.metrics import router as metrics_router

app = FastAPI(title="RelayForge API")

app.include_router(events_router)
app.include_router(endpoints_router)
app.include_router(deliveries_router)
app.include_router(metrics_router)


@app.get("/health")
def health():
    return {"status": "ok"}