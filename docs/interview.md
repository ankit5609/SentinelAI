# Presenting SentinelAI

## 45-second introduction

“An alert tells an operator something changed. My project also retrieves a troubleshooting procedure and shows which logs triggered the investigation. I trained a sequence model and a statistical detector on normal logs. A later test exposed a problem with the original benchmark. The combined detector caught every positive window but raised 2,758 false alarms. That taught me to measure operator workload alongside recall. I can show how a simulated database failure becomes a saved incident and how the system selects a runbook.”

## Walk through one alert

1. Run the demo and simulate normal traffic, then a Postgres deadlock. Select the red bar. Point out the transaction and lock evidence.
2. Trace [routes](../backend/app/api/routes.py) into [scoring](../backend/app/ml/pipeline.py). Explain why masking IDs helps nearby events share a template. Check the score and error fraction in the API response.
3. Open the [agent](../backend/app/rag/rca_agent.py). Trace the retrieval query into the [retriever](../backend/app/rag/retriever.py) and compare the cited [runbook](../backend/knowledge_base/postgres_deadlock_runbook.md) with the proposed action.
4. Reload and find the saved diagnosis. Explain why history survives while live counters reset on server restart.
5. End with the held-out benchmark. State explicitly that the demo uses a separate synthetic model.

## Questions to practise

**Why Isolation Forest over a one-class SVM?** Random splits give a computationally simple baseline on sparse TF-IDF plus window statistics. An SVM would require kernel and scale decisions. No head-to-head SVM experiment was run.

**Why an LSTM over a transformer?** The input is only 20 tokens long. A small recurrent encoder compresses the window into its final hidden state. A decoder repeats that representation across time and predicts token logits. Padding is ignored in cross-entropy. A transformer remains an untested alternative.

**Why Drain3?** Masking converts changing identifiers into stable placeholders. Drain3 clusters similar messages using a fixed-depth tree. Matching without updating the tree preserves the training vocabulary. Unseen templates share an unknown token, which loses distinctions.

**Why train on normal logs?** This provides a baseline for novelty without listing every failure type. Filtering out alerts can join originally separated training events. A cleaner experiment would train on contiguous normal runs. Forest calibration uses labels, so the full method is semi-supervised.

**How did you set thresholds?** LSTM uses mean training loss plus three standard deviations. The original forest used its 95th training percentile. Validation F1 selected a lower cutoff. The 60/40 blend and 25% error rule are heuristics. Do not claim optimal weights.

**Why use the ensemble?** On the later split it missed zero positive windows versus 2,535 for LSTM alone, but added 2,047 false alarms. For human paging, compare precision at a fixed alert budget and group repeated windows into incidents before choosing.

**Does perfect recall prove reliability?** No. Only 100 template sequences occurred in 10,000 test windows. Persistent faults create many correlated positives. Test additional time blocks and services, and measure time to first detection per incident.

**How did you check leakage?** Strip the BGL tag, split by source order, fit on training only and tune on validation only. Tests check tag removal and boundaries. Raw duplicate checks do not rule out repeated fault patterns. Evaluate a severity-blind version to measure the error rule's contribution.

**Why BM25 and FAISS?** Exact error codes suit lexical search. Embeddings can retrieve paraphrases. FAISS searches vectors. Reciprocal rank fusion sums 1/(60 + rank) across lists, avoiding a need to compare score scales. A cross-encoder then reads each candidate alongside the query. It costs additional latency.

**How do you limit invented diagnoses?** Verify proposed evidence against supplied text and runbook IDs against retrieved candidates. A valid citation can still support an incorrect conclusion. The local fallback reports full grounding by construction. Never present this score as probability of correctness.

**What is PSI?** Sum (current proportion minus baseline proportion) times the log of their ratio across categories. A shift in template frequencies or many unseen templates raises a warning. A deployment can change the distribution without breaking anything.

**How would you handle one million lines per minute?** That is roughly 16,667 lines per second. Partition by service, batch model inference, move retrieval to asynchronous workers and deduplicate incidents. Measure queue lag, loss and end-to-end p95 under replay. The current request-driven API has no verified capacity at that scale.

## Résumé bullets

- Built a FastAPI and React log monitor with WebSocket updates, SQLite incident history and runbook-based diagnosis.
- Benchmarked Isolation Forest and an LSTM autoencoder on 10,000 later BGL windows. Improved forest F1 from 0.456 to 0.822 through validation-based calibration while tracking false alarms.
- Evaluated four retrieval configurations over 34 curated queries and ten runbooks. Hybrid search ranked the correct runbook first for 32 of 34 queries.
