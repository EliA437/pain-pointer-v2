<h1 align="center">PainPointer</h1>

<p align="center">Reddit pain-point discovery: collect posts, group them into scored pain points with OpenAI, and see trends over time.</p>

<p align="center">
  <a href="https://painpointer.amplify.app"><img src="assets/screenshot.png" alt="PainPointer dashboard for a landscaping niche: 300 posts analyzed, 15 pain points, mentions by category" width="900"></a>
</p>

<p align="center"><strong> <a href="https://painpointer.amplify.app">Try the live demo: painpointer.amplify.app</a></strong><br>
No sign-in needed. It's a read-only snapshot of real, already-analyzed Reddit data.<br>
<sub>The first page load can take a few seconds while the serverless API wakes up.</sub></p>

## Contents

- [Getting started](#getting-started)
- [Development](#development)
- [Architecture](#architecture)
- [Read-only demo](#read-only-demo)
- [Cost and safety](#cost-and-safety)

## Getting started

### Prerequisites

- Python 3.14 and [uv](https://docs.astral.sh/uv/)
- Node 24 and npm
- A MongoDB database, for example a free [MongoDB Atlas](https://www.mongodb.com/atlas) cluster (allow your IP under Network Access)
- An [OpenAI API key](https://platform.openai.com/) (set a monthly spend limit)
- A Google Cloud OAuth client (type: Web application) with the redirect URI `http://localhost:8000/auth/google/callback`
- A job queue: an AWS SQS queue, or local [ElasticMQ](https://github.com/softwaremill/elasticmq) via Docker

### 1. Configure the backend

```bash
cd backend
cp .env.example .env       # then fill it in
uv sync
```

To use a local queue instead of AWS, run `docker run -p 9324:9324 softwaremill/elasticmq-native`, set `AWS_ENDPOINT_URL=http://localhost:9324`, and create the queues once:

```bash
uv run python -c "from app.services.queue import get_sqs_client, ensure_queues; print(ensure_queues(get_sqs_client()))"
```

Put the printed URL in `SQS_QUEUE_URL`. The same command creates the real queues when you point it at AWS.

### 2. Run the app

```bash
# API
cd backend && uv run uvicorn app.main:app --reload

# Worker (runs the collect / analyze / themes jobs)
cd backend && uv run python -m app.worker.main

# Frontend
cd frontend && npm install
VITE_API_URL=http://localhost:8000 npm run dev
```

Open http://localhost:5173, sign in with Google, create a niche (a name plus a few subreddits), then press **Collect posts** and **Analyze**.

The worker is required. Without it, jobs stay "queued" forever.

## Development

### Tests and checks

```bash
cd backend && uv run pytest        # needs Docker (real MongoDB and ElasticMQ test containers)
cd backend && uv run ruff check . && uv run mypy app
cd frontend && npm run lint && npx tsc -b
```

After changing an API route, regenerate the frontend types with `npm run gen:api` (with the API running).

### Preview demo mode locally

Add `DEMO_MODE=true` and `DEMO_OWNER_EMAIL=<the email you signed in with>` to `backend/.env`, then restart the API. Open the site and you are viewing the read-only version of your own data.

## Architecture

```
 Browser ──► React app (Vite)
                │  HTTPS + HttpOnly session cookie
                ▼
            FastAPI  ──────────────►  MongoDB (Atlas)  ◄──────────┐
                │                                                  │
                │ create Job doc, send message, return 202         │ write progress + results
                ▼                                                  │
            Amazon SQS  ───────────►  Worker (Python)  ────────────┘
         (+ dead-letter queue)            │          │
                                          ▼          ▼
                                  Arctic Shift     OpenAI
                                (Reddit archive)  (structured outputs)
```

The key design choice: **the API never does slow work.** Clicking Analyze creates a job document, puts a message on SQS and returns immediately. A separate worker picks it up and calls Reddit and OpenAI. The UI polls the job's progress, so closing the tab or restarting a server doesn't lose work.

### Tech stack

**Frontend** (`frontend/`)

| Technology | How it's used |
|---|---|
| React 19 + TypeScript | The UI: niche list, dashboard, pain-point detail pages. |
| Vite | Dev server and production build (static files, easy to host anywhere). |
| React Router | Client-side routing between the niche list, dashboard and pain-point pages. |
| TanStack Query | Fetching and caching API data. It also polls job status every 2 seconds while a job is queued or running, which drives the progress bar. |
| openapi-typescript + openapi-fetch | The API types in `src/api/schema.d.ts` are generated from the backend's OpenAPI spec, so the frontend and backend can't silently drift apart. |
| Recharts | The trend line chart and category breakdown. |

**Backend API** (`backend/app/`)

| Technology | How it's used |
|---|---|
| Python 3.14 + FastAPI | The HTTP API: auth, niches, jobs, and the read endpoints for analysis, trends, categories, themes and posts. |
| Pydantic v2 / pydantic-settings | Validates every request and response, loads configuration from `.env`, and defines the schemas OpenAI must return. |
| Google OAuth + PyJWT | "Continue with Google" sign-in. On success the API issues a signed JWT in an HttpOnly cookie. Each user only sees their own niches. |
| MongoDB (Atlas) | Stores users, niches, posts, post tags, analyses, daily theme snapshots and jobs. Indexes enforce rules such as "only one queued or running job per niche and kind", and old jobs expire automatically after 30 days. |
| PyMongo async + Beanie | Async database access with typed document models (`app/models/`). Aggregation pipelines in `services/aggregations.py` produce trends and category counts. |
| structlog | Structured logging. |

**Background processing** (`backend/app/worker/`, `backend/app/services/`)

| Technology | How it's used |
|---|---|
| Amazon SQS (+ dead-letter queue) | The job queue between the API and the worker. A job that fails 3 times moves to the dead-letter queue instead of retrying forever. Locally, ElasticMQ stands in for SQS. |
| boto3 | Talks to SQS. |
| Worker process | Long-polls the queue and runs one handler per job kind (`registry.py`). Handlers are safe to run twice, because SQS can deliver a message more than once. It finishes the current job before exiting. |
| Arctic Shift archive + httpx | The Reddit data source. A public archive of Reddit posts and comments that needs no API key. Requests are date-bounded and rate-limited (about 1 per second) to be polite. |
| OpenAI API (structured outputs) | Reads posts in batches and extracts candidate pain points, then runs a second pass that merges duplicates into scored pain points with categories. Daily "themes" are generated the same way. Token usage is recorded on each job. |

### Background jobs

- **Collect:** downloads the last 14 days of posts from the archive into MongoDB. Top comments for the 15 most-discussed new posts per subreddit are optional (`COLLECT_COMMENTS=true`); they're off by default because the archive rate-limits comment lookups and the analysis works from the posts themselves. The first run fetches the whole window. After that, each niche remembers when every subreddit was last collected, so a re-run only fetches from about 2 days before then (to refresh scores) and (with comments on) skips lookups for posts that already have them. That makes repeat runs take seconds instead of minutes.
- **Analyze:** sends the stored posts to OpenAI to extract pain points, merges duplicates, scores them by mentions, and saves a new analysis.
- **Themes:** summarizes the day's top themes for the niche.

#### Cancel and restart

Jobs can take a while, so they can be cancelled and restarted without redoing everything:

- Each job saves a checkpoint as it goes (finished subreddits for Collect, finished OpenAI batches for Analyze). Restarting skips that work, so you don't re-pay for it. Work in the middle of a step (the subreddit or batch in progress) is redone.
- The open site pings the API every 15 seconds. When you close or reload the tab, a beacon cancels your running jobs immediately. If the pings just stop (crash, laptop asleep), the worker cancels the job itself after `JOB_HEARTBEAT_TIMEOUT` seconds (default 120; set it to `0` to turn this off if you call the API without the frontend).
- Cancelled jobs show a **Restart** button, and pressing Collect or Analyze again also restarts a cancelled job.
- If the worker itself is killed mid-job, SQS redelivers the message after the visibility timeout (10 minutes) and the job continues, resuming from its last checkpoint.

## Read-only demo

PainPointer is one codebase that runs in two modes: the public **hosted demo**, and **your own copy** with your own keys.

| | **Hosted demo** | **Your own copy** |
|---|---|---|
| Where | The public website | Your machine or your cloud |
| Sign-in | None, just open it | Google sign-in |
| Data | A snapshot of real, already-analyzed data | Whatever you collect |
| Can you collect or analyze? | No, it is read-only | Yes |
| Needs API keys? | No | Yes, yours |

**Why the hosted site is read-only.** Collecting posts and running an analysis calls the OpenAI API and AWS, and both cost money. A public site where anyone can trigger those would be an open tab on my bill. So the hosted demo only *shows* results. Every action that creates a job, or creates, edits or deletes a niche, is rejected by the API with a `403`, and the buttons are hidden in the UI.

**Want the real thing?** Clone the repo and add your own keys (see [Getting started](#getting-started)). Nothing about the app changes. You just leave demo mode off, sign in with your own Google account, and the Collect and Analyze buttons appear.

### How a visit works

1. The browser loads the React app from static hosting ([painpointer.amplify.app](https://painpointer.amplify.app)).
2. The app calls `GET /me`. The API sees `DEMO_MODE=true`, skips sign-in, and treats every request as the demo owner's account (`DEMO_OWNER_EMAIL`). The response includes `demo: true`.
3. Seeing `demo: true`, the frontend shows a "read-only demo" banner and hides New niche, Delete, Collect, Analyze and Update themes.
4. The visitor browses niches, pain points, trends, categories and daily themes. These are plain reads from MongoDB.
5. If anyone calls a write endpoint directly (`curl`, dev tools), the API returns `403`. Hiding buttons is only cosmetic. The block is enforced on the server. Google sign-in is also disabled.

Demo mode needs no OpenAI key, queue or worker, so visitors can never run up an OpenAI or SQS bill.

### Hosting

The demo is the same code as the real app, with `DEMO_MODE=true`. Only the read half is hosted, which keeps it cheap and nearly maintenance-free:

```
 Browser ─► AWS Amplify (static React build, HTTPS CDN)
               │  GET only
               ▼
          API Gateway (HTTP API, GET-only route, throttled)
               ▼
          AWS Lambda (FastAPI via Mangum, DEMO_MODE=true)
               ▼
          MongoDB Atlas  (read-only database user)
```

| Piece | What it is and why |
|---|---|
| **AWS Amplify** | Hosts the built Vite app as static files on a CDN. `frontend/amplify.jsonc` holds the config, and `VITE_API_URL` tells the build where the API lives. |
| **API Gateway (HTTP API)** | The public front door. It only routes `GET` requests, so a write never reaches the code. It is also rate-limited (20 requests/second, burst 40), which caps the cost of any abuse. CORS allows only the demo site's address. |
| **AWS Lambda + Mangum** | Runs the unchanged FastAPI app on demand. Mangum translates API Gateway events into ASGI requests (`backend/app/lambda_handler.py`). It costs nothing when no one is visiting. |
| **SSM Parameter Store** | Holds the MongoDB connection string as an encrypted `SecureString`. It is never in the code, the template or the Lambda's environment. |
| **MongoDB Atlas read-only user** | The demo connects as a user that cannot write. Even a bug in the app could not change the data. This is the third lock, after the API Gateway route and the `Writable` guard. In demo mode the app also skips creating indexes, since a read-only user can't. |
| **CloudFormation** (`infra/demo-api.yaml`) | Defines the Lambda, its least-privilege role, the API, the throttling and the log group, so the whole backend can be recreated or deleted with one command. |

Three independent layers keep the demo read-only: the gateway only routes `GET`, the app rejects writes with `403` (and a test fails if any write route lacks that guard), and the database user can't write.

### Updating the demo

The data lives in MongoDB, so to refresh what visitors see, run the real app locally (Collect, then Analyze) against the same database. The demo shows the new data immediately, with no redeploy. To ship code changes:

```bash
# Backend: rebuild the Lambda zip, upload it to the artifacts bucket, update the stack's CodeKey
backend/scripts/build_lambda.sh        # -> backend/dist/lambda.zip (arm64, Python 3.14)

# Frontend
cd frontend
aws amplifygen3 deploy                 # preview URL first
aws amplifygen3 deploy -e production   # then production
```

## Cost and safety

**Hosted demo:** Lambda, API Gateway and Amplify hosting are pay-per-use and the demo is read-only, so the expected bill is cents per month. No OpenAI calls and no queue or worker run in the demo.

**Your own copy:**

- Set a monthly spend limit on your OpenAI key.
- Don't expose a copy with sign-in enabled to the public unless you want strangers' jobs on your bill. For a public site, use demo mode.
- Real credentials only ever live in `backend/.env`, which is git-ignored. Use IAM roles instead of long-lived keys if you deploy to AWS.
