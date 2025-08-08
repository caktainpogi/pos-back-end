# SariSari POS Backend (FastAPI) - Empty DB

## What's inside
- `main.py` : FastAPI app with product & sales endpoints
- `requirements.txt` : Python dependencies
- `Procfile` : for hosting providers that use Procfile (optional)

## Quick local run
1. Create venv: `python -m venv venv && source venv/bin/activate` (on Windows use `venv\Scripts\activate`)
2. Install deps: `pip install -r requirements.txt`
3. Run: `uvicorn main:app --reload --host 0.0.0.0 --port 8000`
4. Open: `http://localhost:8000/docs` for interactive API docs

## Deployment notes (Railway / Render / Heroku)
- Set the start command to: `uvicorn main:app --host 0.0.0.0 --port $PORT`
- This project uses SQLite (file `pos.db`) for MVP. For production, switch to PostgreSQL and set DATABASE_URL.

## Important
- Database is empty (you requested to add products yourself). After first run `pos.db` will be created automatically.
