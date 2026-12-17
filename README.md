# Pain Pointer v2

Reddit pain-point discovery: collect posts, group them into scored pain points with OpenAI, and see trends over time.

- `backend/` FastAPI API and SQS worker (Python 3.14, uv)
- `frontend/` React + TypeScript (Vite, Node 24)

## Local development

```
cd backend && uv sync && uv run uvicorn app.main:app --reload
cd frontend && npm install && npm run dev
```
