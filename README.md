# SentinelAI

SentinelAI groups logs into windows, flags unusual patterns and retrieves troubleshooting steps from ten operations runbooks. The dashboard shows the evidence behind each alert and lets you revisit earlier diagnoses.

[Watch the guided demo](docs/demo.mp4) · [Inspect a diagnosis](docs/diagnosis.png) · [Interview and design notes](docs/interview.md)

![Dashboard showing an example hour with eight anomalies](docs/dashboard.png)

## Get started

![Interactive investigation dashboard](docs/getting-started.png)

Dashboard opens first. Select a score or a recent incident and switch among Evidence, Diagnosis and Actions. The example data, walkthrough and offline benchmarks are public. Overview shows aggregate metrics. Unlock Log analyzer or Connect to access the shared live workspace.

- **Analyze my logs** accepts pasted text or a UTF-8 .log or .txt file up to 1 MB. Requests contain up to 200 nonblank lines. Windowing restarts at each request boundary. Scores can overlap within a batch. Disable diagnoses for faster scoring without saving reports.
- **Connect** provides a test request, cURL and a downloadable Python forwarder. Each POST scores only its own 1–20 lines. Tests can create saved incidents. Use a unique source name for each application.
- **[Deployment guide](docs/deployment.md)** covers access keys, environment variables, persistent storage and operating limits.

## Run the recorded scenario

Use Python 3.11 and Node 22. The first launch downloads two retrieval models. Run these commands from the project root on macOS or Linux.

```sh
python3.11 -m venv backend/.venv
backend/.venv/bin/python -m pip install -r backend/requirements.txt
(cd frontend && npm ci)
./demo.sh
```

Open [the dashboard](http://127.0.0.1:8158). Select **Play demo** for a three-step walkthrough of a PostgreSQL deadlock. The default **Sample data** view uses illustrative incidents and metrics. It works without a running inference service and does not write to incident history.

For local live access, copy the value from `backend/demo-artifacts/DASHBOARD_KEY` into the private workspace form in **Connect**. Then open **Overview**, choose **Simulate**, pick a scenario and click **Run simulation**. The dashboard switches to **Live data**. Review the result, then open **Incidents** to find saved diagnoses. After a reload, switch back to **Live data** to see them. The timeline shows the latest windows received in this browser session.

The demo uses a separate synthetic baseline in `backend/demo-artifacts`, local runbook analysis and a memory buffer when Redis is unavailable. Synthetic scores measure simulator behavior. The BGL results below come from separate artifacts. BGL models can flag ordinary microservice traffic as unfamiliar.

## Data flow

```mermaid
flowchart LR
  A[POST ingest or simulate] --> B[Redis or memory buffer]
  B --> C[Mask variables and match Drain3 templates]
  D[POST analyze] --> C
  C --> E[Window statistics and TF-IDF]
  C --> F[Ordered template IDs]
  E --> G[Isolation Forest]
  F --> H[LSTM autoencoder]
  G --> I[Alert decision]
  H --> I
  I --> J[Metrics and PSI]
  I -->|Anomaly with RCA enabled| K[BM25 and FAISS]
  K --> L[Rank fusion and cross-encoder]
  L --> M[Local report or OpenRouter]
  M --> N[SQLite history]
  I --> O[Dashboard]
  M --> O
```

The score weights LSTM at 60% and forest at 40%. The decision fires on high LSTM loss, a forest alert with combined score at least 0.55, or an error fraction of at least 25%. The score is not a probability. Streaming routes broadcast over `/ws/logs`. Batch analysis returns results directly. See [API docs](http://127.0.0.1:8158/docs).

## Chronological BGL evaluation

The first 100,000 lines supplied 97,391 normal training records. Lines 100,001–300,000 selected the forest threshold by validation F1. The next 200,000 lines supplied 10,000 disjoint 20-line windows, including 6,380 with at least one alert. The first token supplies the label and is removed before parsing. Inference matches the frozen parser.

| Detector | Precision | Recall | F1 | False positives | Missed windows |
|---|---:|---:|---:|---:|---:|
| Forest at training threshold | .5269 | .4025 | .4564 | 2,306 | 3,812 |
| Forest after calibration | .6978 | .9998 | .8220 | 2,762 | 1 |
| LSTM | .8439 | .6027 | .7032 | 711 | 2,535 |
| Ensemble with error rule | .6982 | 1.0000 | .8223 | 2,758 | 0 |

**The ensemble alerted on 76.2% of normal windows.** A service paging engineers would need a much lower false-alarm rate. Lowering the forest cutoff from .5000 to .3543 improved recall but left ranking quality weak (ROC AUC .3588). Even predicting every window anomalous would score .779 F1 here. The LSTM produced fewer false alarms.

No exact raw windows repeated between validation and test, yet the test contained only 100 distinct template sequences. Consecutive windows may describe one prolonged incident. Severity words remain visible and the error rule can exploit them. The [old benchmark](docs/eval_anomaly_report.json) used the current validation period, so its .9402 LSTM F1 cannot be compared directly with this later test. See the [new report](backend/artifacts/eval_anomaly_report.json) for confusion counts in TN, FP, FN, TP order.

## Runbook retrieval

[34 hand-written questions](backend/evaluation/eval_rag.py) cover 46 chunks across ten runbooks. Each question has one expected document. Results measure retrieval, not diagnosis accuracy.

| Method | Recall@1 | Recall@3 | MRR |
|---|---:|---:|---:|
| BM25 | .7941 | .8824 | .8529 |
| Dense | .8824 | 1.0000 | .9363 |
| Hybrid | .9412 | .9706 | .9583 |
| Hybrid with reranking | .9118 | 1.0000 | .9510 |

Hybrid alone ranked the target first most often. Reranking recovered one more target in the top three. [Full results](backend/artifacts/eval_rag_report.json) · [Earlier 14-query run](docs/eval_rag_report.json)

## Development and release

Run `docker compose up --build` for Redis, the BGL backend and [dashboard](http://localhost:5173). For local development run `cd backend && .venv/bin/python -m uvicorn app.main:app --reload` and `cd frontend && npm run dev` in separate terminals.

To reproduce the benchmarks, place the LogHub BGL file at `backend/data/raw/BGL.log`. Use a separate output directory to protect the bundled models.

```sh
cd backend
source .venv/bin/activate
python -m pytest
export ARTIFACTS_DIR="$PWD/reproduction"
python -m evaluation.eval_anomaly
python -m evaluation.eval_rag
```

GitHub Actions tests the backend, builds the dashboard and validates Compose. Version tags starting with v also publish a container to GHCR after checks pass. The root Docker image serves both UI and API on port 7860.

SQLite retains the last 500 diagnoses, without a separate raw window. Reports can contain log excerpts. Compose uses the incidents volume. Set INCIDENT_DB to choose another location. Only use sanitized data. Keep keys private. Anyone with the dashboard key can inspect all sources. Setting OPENROUTER_API_KEY in the backend environment enables external processing of incident evidence.

**Ankit Kumar** · NIT Jamshedpur
