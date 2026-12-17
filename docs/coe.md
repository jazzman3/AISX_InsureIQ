# AI Center of Excellence templates

## Use-case intake and model card
Owner / business purpose / approved administrative action / prohibited uses / data source and lawful basis / data retention / feature list / dataset version / population / train/calibration/validation/test partitions / baseline / metrics and intervals / calibration / subgroup analysis / limitations / review owner / monitoring plan / rollback / sign-offs. Synthetic research models are not insurance decision models. No individual predictions are authorized by this release.

## Decision policy record
Policy ID/version / tenant / task allowlist / source guideline IDs / required fields / independent approver / effective date / expiry / evidence conflict handling / manual escalation / audit destination / test cases / rollback. Current demo directive requires exact standalone action name (index_documents or create_intake_checklist) and independent guideline approval. Expiry, revocation and policy lifecycle are future work.

## Evaluation plan
Pre-register expected routes; sample complete, missing, conflicting, unauthorized, cross-tenant and repeated requests; measure false automation, missing escalations, agreement and turnaround. Require zero unauthorized actions in acceptance suite. For any future ML production workflow require independently held-out real data, calibrated probabilities, exposure-aware GLMs, subgroup fairness, uncertainty, drift detection, business impact analysis, regulatory approval and human oversight. Synthetic metrics cannot meet those requirements.

## Release and handoff
Record git commit, dependency inventory, threat model, schema migration, test evidence, security review, backup restore drill, SLOs, on-call ownership, runbook, deployment approval and rollback decision. Sign off with business, security, privacy, legal, actuarial and operations owners. Do not introduce sensitive decision automation without separate design and approval.

## Incident record
Timestamp / severity / tenant / symptom / scope / suspected cause / containment / evidence preservation / affected data / notification owner / recovery actions / validation / root cause / remediation owner / follow-up date.
