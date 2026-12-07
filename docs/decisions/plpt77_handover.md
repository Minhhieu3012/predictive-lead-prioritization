# PLPT-78: Gate G3/G4 Evidence Decisions

## Status

- **G3 technical acceptance:** the dossier recommends approval.
- **G4 commercial expansion:** prerequisites are established; the commercial decision is deferred to real-data evaluation.
- **Evidence limitation:** pilot and benchmark measurements use controlled synthetic data; real SongNhat ROI and real-data model lift remain unverified.

This decision record summarizes the current dossier. It is not approval to expand commercial investment or enable predictive serving.

## 1. Evidence Sources

- Human-readable dossier: [`pilot_evidence_and_gate_g3_g4_dossier.md`](../governance/pilot_evidence_and_gate_g3_g4_dossier.md)
- Versioned evidence JSON: [`gate_g3_g4_evidence_dossier.json`](../../artifacts/gate_g3/gate_g3_g4_evidence_dossier.json)
- Dossier ID: `DOSSIER-GATE-G3-G4-DEL03-20261130`
- Dossier version: `1.0.0`
- Jira story references include `PLPT-78`.

## 2. Gate G3 — Technical Pilot Acceptance

The dossier records the following evidence:

- **Control fixtures:** 40/40 passed, zero failures.
- **Workspace latency:** measured `p95 = 0.082s` against a `3.0s` target.
- **Supervised pilot:** 20 business days, meeting the 20-day minimum.
- **Operational effort:** triage effort reduced by `41.67%`, above the `20%` target.
- **Contract SLA:** on-time rate measured at `100%` against a `95%` baseline; due-date non-inferiority is recorded as true.
- **Drift monitoring:** 20 snapshots, average score coverage `95.8%`, and automatic retraining disabled.

The dossier recommends `APPROVED_TECHNICAL_ACCEPTANCE` while retaining `RULES_BASELINE`. This technical acceptance is separate from commercial expansion.

## 3. SEC 05 — Segment and Proxy Review

The dossier records a SEC 05 / DAT 08 review of region, business-size tier, enquiry channel, and historical account status. It reports segment coverage and missingness and specifies fallback to `RULES_BASELINE` or the unscored queue for unsupported segments.

The dossier explicitly disclaims unsupported claims of mathematical fairness. The source schema also identifies `industry_at_t0` for bias/coverage analysis, but the current dossier's reviewed dimensions do not include that field. This remains an evidence gap; the current SEC 05 report must not be interpreted as covering every documented dimension.

## 4. Gate G4 — Handover and Commercial Closure

The JSON dossier records:

- `PREREQUISITES_ESTABLISHED_PENDING_COMMERCIAL_REVIEW`
- `DEFERRED_TO_REAL_DATA_EVALUATION`
- serving mode retained as `RULES_BASELINE`

The human-readable dossier lists handover, TCO/workload terms, backup/replay and incident drills, portable exit validation, and the 60-day outcome follow-up plan as G4 prerequisites. No commercial expansion approval is asserted.

## 5. Data and Approval Limitations

The dossier discloses that pilot telemetry and benchmarks are synthetic, that no real SongNhat customer data was processed, and that real commercial ROI and real-data lift remain unverified. Approval of the technical pilot therefore does not establish commercial effectiveness or causal sales impact.

The dossier includes version and generation-time metadata plus approval roles and dates. The SEC 05 industry-dimension gap above remains open for review before treating the segment audit as complete.
