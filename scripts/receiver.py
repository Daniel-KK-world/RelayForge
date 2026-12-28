import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi import FastAPI, Request

app = FastAPI()


@app.post("/hook")
async def hook(request: Request):
    await request.body()
    return {"ok": True}


@app.get("/health")
def health():
    return {"status": "ok"}