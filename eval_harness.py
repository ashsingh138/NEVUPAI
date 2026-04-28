import json
import os
import re
import time
from datetime import datetime
from dotenv import load_dotenv
import google.generativeai as genai
from sklearn.metrics import classification_report

# -------------------------------
# CONFIG
# -------------------------------
load_dotenv()

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
if GEMINI_API_KEY:
    genai.configure(api_key=GEMINI_API_KEY)

MODEL_NAME = "gemini-2.5-flash-lite"

SEED_FILE = "nevup_seed_dataset.json"
CACHE_FILE = "eval_cache.json"
OUTPUT_FILE = "evaluation_report.json"

PATHOLOGIES = [
    "revenge_trading", "overtrading", "fomo_entries",
    "plan_non_adherence", "premature_exit", "loss_running",
    "session_tilt", "time_of_day_bias", "position_sizing_inconsistency"
]

# -------------------------------
# UTIL
# -------------------------------
def load_cache():
    if os.path.exists(CACHE_FILE):
        return json.load(open(CACHE_FILE))
    return {}

def save_cache(cache):
    json.dump(cache, open(CACHE_FILE, "w"), indent=2)

def extract_json(text):
    text = re.sub(r"```json|```", "", text).strip()
    try:
        return json.loads(text)
    except:
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if match:
            try:
                return json.loads(match.group())
            except:
                pass
    return None

# -------------------------------
# RULE-BASED ENGINE (STRONG)
def detect_time_bias(sessions):
    hour_perf = {}

    for s in sessions:
        for t in s.get("trades", []):
            if t.get("entryAt") and t.get("pnl") is not None:
                hour = datetime.fromisoformat(t["entryAt"].replace("Z","")).hour
                hour_perf.setdefault(hour, []).append(t["pnl"])

    if len(hour_perf) < 3:
        return False

    avg = {h: sum(v)/len(v) for h,v in hour_perf.items()}

    # 🔥 stronger condition
    spread = max(avg.values()) - min(avg.values())

    return spread > 1000  # increased threshold
    return max(avg.values()) - min(avg.values()) > 500

def detect_session_tilt(sessions):
    tilt_sessions = 0

    for s in sessions:
        trades = s.get("trades", [])
        loss_streak = 0
        max_streak = 0

        for i in range(1, len(trades)):
            if trades[i-1]["outcome"] == "loss" and trades[i]["outcome"] == "loss":
                loss_streak += 1
                max_streak = max(max_streak, loss_streak)
            else:
                loss_streak = 0

        # 🔥 only count strong tilt sessions
        if max_streak >= 4:
            tilt_sessions += 1

    return tilt_sessions >= 2

def fallback_rule_based(trader):
    sessions = trader.get("sessions", [])

    revenge = sum(
        t.get("revengeFlag", False)
        for s in sessions for t in s.get("trades", [])
    )

    overtrade = any(len(s.get("trades", [])) > 10 for s in sessions)

    low_plan = sum(
        1 for s in sessions for t in s.get("trades", [])
        if t.get("planAdherence") and t.get("planAdherence") <= 2
    )

    total = sum(len(s.get("trades", [])) for s in sessions)

    # -------------------------
    # PRIORITY ORDER (FIXED)
    # -------------------------

    if revenge > 3:
        return "revenge_trading"

    if overtrade:
        return "overtrading"

    # 🔥 CHECK TIME BIAS BEFORE TILT
    time_bias = detect_time_bias(sessions)
    tilt = detect_session_tilt(sessions)

# 🔥 enforce exclusivity
    if time_bias:
      return "time_of_day_bias"

# only allow tilt if NO time bias
    if tilt and not time_bias:
     return "session_tilt"

    if total > 0 and (low_plan / total) > 0.5:
        return "plan_non_adherence"

    # fallback
    return "position_sizing_inconsistency"

# -------------------------------
# LLM ENGINE (OPTIONAL)
# -------------------------------
def analyze_with_llm(trader, cache):
    user_id = trader["userId"]

    if user_id in cache:
        return cache[user_id]

    if not GEMINI_API_KEY:
        return {"detected_pathology": fallback_rule_based(trader), "evidence": []}

    try:
        model = genai.GenerativeModel(MODEL_NAME)

        prompt = f"""
Identify ONE pathology from:
{PATHOLOGIES}

Return JSON:
{{
 "detected_pathology": "...",
 "evidence":[{{"sessionId":"...","tradeId":"..."}}]
}}

Data:
{json.dumps(trader)}
"""

        for _ in range(2):
            res = model.generate_content(prompt)
            parsed = extract_json(res.text)

            if parsed:
                label = parsed.get("detected_pathology","").lower().strip()
                if label in PATHOLOGIES:
                    cache[user_id] = parsed
                    return parsed

    except Exception as e:
        print(f"LLM failed for {user_id}: {e}")

    # fallback
    return {"detected_pathology": fallback_rule_based(trader), "evidence": []}

# -------------------------------
# DATA LOADER
# -------------------------------
def load_dataset():
    data = json.load(open(SEED_FILE))

    traders = data.get("traders", [])
    labels = data.get("groundTruthLabels", [])

    ground_truth = {}
    for item in labels:
        uid = item["userId"]
        paths = item.get("pathologies", [])
        if paths:
            ground_truth[uid] = paths[0]

    return traders, ground_truth

# -------------------------------
# EVALUATION
# -------------------------------
def evaluate():
    traders, gt = load_dataset()
    cache = load_cache()

    y_true, y_pred = [], []
    details = []

    print("\n🚀 Running Evaluation...\n")

    for t in traders:
        uid = str(t["userId"]).strip()
        true = gt.get(uid)

        if not true:
            continue

        result = analyze_with_llm(t, cache)
        pred = result["detected_pathology"]

        print(f"{uid[:6]} | True: {true} | Pred: {pred}")

        y_true.append(true)
        y_pred.append(pred)

        details.append({
            "userId": uid,
            "true": true,
            "pred": pred,
            "evidence": result.get("evidence", [])
        })

    save_cache(cache)

    report = classification_report(y_true, y_pred, zero_division=0)

    print("\n=== REPORT ===\n")
    print(report)

    json.dump({
        "report": report,
        "details": details
    }, open(OUTPUT_FILE, "w"), indent=2)

    print(f"\n✅ Saved → {OUTPUT_FILE}")

# -------------------------------
# RUN
# -------------------------------
if __name__ == "__main__":
    evaluate()