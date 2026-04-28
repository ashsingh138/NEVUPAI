from fastapi import FastAPI, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel
import jwt
import sqlite3
import time
import uuid
import json
import logging
import re # Add this to your imports at the top


app = FastAPI(title="NevUp Trading Coach - Memory API")

# Configuration from Hackathon Docs
JWT_SECRET = "97791d4db2aa5f689c3cc39356ce35762f0a73aa70923039d8ef72a2840a1b02"
JWT_ALGORITHM = "HS256"
DB_PATH = "nevup_memory.db"

# Configure structured logging
logging.basicConfig(level=logging.INFO, format='%(message)s')
logger = logging.getLogger("nevup_api")

# --- Pydantic Models for Validation ---
class SessionMemoryPayload(BaseModel):
    summary: str
    metrics: dict
    tags: list[str]
class AuditPayload(BaseModel):
    message: str
# --- Database Dependency ---
def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()

# --- Middleware: Structured Logging & TraceId ---
@app.middleware("http")
async def observability_middleware(request: Request, call_next):
    start_time = time.time()
    trace_id = str(uuid.uuid4())
    request.state.trace_id = trace_id
    
    response = await call_next(request)
    
    latency_ms = int((time.time() - start_time) * 1000)
    
    # Extract userId from state if auth succeeded
    user_id = getattr(request.state, "user_id", "unauthenticated")
    
    # Required structured log format
    log_data = {
        "traceId": trace_id,
        "userId": user_id,
        "latency": latency_ms,
        "statusCode": response.status_code
    }
    logger.info(json.dumps(log_data))
    
    return response

# --- Dependency: JWT Auth & Tenancy Validation ---
def verify_token_and_tenancy(request: Request, userId: str):
    auth_header = request.headers.get("Authorization")
    if not auth_header or not auth_header.startswith("Bearer "):
        raise HTTPException(status_code=401, detail={"error": "Missing or invalid token", "traceId": request.state.trace_id})
    
    token = auth_header.split(" ")[1]
    
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        token_sub = payload.get("sub")
        
        # Enforce Row-Level Tenancy Requirement
        if token_sub != userId:
            raise HTTPException(status_code=403, detail={"error": "Tenant mismatch: token sub does not match path userId", "traceId": request.state.trace_id})
        
        request.state.user_id = token_sub
        return token_sub
    
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail={"error": "Token expired", "traceId": request.state.trace_id})
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail={"error": "Invalid token", "traceId": request.state.trace_id})


# --- Track 2 Memory Contract Endpoints ---

@app.put("/memory/{userId}/sessions/{sessionId}")
def persist_session_memory(userId: str, sessionId: str, payload: SessionMemoryPayload, db: sqlite3.Connection = Depends(get_db), verified_user: str = Depends(verify_token_and_tenancy)):
    """Persists an AI-generated session summary."""
    cursor = db.cursor()
    cursor.execute('''
        INSERT INTO session_memory (sessionId, userId, summary, metrics, tags)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(sessionId) DO UPDATE SET
            summary=excluded.summary,
            metrics=excluded.metrics,
            tags=excluded.tags
    ''', (sessionId, userId, payload.summary, json.dumps(payload.metrics), json.dumps(payload.tags)))
    db.commit()
    return {"status": "success", "sessionId": sessionId}

@app.get("/memory/{userId}/sessions/{sessionId}")
def retrieve_session_memory(userId: str, sessionId: str, db: sqlite3.Connection = Depends(get_db), verified_user: str = Depends(verify_token_and_tenancy)):
    """Retrieves a specific session (Audit endpoint)."""
    cursor = db.cursor()
    cursor.execute("SELECT * FROM session_memory WHERE sessionId = ? AND userId = ?", (sessionId, userId))
    row = cursor.fetchone()
    
    if not row:
        raise HTTPException(status_code=404, detail="Session memory not found")
        
    return {
        "sessionId": row["sessionId"],
        "summary": row["summary"],
        "metrics": json.loads(row["metrics"]),
        "tags": json.loads(row["tags"])
    }

@app.get("/memory/{userId}/context")
def query_memory_context(userId: str, relevantTo: str, db: sqlite3.Connection = Depends(get_db), verified_user: str = Depends(verify_token_and_tenancy)):
    """Queries memory for context based on a behavioral signal."""
    # For now, we will return a simple structure. To make this fully intelligent, 
    # we would normally do a text search or vector search against the 'summary' and 'tags' based on the 'relevantTo' signal.
    cursor = db.cursor()
    cursor.execute("SELECT * FROM session_memory WHERE userId = ? LIMIT 5", (userId,))
    rows = cursor.fetchall()
    
    sessions = []
    for row in rows:
        sessions.append({
            "sessionId": row["sessionId"],
            "summary": row["summary"],
            "metrics": json.loads(row["metrics"]),
            "tags": json.loads(row["tags"])
        })
        
    return {
        "sessions": sessions,
        "patternIds": [] # To be populated by AI evaluation logic later
    }
@app.post("/audit")
def hallucination_audit(payload: AuditPayload, db: sqlite3.Connection = Depends(get_db)):
    """Scans AI output for sessionIds and verifies they actually exist."""
    
    # 1. Regex to find any UUID format in the generated text
    uuid_pattern = re.compile(r'[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}')
    extracted_ids = list(set(uuid_pattern.findall(payload.message)))

    if not extracted_ids:
        return {"auditResults": []}

    # 2. Cross-reference the extracted IDs against our ground-truth database
    cursor = db.cursor()
    placeholders = ','.join(['?'] * len(extracted_ids))
    
    # We query the trades table because it contains the exact seed data
    query = f"SELECT DISTINCT sessionId FROM trades WHERE sessionId IN ({placeholders})"
    cursor.execute(query, extracted_ids)
    
    # Store found IDs in a fast lookup set
    found_ids = {row["sessionId"] for row in cursor.fetchall()}

    # 3. Map the exact strict flags required by the evaluation contract
    results = []
    for session_id in extracted_ids:
        results.append({
            "sessionId": session_id,
            "status": "found" if session_id in found_ids else "not-found"
        })

    return {"auditResults": results}
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)