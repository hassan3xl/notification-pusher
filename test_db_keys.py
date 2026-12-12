import os
from sqlalchemy import create_engine, text

db_url = os.getenv("DATABASE_URL")
if not db_url:
    raise RuntimeError("Set DATABASE_URL before running this script.")

engine = create_engine(db_url)
with engine.connect() as conn:
    res = conn.execute(text("SELECT id, key_prefix, name, source_app, is_active FROM api_keys"))
    for row in res:
        print(row)
