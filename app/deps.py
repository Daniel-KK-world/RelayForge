import hashlib
from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.orm import Session
from app.database import SessionLocal
from app.models import Application


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_current_application(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> Application:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or malformed Authorization header",
        )

    api_key = authorization.removeprefix("Bearer ").strip()
    key_hash = hashlib.sha256(api_key.encode()).hexdigest()

    app_row = db.query(Application).filter(Application.api_key_hash == key_hash).first()
    if not app_row:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid API key",
        )
    return app_row