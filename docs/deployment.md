# Deploying SentinelAI for one team

By default the React UI, API and WebSocket share one HTTPS origin. Use a single backend process and replica. Live events, client connections and drift counters are process-local. All dashboard key holders share the same incident history and can see incoming logs. Source names are labels, not access controls. Use separate deployments for independent customers.

## Temporary interview on Google Cloud Run

From the repository root, run `./interview` to build and deploy the dashboard and backend at one URL. The Vercel frontend at https://sentinelai.arclite.site can also use the service. The script allows that origin, and the frontend uses the API URL configured at build time. The default target is `sentinelai-interview` in `codeforge-514414`, Mumbai (`asia-south1`). To change projects, export `SENTINEL_PROJECT` before using any of the commands.

Use Python 3, curl and an authenticated gcloud CLI. Run `./interview check` to inspect the source bundle, project and billing state without deploying. The deploying account needs permission to enable APIs, manage service accounts and IAM bindings, build from source and deploy a public service. The first build downloads model weights. Allow extra time and retry if a new IAM grant is still propagating.

1. Open the printed URL after the health and metrics checks pass. Use `./interview status` to recover the URL.
2. On macOS run `pbcopy < ~/.config/sentinelai/interview/codeforge-514414/DASHBOARD_KEY`, then paste into **Connect** and unlock. Use the separate `INGEST_KEY` file in that directory for senders. Keep both private. The command reuses the keys on this computer and passes only their hashes to Cloud Run.
3. Use sanitized examples. This deployment trains on synthetic logs and uses local runbook retrieval. SQLite and live data can disappear when the instance stops.
4. Run `./interview stop` after the session to delete the service. The command checks its ownership label first. If deployment fails after creating the service, check status and stop it if needed.

The service uses request-based CPU allocation, 1 CPU, 2 GiB RAM and zero to one instance. Open live connections can keep it active. Builds, requests and storage can cost credits. Stopping leaves build uploads, images, enabled APIs, service accounts and the builder's IAM grant in the project.

## Local demo

Run `./demo.sh` after installing dependencies as described in the README. The launcher generates two local secrets in the ignored directory `backend/demo-artifacts/`. Copy DASHBOARD_KEY into the Connect or Log analyzer unlock form. On macOS use `tr -d '\n' < backend/demo-artifacts/DASHBOARD_KEY | pbcopy`. The tab holds the key in memory until reload. For a local forwarding test, set `export INGEST_KEY="$(cat backend/demo-artifacts/INGEST_KEY)"` in the shell running the sender. Never publish these files.

## Separate frontend on Vercel

Import the GitHub repository with root directory `frontend`, framework Vite, build command `npm run build` and output directory `dist`. Set `VITE_API_BASE_URL` to the HTTPS origin of the running backend, for example `https://sentinelai-interview-671061219317.asia-south1.run.app`. Use the application host without an /api suffix or the huggingface.co catalog path. Leave `VITE_DEMO_ONLY` unset for live access. Rebuild after changing these variables. The sample walkthrough and saved benchmark tables work while Cloud Run is off.

On the backend set `FRONTEND_ORIGIN` to the exact production frontend origin, for example `https://your-project.vercel.app`. Restart the backend. Preview domains require their own origin configuration. The browser opens the WebSocket directly on the backend at `/ws/logs`. Keep both private keys on the backend. Never put them in VITE variables.

## Containers

Generate two different random values with `openssl rand -hex 32` twice. Store them in the platform secret manager as DASHBOARD_KEY and INGEST_KEY. Both must be at least 32 characters. Only the dashboard key permits viewing history or subscribing to live data. The sender key permits POST /api/ingest. Missing keys leave the respective private operations unavailable. Keep secrets out of the frontend build.

For Docker Compose, export both values into the environment and run `docker compose up --build`. Route HTTPS to the frontend on port 5173. Compose persists SQLite on the incidents volume. For the single-container Dockerfile use port 7860, attach writable persistent storage at /state and set INCIDENT_DB=/state/incidents.sqlite3. Containers ship the BGL benchmark models. For real application data, validate a baseline trained for your service before relying on alerts.

Configure the reverse proxy to pass Authorization and WebSocket upgrades on /ws/logs. Set request body and rate limits, allow long inference requests and configure appropriate socket timeouts. Do not cache private API responses. Check /api/health and verify /api/incidents returns 401 without a key. Unlock the UI, then test the actual sending process in Connect.

## Forwarding

Set INGEST_KEY on the machine running your service. Choose a source name, download forward.py from Connect and run `tail -n 0 -F application.log | python3 forward.py`. The Python 3 sender flushes after 20 lines, three seconds or EOF. It stops on transport errors. Use a managed collector with durable buffering for delivery guarantees. Requests accept up to 8,192 characters per line. A browser test verifies the dashboard path only. Check the source receipt after starting the external process.

Use sanitized logs. Redis can hold raw entries, SQLite retains up to 500 diagnoses with evidence, and configuring OpenRouter permits external processing. Canceling a file stops further client batches but the server may finish the current one. No automatic secret removal, per-user permissions, or model accuracy guarantee is provided.
