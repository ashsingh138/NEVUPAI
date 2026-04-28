import sqlite3
import json
import os

DB_PATH = "nevup_memory.db"
SEED_FILE = "nevup_seed_dataset.json"

def setup_database():
    """Creates the SQLite database and necessary tables."""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    # Table 1: Read-Only Seed Data (Exactly matching Canonical Trade Schema)
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS trades (
            tradeId TEXT PRIMARY KEY,
            userId TEXT NOT NULL,
            asset TEXT NOT NULL,
            assetClass TEXT NOT NULL,
            direction TEXT NOT NULL,
            entryPrice REAL NOT NULL,
            exitPrice REAL,
            quantity REAL NOT NULL,
            entryAt TEXT NOT NULL,
            exitAt TEXT,
            status TEXT NOT NULL,
            planAdherence INTEGER,
            emotionalState TEXT,
            entryRationale TEXT,
            sessionId TEXT NOT NULL
        )
    ''')

    # Table 2: AI Memory Contract (For Track 2's specific requirements)
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS session_memory (
            sessionId TEXT PRIMARY KEY,
            userId TEXT NOT NULL,
            summary TEXT NOT NULL,
            metrics JSON NOT NULL,
            tags JSON NOT NULL
        )
    ''')

    # Index for the anti-hallucination audit (fast lookups)
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_session_id ON session_memory(sessionId)')
    
    conn.commit()
    return conn

def seed_data(conn):
    """Loads the nested JSON and flattens it into the relational trades table."""
    cursor = conn.cursor()
    
    # Check if we already seeded to prevent duplication on restart
    cursor.execute('SELECT COUNT(*) FROM trades')
    if cursor.fetchone()[0] > 0:
        print("Database already seeded. Skipping ingestion.")
        return

    if not os.path.exists(SEED_FILE):
        print(f"Error: {SEED_FILE} not found. Please ensure it's in the root directory.")
        return

    with open(SEED_FILE, 'r') as f:
        raw_json = json.load(f)

    trader_profiles = []
    
    # Dynamically find the array containing the actual trade/session data
    if isinstance(raw_json, dict):
        for key, value in raw_json.items():
            # Skip the labels and metadata
            if key in ["meta", "groundTruthLabels"]:
                continue
            
            # Find the list that actually contains nested sessions
            if isinstance(value, list) and len(value) > 0 and isinstance(value[0], dict):
                if 'sessions' in value[0] or 'trades' in value[0]:
                    trader_profiles = value
                    
                    break
    elif isinstance(raw_json, list):
        trader_profiles = raw_json

    if not trader_profiles:
        print("Error: Could not locate the trader profiles array in the JSON.")
        return

    # Flatten the nested JSON (Traders -> Sessions -> Trades)
    trades_to_insert = []
    
    for trader in trader_profiles:
        user_id = trader.get('userId')
        
        for session in trader.get('sessions', []):
            session_id = session.get('sessionId')
            
            for trade in session.get('trades', []):
                trades_to_insert.append((
                    trade.get('tradeId'),
                    user_id,
                    trade.get('asset'),
                    trade.get('assetClass'),
                    trade.get('direction'),
                    trade.get('entryPrice'),
                    trade.get('exitPrice'),
                    trade.get('quantity'),
                    trade.get('entryAt'),
                    trade.get('exitAt'),
                    trade.get('status'),
                    trade.get('planAdherence'),
                    trade.get('emotionalState'),
                    trade.get('entryRationale'),
                    session_id
                ))

    # Bulk insert for performance
    cursor.executemany('''
        INSERT INTO trades (
            tradeId, userId, asset, assetClass, direction, entryPrice, 
            exitPrice, quantity, entryAt, exitAt, status, planAdherence, 
            emotionalState, entryRationale, sessionId
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    ''', trades_to_insert)

    conn.commit()
    print(f"Successfully seeded {len(trades_to_insert)} trades into the database.")

if __name__ == "__main__":
    print("Initializing database...")
    db_conn = setup_database()
    seed_data(db_conn)
    db_conn.close()
    print("Setup complete.")