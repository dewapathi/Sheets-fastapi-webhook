Sheets → FastAPI → MySQL (Real-Time)
============================================

This service listens for Google Sheets edits and upserts the changed rows into MySQL in real time via a FastAPI webhook.

New developers: follow the steps below end-to-end.


0) Prerequisites
----------------
- Python 3.10+
- MySQL 8+ (Docker or native)
- Postman (optional, for testing)
- ngrok (to expose your local FastAPI publicly so Google Sheets can reach it)
- VS Code (optional but recommended)


1) Project Setup
----------------
# Clone your repo (example)
cd SHEET-TO-MYSQL

# Create a virtual environment
python -m venv .venv
# macOS/Linux:
source .venv/bin/activate
# Windows (PowerShell):
# .\.venv\Scripts\Activate.ps1

# Install dependencies
# (Direct install; includes what we use + the libs you asked to include)
pip install FastAPI uvicorn SQLAlchemy PyMySQL python-dotenv pydantic gspread google-auth google-auth-oauthlib

# Alternatively, if the repo contains requirements.txt:
# pip install -r requirements.txt


2) MySQL
--------
Option A) Docker (quickest)
    docker run --name mysql8 \
      -e MYSQL_ROOT_PASSWORD=pass \
      -e MYSQL_DATABASE=your_db \
      -p 3306:3306 -d mysql:8

Option B) Native (example SQL)
    CREATE DATABASE your_db CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
    CREATE USER 'appuser'@'%' IDENTIFIED BY 'apppass';
    GRANT ALL PRIVILEGES ON your_db.* TO 'appuser'@'%';
    FLUSH PRIVILEGES;


3) Configuration (.env)
-----------------------
Create a file named .env at the project root with these values (edit for your machine):

DB_URL=mysql+pymysql://root:pass@localhost:3306/your_db
TARGET_TABLE=sheet_data
# Comma-separated list of one or more columns that uniquely identify a row.
# Use 'id' if your sheet has an id column, otherwise switch to row_number.
KEY_COLUMNS=id
# Simple request auth. Every request must include header: X-Token: <value below>
WEBHOOK_TOKEN=dev_local_token


4) Run the API
--------------
# From the project root
uvicorn app:app --reload --port 8000

# Health check (should return {"ok": true})
curl http://localhost:8000/healthz


5) Local Test with Postman (or curl)
------------------------------------
POST http://localhost:8000/sheets/webhook
Headers:
  Content-Type: application/json
  X-Token: dev_local_token
Body (raw JSON):
{
  "sheetId": "dummy",
  "worksheet": "Sheet1",
  "keyColumns": ["id"],
  "rows": [
    { "id": "1", "name": "Alice", "email": "alice@example.com", "amount": "100.50" },
    { "id": "2", "name": "Bob",   "email": "bob@example.com",   "amount": "79" }
  ]
}

# Verify rows in DB
SELECT * FROM sheet_data ORDER BY id;


6) Expose the API with ngrok (required for Google Sheets)
---------------------------------------------------------
# Install ngrok if needed, then authenticate once:
ngrok config add-authtoken YOUR_NGROK_AUTHTOKEN

# Start a tunnel to your local FastAPI
ngrok http 8000

You will get an HTTPS URL like:
  https://<subdomain>.ngrok-free.app  ->  http://localhost:8000

Verify through ngrok:
  curl https://<subdomain>.ngrok-free.app/healthz   # → {"ok": true}


7) Connect Google Sheets (Apps Script)
--------------------------------------
Open your Google Sheet:
  Extensions → Apps Script → create a new script file (Code.gs) with this content:

---- CUT HERE (Code.gs) ----
const CONFIG = {
  WEBHOOK_URL: 'https://<subdomain>.ngrok-free.app/sheets/webhook', // ngrok URL + path
  WEBHOOK_TOKEN: 'dev_local_token',       // must match .env
  HEADER_ROW: 1,
  KEY_COLUMNS: ['id']                      // or ['row_number'] if no natural key
};

/** Installable trigger handler */
function onEditInstallable(e) {
  try { handleEdit(e); } catch (err) { console.error(err); }
}

function handleEdit(e) {
  if (!e || !e.range) return;
  const sheet = e.range.getSheet();
  const wsName = sheet.getName();
  const rStart = e.range.getRow();
  const rCount = e.range.getNumRows();

  const lastCol = sheet.getLastColumn();
  const headers = sheet.getRange(CONFIG.HEADER_ROW, 1, 1, lastCol).getValues()[0];

  const rows = [];
  for (let i = 0; i < rCount; i++) {
    const rowIdx = rStart + i;
    if (rowIdx <= CONFIG.HEADER_ROW) continue;
    const values = sheet.getRange(rowIdx, 1, 1, lastCol).getValues()[0];
    const obj = {};
    headers.forEach((h, j) => { if (!h) return; obj[String(h)] = values[j] == null ? '' : String(values[j]); });

    # Fallback key if no 'id' column:
    # obj['row_number'] = String(rowIdx);

    rows.push(obj);
  }
  if (!rows.length) return;

  const payload = {
    sheetId: SpreadsheetApp.getActiveSpreadsheet().getId(),
    worksheet: wsName,
    keyColumns: CONFIG.KEY_COLUMNS,
    rows
  };

  const params = {
    method: 'post',
    contentType: 'application/json',
    payload: JSON.stringify(payload),
    headers: { 'X-Token': CONFIG.WEBHOOK_TOKEN },
    muteHttpExceptions: true
  };
  const res = UrlFetchApp.fetch(CONFIG.WEBHOOK_URL, params);
  console.log(res.getResponseCode(), res.getContentText());
}
---- CUT HERE ----

Add a trigger in Apps Script:
  Triggers → Add Trigger
    Function: onEditInstallable
    Event source: From spreadsheet
    Event type: On edit
Authorize when prompted.

Test: edit any data cell in the sheet (non-header). FastAPI should log a POST and the row should appear/update in MySQL.


8) Choosing a Primary Key
-------------------------
Preferred: a stable unique column like 'id'. Set KEY_COLUMNS=id in .env and in Apps Script set KEY_COLUMNS: ['id'].
No natural key? Use row_number:
  .env -> KEY_COLUMNS=row_number
  Apps Script -> KEY_COLUMNS: ['row_number'] and uncomment obj['row_number'] in Code.gs.


9) Troubleshooting
------------------
- 401 Invalid token: The header X-Token must equal WEBHOOK_TOKEN in .env; restart FastAPI after editing .env.
- 400 Invalid JSON: In Postman, Body must be raw → JSON. Apps Script sends JSON by default.
- Nothing in DB: Check FastAPI logs; verify MySQL credentials and that TARGET_TABLE is correct.
- New columns: The service auto-adds any missing columns as VARCHAR(255). Check DESCRIBE <table>.
- ngrok URL changed: Restarting ngrok gives a new URL; update the Apps Script WEBHOOK_URL.


10) Notes on Dependencies
-------------------------
We install:
- FastAPI, uvicorn, pydantic → the web API
- SQLAlchemy, PyMySQL → MySQL access
- python-dotenv → loads .env
- gspread, google-auth, google-auth-oauthlib → included for future optional polling/backfill scripts that read Sheets directly

Your requested direct install command (works too):
pip install SQLAlchemy PyMySQL gspread google-auth google-auth-oauthlib python-dotenv
(If using the webhook API, also ensure FastAPI, uvicorn, pydantic are installed as shown above.)
