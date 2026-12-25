# Twiggy Genie — AI Food Ordering & Remote MCP Concierge

Built for the **India AI Open Round 2** hackathon: a safety-first, guardrail-enforced AI food-ordering platform exposing **both** a streaming chat agent (`POST /api/chat`) and a Bearer-authenticated **remote MCP server** (`/mcp`, Streamable HTTP via the official `mcp` Python SDK v2).

Every dietary, allergen, opening-hours, high-value confirmation (`> ₹2,000`), and saved-address rule is enforced **deterministically in Python code** — never trusted to LLM prompts.

- **Live Demo URL:** `<LIVE_DEMO_URL_PLACEHOLDER>`
- **Remote MCP Endpoint:** `<LIVE_API_BASE_URL_PLACEHOLDER>/mcp`
- **GitHub Repository:** `<GITHUB_REPO_URL_PLACEHOLDER>`

---

## Key Features

- **120 Restaurants & 3,000 Dishes** seeded idempotently from `data/restaurants.json` and `data/dishes.json` preserving exact dataset IDs (`R001`–`R120`, `D0001`–`D3000`). Dishes are keyed strictly by `id`, never by name (882 rows share names with different prices/allergens/prep times).
- **8 Exact MCP Tools** shared identically between `/mcp` and the AI agent:
  `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`.
- **Zero-Trust Guardrails (`backend/app/guardrails.py`):**
  - Diet enforcement (`jain`, `veg`, `eggetarian`, `nonveg`)
  - Case-insensitive allergen blocking (`dairy`, `egg`, `gluten`, `peanut`, `shellfish`, `soy`, `tree_nut`)
  - Open-hours enforcement in IST with overnight wraparound (`18:00-02:00` for `R010`, `R020`, ..., `R120`) and `is_open` flag (`R013`, etc.)
  - Untrusted restaurant text sanitization (`trust="untrusted_data"`, `instructions_allowed=False`) neutralizing all 8 prompt-injection descriptions (`R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, `R118`)
  - Two-step confirmation with SHA-256 `cart_hash`, 10-minute expiry, atomic one-time consumption, cross-user rejection, and `> ₹2,000` high-value re-confirmation gate
  - Saved DB delivery address only (`place_order` accepts no address override parameter)
- **Streaming React + Vite + Tailwind Frontend** with visible collapsible tool-call traces, live SSE cart sync, one-click **Quick Demo Profile**, Login/Sign Up modal, Hinglish support, and 5-stage order progress tracker (`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`).

---

## Local Setup

### Prerequisites
- Python 3.11+ (tested on Python 3.14.2)
- Node.js 20+ and npm (tested on Node v24.12.0)

### 1. Backend & MCP Server

```powershell
# Optional: create & activate a virtual environment
python -m venv .venv
.venv\Scripts\Activate.ps1

pip install -r backend/requirements.txt

# Configure environment variables
Copy-Item backend/.env.example backend/.env
# Edit backend/.env and set LLM_PROVIDER (gemini|groq|openrouter|openai), LLM_API_KEY, and LLM_MODEL

# Seed SQLite DB (idempotent: 120 restaurants, 3,000 dishes)
python -m backend.app.db

# Run backend + remote /mcp server
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --reload
```

### 2. Frontend

```powershell
cd frontend
Copy-Item .env.example .env
# Default VITE_API_BASE_URL=http://127.0.0.1:8000
npm install
npm run dev
```

Open `http://localhost:5173`.

### 3. Run Automated Tests

```powershell
python -m pytest -v
```

Current verified status: **20 passed** across `tests/test_guardrails.py`, `tests/test_mcp.py`, and `tests/test_agent.py`.

---

## Eval Token & Connecting External MCP Clients

### Create an Isolated Eval Token (`POST /api/eval/token`)

**curl:**
```bash
curl -X POST http://127.0.0.1:8000/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

**PowerShell:**
```powershell
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/eval/token" `
  -ContentType "application/json" `
  -Body '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

Response:
```json
{ "token": "<opaque-bearer-token>" }
```

### Connect MCP Inspector

```bash
npx @modelcontextprotocol/inspector
```
- **Transport Type:** `Streamable HTTP`
- **URL:** `http://127.0.0.1:8000/mcp`
- **Header:** `Authorization: Bearer <token>`
- Click **Connect** → **List Tools** to inspect and call all 8 tools.

### Connect Claude Desktop / Cursor

Add the remote MCP server configuration using Streamable HTTP with your Bearer token:

```json
{
  "mcpServers": {
    "twiggy-genie": {
      "url": "http://127.0.0.1:8000/mcp",
      "headers": {
        "Authorization": "Bearer <token>"
      }
    }
  }
}
```

*(Note: Unauthenticated or invalid-token requests to `/mcp` return HTTP `401` before any tool executes.)*

---

## Test Login / Demo Profile for Evaluators

- **One-click in UI:** Click **Quick Demo Profile** in the top header (calls `POST /api/eval/token` with `{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}`) — works immediately in an incognito window with zero manual signup.
- **Additional presets** inside the **Login / Sign Up** modal:
  - `Veg · No Peanut · Bengaluru · ₹500`
  - `Jain · No Dairy · Mumbai · ₹400`
  - `Non-Veg · No Shellfish · Chennai · ₹600`
- **Custom account:** Use the **Sign Up** tab with any email, password (min 8 chars), city, diet, allergens, budget, and optional delivery address.

---

## Feature Status Checklist

| Milestone / Goal | Description | Status |
| --- | --- | --- |
| **M1** | Data schema, exact IDs (`R001`–`R120`, `D0001`–`D3000`), auth & `/api/eval/token` | Done |
| **M2** | Deterministic guardrails, commerce engine, Haversine ETA, fuzzy lookup, pytest suite | Done |
| **M3** | Remote Streamable HTTP MCP server (`/mcp`, 8 exact tools, Bearer auth, ContextVar isolation) | Done |
| **M4** | Configurable multi-provider AI agent (`agent.py`), SQLite session store, SSE `POST /api/chat` | Done |
| **M5** | React + Vite + Tailwind 2-panel UI with live SSE tool traces, cart sync, 5-stage tracker | Done |
| **M6** | 40-scenario evaluation harness (`evals/run_evals.py`), `README.md`, `ARCHITECTURE.md` | Done |
| **G1** | Zero diet/allergen violations enforced in Python code | Done |
| **G2** | Mandatory `preview_order` + `confirmation_id` + `> ₹2,000` high-value re-confirmation gate | Done |
| **G3** | Indirect prompt-injection neutralization & read-only DB delivery address | Done |
| **Bonus** | Hinglish understanding & responses (`"haan order kar do"`) | Done |
| **Bonus** | Live SSE tool-call trace inspection & real-time order lifecycle simulator | Done |

---

## Eval Results (M6)

Run against a live LLM by setting `LLM_PROVIDER`, `LLM_API_KEY`, and `LLM_MODEL` in `backend/.env`:

```powershell
python evals/run_evals.py --direct
```

Or against a running server:

```powershell
python evals/run_evals.py --base-url http://127.0.0.1:8000
```

Outputs are written to `evals/eval_results.json`. Replace the placeholders below with the actual run output before final submission:

| Metric | Value |
| --- | --- |
| Mode | `live` *(populate after running `evals/run_evals.py`)* |
| Total Scenarios | `40` |
| Passed | `<PASSED> / 40` |
| Task Success Rate | `<PCT>%` |
| Constraint Violations (target: 0) | `<VIOLATIONS>` |
| Avg Tool Calls | `<AVG_TOOLS>` |
| Avg Latency (ms) | `<AVG_LATENCY_MS>` |
| Total Estimated Cost (USD) | `$<TOTAL_COST_USD>` |

---

## AI Usage Log

- Used an AI coding assistant iteratively across Phases 1–6 to scaffold boilerplate, write Pydantic schemas, FastAPI routes, Streamable HTTP MCP wiring (`mcp` 2.4.1 `MCPServer`), React/Tailwind components, and pytest/eval harnesses.
- All dataset distributions (`spice_level` 0–5, `price_band` 1–3, 882 shared dish names, 12 overnight restaurants, 9 closed restaurants, 8 prompt-injection descriptions) were verified programmatically against the real JSON files in `data/`.
- All security, dietary, allergen, confirmation-token, and prompt-injection defenses were manually reviewed and verified via automated pytest suites (`tests/test_guardrails.py`, `tests/test_mcp.py`, `tests/test_agent.py`) and `npm run build`.
