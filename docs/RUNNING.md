# Running RentPi (FastAPI Microservices)

This repo implements the hackathon README spec using **FastAPI** microservices:

- `api-gateway` (8000)
- `user-service` (8001) — Postgres + SQLAlchemy (async)
- `rental-service` (8002)
- `analytics-service` (8003)
- `agentic-service` (8004) — MongoDB-backed chat sessions + LangChain
- `frontend` (3000)

It also includes optional monitoring:

- Prometheus (9090)
- Grafana (3001)

---

## 1) Configure environment

From repo root:

```bash
cp .env.example .env
# PowerShell equivalent:
# Copy-Item .env.example .env
```

Edit `.env` and set at least:

- `CENTRAL_API_TOKEN` (judge token)
- `JWT_SECRET` (long random string)

Optional:

- `GEMINI_API_KEY` (server-side Gemini key)
- `PROMETHEUS_PORT`, `GRAFANA_PORT` (defaults: 9090, 3001)

---

## 2) Run with Docker Compose (recommended)

From repo root:

```bash
docker compose up --build
```

### URLs

- Gateway: http://localhost:8000
- Frontend: http://localhost:3000
- Prometheus: http://localhost:9090
- Grafana: http://localhost:3001

---

## 3) Chatbot API keys (frontend)

By default, `agentic-service` uses `GEMINI_API_KEY` from the server environment.

For hackathon/dev convenience, the **frontend Chat page** lets you paste an API key. The browser stores it locally and sends it to the gateway as:

- Header: `X-LLM-API-KEY: <your_key>`

The gateway forwards this header to `agentic-service`, which will use it for LLM calls.

> Note: Sending provider keys from the browser is not recommended for production, but it’s convenient for a hackathon setup.

---

## 4) Local dev (without Docker) (optional)

Docker Compose is the recommended way to run everything together. If you want to iterate locally:

### Frontend (Vite dev server)

Run these commands **inside** the `frontend/` folder (there is no root `package.json`):

```bash
cd frontend
npm install
npm run dev
```

The UI reads `frontend/public/config.js` which defaults the gateway to `http://localhost:8000`.

### Backend services

Each service is a standalone FastAPI app. From a service folder (example: `api-gateway/`):

```bash
python -m pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```
