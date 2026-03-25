# Customer/Public-Service Triage Agent

A small production-minded AI agent that triages customer queries for a fictional public service office.
Built with Google ADK, Gemini on Vertex AI, Cloud Storage, BigQuery, and Cloud Run.

**Live URL:** `https://triage-agent-606673803481.us-central1.run.app`

---

## What this project does

A user sends a message. The agent does one of three things:

| Situation | Agent action |
|---|---|
| Routine question | Searches policy docs, returns a grounded answer with source cited |
| Vague or ambiguous request | Asks one targeted clarifying question |
| Sensitive or high-risk issue | Generates a structured escalation handoff for a human case worker |

Every interaction is logged to BigQuery with a full audit trail.

---

## Architecture

```
User (curl / app)
      |
      v
Cloud Run  ──  adk api_server (FastAPI, port 8000)
      |
      v
ADK Agent  ──  triage_request()        classify: answer / clarify / escalate
           ├── search_docs()           retrieve chunks from Cloud Storage, rank by keyword overlap
           ├── create_handoff_summary() structured escalation handoff for human agents
           └── log_interaction()       write one audit row to BigQuery
      |
      v
Vertex AI  ──  Gemini 2.5 Flash        model reasoning and response generation
      |
Cloud Storage ── gts-triage-docs/docs/ 5 policy markdown files (knowledge base)
BigQuery      ── agent_demo.interaction_logs  one row per conversation turn
```

---

## Why this architecture

| Decision | Reason |
|---|---|
| **ADK over LangChain/LangGraph** | ADK is Google's native agent framework — integrates directly with Vertex AI and deploys to Cloud Run with one command |
| **Keyword retrieval over vector search** | Five short documents don't justify a vector database; simple word-overlap scoring is transparent and fast |
| **BigQuery for logging** | Append-only streaming inserts are cheap and the data is immediately queryable; no extra infra needed |
| **GCS for documents** | Decouples the knowledge base from the container — update a doc without redeploying |
| **Cloud Run over GKE** | Scales to zero, no cluster to manage, one `adk deploy` command handles the full pipeline |

---

## GCP services used

| Service | Role |
|---|---|
| **Vertex AI** | Hosts Gemini 2.5 Flash; all LLM calls go here via ADC credentials |
| **Cloud Storage** | Stores the five policy docs; `search_docs` reads from here on every query |
| **BigQuery** | Receives one log row per turn via streaming insert; never blocks the agent |
| **Cloud Run** | Serves the ADK API server; scales to zero when idle |
| **Cloud Build** | Builds the container image during `adk deploy cloud_run` |
| **Artifact Registry** | Stores the built container image |

---

## Demo walkthrough

**Live URL:** `https://triage-agent-606673803481.us-central1.run.app`

Open the link in Chrome, select `triage_agent` from the dropdown, and type **Hi** to get started.
The agent will introduce itself and suggest questions to try.

Five prompts that show all agent behaviours:

**1. Greeting — agent introduces itself**
> Type `Hi`

Shows: welcome message listing what the agent can help with and three sample questions.

**2. Routine question — grounded answer**
> `"What documents do I need to apply for income support?"`

Shows: `search_docs` retrieves from `required-documents.md`, answer cites the source file.

**3. Evening hours — multi-topic retrieval**
> `"Are your offices open on Saturdays, or do you have any evening hours?"`

Shows: agent makes two `search_docs` calls (one per topic), combines results from `hours-and-locations.md`.

**4. Ambiguous request — clarifying question**
> `"I need help."`

Shows: `triage_request` returns `decision: clarify`, agent asks one focused question without guessing.

**5. Escalation — handoff summary**
> `"I want to report fraud on my application."`

Shows: `triage_request` returns `decision: escalate`, agent calls `create_handoff_summary`, produces a structured `--- ESCALATION HANDOFF ---` block, logs `escalated: true` to BigQuery.

---

## Limitations

- **Keyword retrieval breaks on vocabulary mismatch.** If a user's words don't appear in the docs, the agent may miss relevant content. A vector embedding approach would solve this.
- **No conversation memory across sessions.** Each session starts fresh; the agent has no memory of previous interactions with the same user.
- **Session state is in-memory on Cloud Run.** Sessions reset when the container restarts or scales down. A persistent session backend (Cloud Spanner, Firestore) would be needed for production.
- **Escalation heuristic is keyword-only.** Subtle issues not containing trigger words may slip through. A classifier or LLM-based triage step would be more robust.
- **Five fictional documents.** The knowledge base is a demo stub. A real deployment would need document management, versioning, and access control.

---

## What I would do next in production

1. **Replace keyword retrieval with embeddings** — use Vertex AI Embeddings to generate vectors for each chunk and store them in a vector store (Vertex AI Vector Search or AlloyDB pgvector). Eliminates vocabulary mismatch.
2. **Add persistent sessions** — connect ADK to a Cloud Spanner or Firestore session backend so conversation history survives container restarts.
3. **Improve triage** — replace the keyword heuristic with a fine-tuned classifier or a dedicated Gemini call that classifies intent before routing.
4. **Add authentication** — switch Cloud Run to `--no-allow-unauthenticated` and issue short-lived tokens to callers via IAM or Identity Platform.
5. **Build a document management pipeline** — automate ingestion of new policy docs from a CMS or GCS event trigger, with chunk re-indexing on update.
6. **Add structured evals** — run the cases in `evals/eval_cases.md` automatically on each pull request using ADK's eval framework.
7. **Alerting on escalations** — stream BigQuery `escalated=true` rows to a Pub/Sub topic and notify on-call case workers in real time.

---

## Local development

### Prerequisites

- Python 3.10+
- `gcloud` CLI authenticated (`gcloud auth application-default login`)
- GCP project with Vertex AI API enabled

### Setup

```powershell
# 1. Activate the virtual environment
.\.venv\Scripts\Activate.ps1

# 2. Confirm .env values in triage_agent/.env
# GOOGLE_GENAI_USE_VERTEXAI=1
# GOOGLE_CLOUD_PROJECT=customer-service-triage
# GOOGLE_CLOUD_LOCATION=us-central1
# GCS_BUCKET=gts-triage-docs   (leave blank to use local docs/ folder)
# GCS_PREFIX=docs/

# 3. Start the ADK web UI
.\.venv\Scripts\adk.exe web
```

Open the browser UI, select `triage_agent`, and start chatting.

### Vertex AI smoke test

Confirms model access before running the agent:

```powershell
python .\scripts\test_vertex.py
```

Expected: `Vertex smoke test OK: project=customer-service-triage ...`

### Local API server

Mirrors the Cloud Run interface for API-style testing:

```powershell
.\.venv\Scripts\adk.exe api_server --auto_create_session .
```

```powershell
$body = '{"app_name": "triage_agent", "user_id": "u1", "session_id": "s1", "new_message": {"role": "user", "parts": [{"text": "What documents do I need?"}]}}'
$r = Invoke-RestMethod -Method POST -Uri http://127.0.0.1:8000/run -ContentType "application/json" -Body $body
$r | Where-Object { $_.author -eq "triage_agent" -and $_.content.parts } | Select-Object -Last 1 | ForEach-Object { $_.content.parts.text }
```

---

## Cloud Storage setup

```powershell
# Create bucket
gcloud storage buckets create gs://gts-triage-docs --project=customer-service-triage --location=us-central1

# Upload docs
gcloud storage cp docs/*.md gs://gts-triage-docs/docs/

# Set in triage_agent/.env
# GCS_BUCKET=gts-triage-docs
# GCS_PREFIX=docs/
```

If GCS is unreachable the agent falls back to the local `docs/` folder automatically.

---

## BigQuery logging setup

```powershell
# Enable API
gcloud services enable bigquery.googleapis.com --project=customer-service-triage

# Create dataset and table
python scripts/bootstrap_bq.py
```

Query logs:

```sql
SELECT timestamp, session_id, decision, user_query, retrieved_sources, escalated
FROM `customer-service-triage.agent_demo.interaction_logs`
ORDER BY timestamp DESC
LIMIT 20;
```

---

## Cloud Run deployment

### Pre-deployment checklist

```powershell
# Enable APIs
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com --project=customer-service-triage

# Grant IAM roles to the Cloud Run service account
$SA = "$(gcloud projects describe customer-service-triage --format='value(projectNumber)')-compute@developer.gserviceaccount.com"
gcloud projects add-iam-policy-binding customer-service-triage --member="serviceAccount:$SA" --role="roles/aiplatform.user"
gcloud projects add-iam-policy-binding customer-service-triage --member="serviceAccount:$SA" --role="roles/bigquery.dataEditor"
gcloud projects add-iam-policy-binding customer-service-triage --member="serviceAccount:$SA" --role="roles/storage.objectViewer"
```

Required env vars on Cloud Run:

| Variable | Value |
|---|---|
| `GOOGLE_GENAI_USE_VERTEXAI` | `1` |
| `GOOGLE_CLOUD_PROJECT` | `customer-service-triage` |
| `GOOGLE_CLOUD_LOCATION` | `us-central1` |
| `GCS_BUCKET` | `gts-triage-docs` |
| `GCS_PREFIX` | `docs/` |

### Deploy

```powershell
.\.venv\Scripts\adk.exe deploy cloud_run `
  --project=customer-service-triage `
  --region=us-central1 `
  --service_name=triage-agent `
  triage_agent `
  -- --allow-unauthenticated `
     --set-env-vars="GOOGLE_GENAI_USE_VERTEXAI=1,GOOGLE_CLOUD_PROJECT=customer-service-triage,GOOGLE_CLOUD_LOCATION=us-central1,GCS_BUCKET=gts-triage-docs,GCS_PREFIX=docs/"
```

ADK handles Dockerfile generation, Cloud Build, Artifact Registry, and Cloud Run deploy automatically. First build takes 3–5 minutes.

### Test the deployed service

```powershell
# Confirm agent is live
curl.exe https://triage-agent-606673803481.us-central1.run.app/list-apps

# Send a question (create a fresh session first)
$sessionId = [System.Guid]::NewGuid().ToString()
Invoke-RestMethod -Method POST `
  -Uri "https://triage-agent-606673803481.us-central1.run.app/apps/triage_agent/users/demo-user/sessions" `
  -ContentType "application/json" `
  -Body "{`"session_id`": `"$sessionId`"}"

$body = "{`"app_name`": `"triage_agent`", `"user_id`": `"demo-user`", `"session_id`": `"$sessionId`", `"new_message`": {`"role`": `"user`", `"parts`": [{`"text`": `"What documents do I need to apply?`"}]}}"
$response = Invoke-RestMethod -Method POST `
  -Uri "https://triage-agent-606673803481.us-central1.run.app/run" `
  -ContentType "application/json" `
  -Body $body
$response | Where-Object { $_.author -eq "triage_agent" -and $_.content.parts } |
  Select-Object -Last 1 | ForEach-Object { $_.content.parts.text }
```
