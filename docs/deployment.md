# Deploying SentinelAI for one team

By default the React UI, API and WebSocket share one HTTPS origin. Use a single backend process and replica. Live events, client connections and drift counters are process-local. All dashboard key holders share the same incident history and can see incoming logs. Source names are labels, not access controls. Use separate deployments for independent customers.

## Local demo

Run `./demo.sh` after installing dependencies as described in the README. The launcher generates two local secrets in the ignored directory `backend/demo-artifacts/`. Copy DASHBOARD_KEY into the Connect or Log analyzer unlock form. On macOS use `tr -d '\n' < backend/demo-artifacts/DASHBOARD_KEY | pbcopy`. The tab holds the key in memory until reload. For a local forwarding test, set `export INGEST_KEY="$(cat backend/demo-artifacts/INGEST_KEY)"` in the shell running the sender. Never publish these files.

## Separate frontend on Vercel

Import the GitHub repository with root directory `frontend`, framework Vite, build command `npm run build` and output directory `dist`. Set `VITE_API_BASE_URL` to the HTTPS origin of the running backend, for example `https://your-space.hf.space`. Use the application host without an /api suffix or the huggingface.co catalog path. Rebuild after changing this variable.

On the backend set `FRONTEND_ORIGIN` to the exact production frontend origin, for example `https://your-project.vercel.app`. Restart the backend. Preview domains require their own origin configuration. The browser opens the WebSocket directly on the backend at `/ws/logs`. Keep both private keys on the backend. Never put them in VITE variables.

## Containers

Generate two different random values with `openssl rand -hex 32` twice. Store them in the platform secret manager as DASHBOARD_KEY and INGEST_KEY. Both must be at least 32 characters. Only the dashboard key permits viewing history or subscribing to live data. The sender key permits POST /api/ingest. Missing keys leave the respective private operations unavailable. Keep secrets out of the frontend build.

For Docker Compose, export both values into the environment and run `docker compose up --build`. Route HTTPS to the frontend on port 5173. Compose persists SQLite on the incidents volume. For the single-container Dockerfile use port 7860, attach writable persistent storage at /state and set INCIDENT_DB=/state/incidents.sqlite3. Containers ship the BGL benchmark models. For real application data, validate a baseline trained for your service before relying on alerts.

Configure the reverse proxy to pass Authorization and WebSocket upgrades on /ws/logs. Set request body and rate limits, allow long inference requests and configure appropriate socket timeouts. Do not cache private API responses. Check /api/health and verify /api/incidents returns 401 without a key. Unlock the UI, then test the actual sending process in Connect.

## Forwarding

Set INGEST_KEY on the machine running your service. Choose a source name, download forward.py from Connect and run `tail -n 0 -F application.log | python3 forward.py`. The Python 3 sender flushes after 20 lines, three seconds or EOF. It stops on transport errors. Use a managed collector with durable buffering for delivery guarantees. Requests accept up to 8,192 characters per line. A browser test verifies the dashboard path only. Check the source receipt after starting the external process.

Use sanitized logs. Redis can hold raw entries, SQLite retains up to 500 diagnoses with evidence, and configuring OpenRouter permits external processing. Canceling a file stops further client batches but the server may finish the current one. No automatic secret removal, per-user permissions, or model accuracy guarantee is provided.
