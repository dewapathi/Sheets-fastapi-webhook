import os
from typing import Dict, List, Optional
from fastapi import FastAPI, Header, HTTPException, Request
from pydantic import BaseModel
from dotenv import load_dotenv
from db_utils import get_engine, upsert_rows

load_dotenv()

DB_URL = os.getenv("DB_URL")
TARGET_TABLE = os.getenv("TARGET_TABLE", "sheet_data")
KEY_COLUMNS = [c.strip() for c in os.getenv("KEY_COLUMNS", "").split(",") if c.strip()]
WEBHOOK_TOKEN = os.getenv("WEBHOOK_TOKEN", "")

if not DB_URL:
    raise RuntimeError("DB_URL missing in .env")

engine = get_engine(DB_URL)
app = FastAPI(title="Sheets→MySQL (FastAPI)")

class WebhookBody(BaseModel):
    sheetId: Optional[str] = None
    worksheet: Optional[str] = None
    keyColumns: Optional[List[str]] = None
    rows: List[Dict[str, str]]

@app.get("/healthz")
def health():
    return {"ok": True}

@app.post("/sheets/webhook")
async def sheets_webhook(request: Request, x_token: str = Header(default="")):
    if not WEBHOOK_TOKEN:
        raise HTTPException(500, "Server WEBHOOK_TOKEN not configured")

    if x_token != WEBHOOK_TOKEN:
        raise HTTPException(401, "Invalid token")

    body = await request.body()
    try:
        payload = WebhookBody.model_validate_json(body)
    except Exception as e:
        raise HTTPException(400, f"Invalid JSON: {e}")

    affected = upsert_rows(
        engine,
        TARGET_TABLE,
        payload.keyColumns or KEY_COLUMNS or ["row_number"],
        payload.rows,
    )
    return {"ok": True, "upserted_or_updated": affected}
