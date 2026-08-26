# V5 Evaluation and Release Plan

## Purpose

V5 converts the project's architecture, safety, and recovery demonstrations
into a measured portfolio release. It does not treat development-set results
as production accuracy. The phase separates development, calibration, and
sealed held-out evidence so that reported metrics remain interpretable.

## Reconciled sequence

### V5.0 - Release reconciliation

Freeze the implementation baseline, reconcile documentation and release
artifacts, and confirm that Python, dashboard, Docker, and offline audit gates
agree before evaluation work begins.

### V5.1 - Canonical cost and telemetry ledger

Produce a reconstructable per-investigation ledger from durable paid-operation
receipts, provider usage, search counts, and trace records. Separate measured
charges, plan-billed searches, estimates, and unknown usage instead of showing
an unjustified zero.

### V5.2 - Complete paid-operation receipt coverage

Give every paid-capable search, fetch, and model operation a stable identity
across retry, failure, cancellation, checkpoint recovery, and restart. A
completed receipt must prevent a duplicate charge; an ambiguous in-flight
receipt must fail closed.

### V5.3 - Evaluation contract freeze

Freeze datasets, split policy, metrics, thresholds, provider budgets,
non-reuse rules, and comparison protocols before new evaluation calls. The
declared design uses:

- 40 development claims;
- 20 calibration claims;
- 40 new sealed held-out claims;
- non-overlapping origin families where required;
- explicit human annotation and distinct approval;
- one-time held-out execution after authorization.

### V5.4 - Broader benchmark development pilot

Use development data to diagnose retrieval coverage, challenger gain, stance,
typed verification, report grounding, citation completeness, and unnecessary
review escalation. Remediation and replay remain development-only. The final
V5.4 closure records both improvements and unresolved weaknesses without
claiming population-level accuracy.

### V5.5 - Held-out quality evaluation

Execute the frozen quality protocol on eligible, independently reviewed data.
Measure verdict quality, citation precision and completeness, retrieval
coverage, source independence, typed verification, unsafe-publication
blocking, cost, and latency. No tuning is permitted from held-out outcomes.

### V5.6 - Supervisor and multi-agent ablation

Compare the same frozen cases across direct, single-role, no-challenger, and
full supervised multi-agent paths. Promotion requires a material quality or
coverage gain that justifies additional cost and latency.

### V5.7 - Review routing and operational reliability

Measure false escalations, missed blockers, recovery, cancellation,
concurrency, duplicate paid operations, accessibility, and security. Review
routing is assessed separately from verdict correctness.

### V5.8 - Final promotion decision

Publish a final ADR, metric summary, hashed evaluation report, limitations,
and explicit go/no-go decision. Only results from the frozen protocol may be
presented as V5 metrics.

## Evaluation boundaries

- Development data may guide remediation; calibration and held-out data may
  not.
- Prior phase claims are regression fixtures, not fresh evidence of quality.
- Readiness is a deterministic completeness signal, not a probability.
- Relevance is topical match, not truth, authority, or confidence.
- Human approval does not make ineligible evidence publication-safe without a
  recorded remediation.
- Failed and cancelled paid operations retain cost information or an explicit
  conservative unknown bound.
- Provider calls require a frozen budget, receipt identity, capacity preflight
  when applicable, and explicit authorization.

## Portfolio evidence retained in Git

The public repository retains product code, tests, approved and sanitized
benchmark workbooks, evaluation contracts, consolidated closure reports, and
final audit summaries. Intermediate canaries, capacity checks, replay
authorizations, raw provider responses, and local development diaries remain
ignored. This keeps the release reproducible without obscuring the product in
hundreds of transient files.
