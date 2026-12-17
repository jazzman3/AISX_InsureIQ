# AISX InsureIQ v1.0.0
Enterprise Agentic Insurance Decision Intelligence & Automation Platform

Production-oriented reference implementation, locally verified on synthetic data. Not a production insurance adjudication system. Do not ingest real policyholder data until enterprise security, privacy, actuarial and regulatory acceptance. The operational workflow does not use ML scores to decide individual premiums, coverage, eligibility, fraud, payments or claim outcomes.

## Quick start (Windows PowerShell / VS Code)
Use Python 3.13. Open the extracted InsureIQ folder.
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
python -m pytest -q
python scripts/init_env.py
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --env-file .env --no-access-log
```
Open a second terminal in the same folder, activate the environment and run `python scripts/demo.py` on a new database only. Open http://127.0.0.1:8000, enter the viewer token from demo_tokens.json, then click Refresh dashboard. Use analyst token to initiate workflows; reviewer token for independent review through Swagger `/docs`. Health `/health`, readiness `/ready`. The initialization script refuses to overwrite configuration. Keep `.env` and `demo_tokens.json` private. To rotate a token, stop the server, replace its hash in `INSUREIQ_IDENTITIES`, securely distribute the new token, remove the old token, and restart. Do not regenerate the entire configuration without recording identity mappings.

## Architecture
```mermaid
flowchart TD
 A[Submissions and claims] --> B[Validated intake and text extraction]
 B --> C[Approved guideline retrieval and administrative rules]
 C --> D{Deterministic routing}
 D -->|Allowlisted and low exposure| E[Internal index or checklist + audit]
 D -->|Human judgment needed| F[Independent review]
 D -->|High exposure, conflict or missing evidence| G[Escalation]
 E --> H[Dashboard and labor value ledger]
 F --> H
 G --> H
 I[Synthetic data] --> J[GLMs and classification research]
 J --> K[Calibration and benchmark registry]
 K --> H
 H --> L[Optional read-only MCP gateway]
```
See docs/architecture.md and docs/coe.md. No external system is mutated. The agent trace represents deterministic services, not LLM agents. The research registry stores metrics and seeds, not deployable model weights. No cross-AISX integration is active.

## Configuration and Docker
`INSUREIQ_DB` defaults to `data/insureiq.sqlite`. `INSUREIQ_IDENTITIES` is a JSON map of SHA-256 hashes of high-entropy bearer tokens to objects with `role`, `actor` and `org`. `scripts/init_env.py` generates four identities in the demo organization. Configure unique identities per organization and person; a role name is not an enterprise user ID. Use secret management and identity provider integration before real deployment. Start with `docker compose up --build -d` after generating .env. Compose publishes only localhost and uses a named volume. Docker runtime is unverified. Never run `docker compose down -v` unless deliberately deleting that volume. Stop with `docker compose down`.

## Workflow and permissions
All `/api/` endpoints require a bearer token. Admin and analyst create cases, documents, runs, synthetic benchmark candidates and value estimates. Independent admin/reviewer approves general guidelines (not case documents). Reviewer records review dispositions, evaluates routes and verifies value. Admin independently promotes passing synthetic benchmark versions. Viewer receives redacted case and run lists plus dashboard, model metrics and approved guideline retrieval; cannot execute administrative tasks. All roles are organization scoped. Tasks are unique per case/action; repeated execution reuses the existing index/checklist, rather than refreshing it. Corrected cases require manual reconciliation and a new case. No external notifications, mutable policy records or payments.

1. Create a case with `kind` (`submission` or `claim`), `reference`, `summary`, `exposure` (`low`, `medium`, `high`; default medium). Exposure and conflict flags are operator supplied, not predictions.
2. Upload text or base64 text-based PDF via `/api/documents`; provide `case_id` for case evidence. Scanned PDFs are rejected when no text is extracted. Extracted labels: Reference, Incident date, Document type, Description. Review extraction manually. PDF byte/processing limits need additional isolation in production.
3. Add a separate general guideline with exact standalone lines `index_documents` and/or `create_intake_checklist` only for approved administrative actions. An independent admin/reviewer approves the guideline. No case document is treated as a guideline. Exact line convention is a demo policy mechanism, not full policy lifecycle management.
4. POST `/api/workflows` with case_id, task and conflict. Missing case evidence, high exposure or conflict escalates. Low exposure + case evidence + matching approved directive + allowlisted task automates an internal document inventory or pending checklist. Other requests go to review. Evidence completeness here means summary/document presence only; no factual verification or confidence probability is inferred.
5. Reviewer POST `/api/workflows/{id}/review` with disposition (`acknowledge`, `request_information`, `refer_specialist`) and note. The review is administrative, not an insurance outcome. Evaluate expected route independently using `/api/workflows/{id}/evaluate`.
6. Record operational labor estimate via `/api/value`; reviewer independently verifies via `/api/value/{id}/verify`. Value = (baseline minutes - actual minutes) * volume * hourly cost in dollars / 60. Negative estimates allowed. Not audited profit, loss avoidance, or actual cash savings.

## API reference
Use `/docs` for complete schemas and Try it out. `Authorization: Bearer TOKEN` header.
| Method | Endpoint | Purpose |
|---|---|---|
| GET | /health, /ready | Liveness/readiness |
| POST/GET | /api/cases | Register/list cases |
| POST | /api/documents | Extract and store text |
| POST | /api/documents/{id}/approve | Approve general guideline |
| POST | /api/retrieve | Approved evidence excerpts |
| POST/GET | /api/workflows | Route/list administrative runs |
| GET | /api/tasks | Internal index/checklist inventory |
| POST | /api/workflows/{id}/review | Independent review |
| POST | /api/workflows/{id}/evaluate | Expected-route comparison |
| POST | /api/models/train | Fit synthetic models and register metrics |
| GET | /api/models | Model research registry |
| POST | /api/models/{id}/promote | Promote or restore passing benchmark |
| POST | /api/value | Record labor-value estimate |
| POST | /api/value/{id}/verify | Independently verify estimate |
| GET | /api/dashboard | Operational/model reporting |
| GET | /api/audit/verify | Verify organization audit chain |

## Statistical models
`app/ml.py` generates 2,400 synthetic examples (1,440 train, 480 calibration, 480 held-out). It fits logistic regression, random forest, Isolation Forest, exposure-weighted Poisson frequency, Gamma severity and a separate logistic calibration mapping. The data are generated in ordered partitions, not a genuine chronological insurance dataset. No raw personal data, protected attributes or individual insurance outcomes are evaluated. Reported AUC/PR-AUC, Brier, log loss, calibration curves, GLM deviances and document-count slices are synthetic diagnostics. Slice metrics do not establish demographic fairness. Calibration may worsen held-out Brier score (as it does for seed 42). The fixed gate uses held-out performance; do not tune against that holdout. Use separate validation/release sets for real model selection. Research training discards fitted model objects; seed and metrics are retained. Promotion changes the active reporting benchmark only, not a serving model. Rollback means re-promoting an independently approved passing prior benchmark. No model drift service, live model inference or actual actuarial ratemaking is included.

## Optional MCP
Install `pip install -r requirements-mcp.txt`. Set `INSUREIQ_MCP_TOKEN` to a viewer token, and optionally `INSUREIQ_API` (default http://127.0.0.1:8000). Start `python -m app.mcp_gateway` using stdio from an MCP client. Tools: portfolio_dashboard and approved_guidelines. No actions exposed. SDK and protocol execution not validated locally. Never expose bearer tokens in a committed MCP configuration.

## Operations
Run `python -m pytest -q` before release. Local HTTP demo results are saved in `docs/synthetic_demo.txt`; rerun against a fresh database. Use `python scripts/backup.py data/insureiq.sqlite backups/insureiq.sqlite` after creating the backups directory. Stop application before restore; preserve current DB and sidecars, restore a verified backup to a clean path, restart and validate audit chain, row counts and health. Use encrypted backups and test restoration. Audit chain is tamper-evident only, not immutable; externally anchor it and restrict storage access. Rotate credentials on suspected compromise, isolate instance, preserve logs and backup, investigate before resuming. No production SLA, load test or vulnerability assessment has been performed. Viewer labels should be non-sensitive. Do not expose public endpoints without TLS, rate limiting, SSO, protected network and threat review.

## Release status
28 local tests passed; local Uvicorn HTTP demo completed. Docker, MCP protocol and browser visual verification not performed. Production gaps include external identity/authorization, document-level access, policy revocation/expiry, OCR, semantic/vector search, true LLM/LangGraph agents, model artifact serving, real-world validation, fairness and drift, distributed processing, high availability, alerting, external integrations, secure retention/deletion and independent security assessment. See docs/coe.md and the deployment manual for acceptance checklist.
