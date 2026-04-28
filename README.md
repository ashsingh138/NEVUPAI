

# NevUp AI Trading Coach - Track 2

This repository contains the System of AI Engine (Track 2) submission for the NevUp Hiring Hackathon 2026. It features a stateful trading psychology coach, a verifiable persistent memory layer, and a reproducible evaluation harness.

## Quickstart (Zero Manual Steps)

To run the full stack, including the automatic database ingestion of the seed dataset:

```bash
# Optional: Set your Gemini API key if testing the evaluation harness inside the container
export GEMINI_API_KEY="your_api_key_here"

# Start the system
docker compose up --build
```
The API will be available at `http://localhost:8000`.

## Reproducing the Evaluation Harness

The repository includes a reproducible evaluation script (`eval_harness.py`) that processes the 10 synthetic trader profiles from `nevup_seed_dataset.json` and outputs a classification report (Precision, Recall, F1 Score) for the behavioral pathologies.

```bash
pip install google-generativeai scikit-learn python-dotenv
python eval_harness.py
```

## Anti-Hallucination Audit Demonstration

The system implements a strict `POST /audit` endpoint that extracts `sessionIds` from AI-generated text and verifies their existence against the ground-truth database to prevent hallucinations.

**Test the endpoint:**
```bash
curl -X POST "http://localhost:8000/audit" \
-H "Content-Type: application/json" \
-d '{"message": "As seen in your previous trades, session 4f39c2ea-8687-41f7-85a0-1fafd3e976df showed revenge trading, but session 00000000-0000-0000-0000-000000000000 was completely hallucinated by the AI."}'
```

**Expected Response:**
```json
{
  "auditResults": [
    {
      "sessionId": "4f39c2ea-8687-41f7-85a0-1fafd3e976df",
      "status": "found"
    },
    {
      "sessionId": "00000000-0000-0000-0000-000000000000",
      "status": "not-found"
    }
  ]
}
