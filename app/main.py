from fastapi import FastAPI

app = FastAPI(title="RelayForge API")

@app.get("/health")
def health():
    return {"status": "ok"}