import hashlib
import secrets
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.database import SessionLocal
from app.models import Application

db = SessionLocal()
try:
    existing = db.query(Application).first()
    if existing:
        print(f"Application already exists: id={existing.id}")
        print("(API key was printed when the application was first created.)")
    else:
        api_key = f"rf_live_{secrets.token_hex(16)}"   # random, one-time display
        app_row = Application(
            id=uuid.uuid4(),
            name="Test Producer",
            api_key_prefix=api_key[:12],
            api_key_hash=hashlib.sha256(api_key.encode()).hexdigest(),
        )
        db.add(app_row)
        db.commit()
        db.refresh(app_row)
        print(f"Created Application: id={app_row.id}")
        print(f"API key (save it now — you won't see it again): {api_key}")
finally:
    db.close()