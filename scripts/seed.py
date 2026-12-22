import hashlib
import uuid
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.database import SessionLocal
from app.models import Application

API_KEY = "rf_live_testkey123"

db = SessionLocal()
try:
    existing = db.query(Application).first()
    if existing:
        print(f"Application already exists: id={existing.id}")
        print(f"Use this key: {API_KEY}")
    else:
        app_row = Application(
            id=uuid.uuid4(),
            name="Test Producer",
            api_key_prefix=API_KEY[:12],
            api_key_hash=hashlib.sha256(API_KEY.encode()).hexdigest(),
        )
        db.add(app_row)
        db.commit()
        db.refresh(app_row)
        print(f"Created Application: id={app_row.id}")
        print(f"API key (save it): {API_KEY}")
finally:
    db.close()