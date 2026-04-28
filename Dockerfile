FROM python:3.11-slim

WORKDIR /app

# Install all required dependencies for the API and the Eval Harness
RUN pip install --no-cache-dir fastapi uvicorn pyjwt pydantic google-generativeai scikit-learn python-dotenv

# Copy the entire project directory into the container
COPY . .

# Track 2 Requirement: Seed the database, then start the FastAPI server
CMD python init_db.py && uvicorn main:app --host 0.0.0.0 --port 8000