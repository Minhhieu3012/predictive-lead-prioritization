# US-20 Vietnam Storage & Subprocessor Inventory

**Version:** 1.0  
**Prepared:** 2026-12-06  
**Status:** `PENDING_LOCATION_EVIDENCE_AND_CONTROLLER_SIGNATURE`  
**Scope:** SongNhat AI-02 lead-prioritization pilot; SEC 03, SEC 04, VN 05

> This is a controlled sign-off record, not a completed legal attestation. The repository does not identify a production hosting provider, backup region, export destination, or network-egress evidence. Do not represent Vietnam-only processing or zero actual cross-border transfers as verified until the evidence and signatures below are completed.

## 1. Controller and processor responsibilities

| Party | Role | Documented responsibilities |
|---|---|---|
| SongNhat | Data Controller | Determines purpose, lawful basis, data scope, notices and retention; approves processors/subprocessors in writing; handles data-subject requests and controller-side incident decisions. |
| Team 08 | Data Processor | Processes only on documented SongNhat instructions; limits access to authorized staff; protects and returns/deletes data as instructed; supports incident, rights-request and audit obligations; does not reuse data or train an external model. |

This allocation is a project record and requires confirmation in the executed data-processing agreement.

## 2. Processing and storage inventory

| Component | Repository evidence / configured behavior | Required location | Verification |
|---|---|---|---|
| Operational SQLite database | Path selected through `DATABASE_PATH`; runtime host and volume are not specified here | Vietnam | **Unverified** — attach deployment path, hosting account and provider region evidence |
| Security and incident logs | `security_audit_logs` and `incident_holds` are in the operational SQLite database | Vietnam | **Unverified** — same evidence as database, plus retention/access proof |
| Backups | Application backup directory is `data/backups`; physical storage and replication region are deployment-specific | Vietnam, including replicas and disaster recovery | **Unverified** — attach provider/region and replication configuration |
| Application exports | Authorized API export is returned to the caller; client-side storage is outside this repository | Vietnam; recipients must store only in approved locations | **Unverified** — identify recipients, transfer path and retention controls |
| Drill reports | `artifacts/us20/incident_drill_report.json` and `.md`; drill evidence must not contain production personal data | Vietnam-controlled repository/storage | Confirm actual repository hosting and backup region |
| Model and package artifacts | Model files and Python dependencies are local repository artifacts; no external model API is configured in the inspected source | Vietnam for data-bearing artifacts | Repository inspection only; verify deployment and build/telemetry egress separately |

## 3. Subprocessor register

| Entity / service | Function | Data exposed | Location | Approval |
|---|---|---|---|---|
| None identified in the inspected repository | No third-party data-processing service is configured in the inspected application source | Not established for the deployed environment | Not established | No approval can be inferred |
| Production hosting, database, backup, monitoring, email and support providers | Must be completed from the deployment and contract records | Must be documented per provider | Must be evidenced as Vietnam or separately assessed and approved | Written SongNhat approval required before data access |

`No subprocessor identified in source` is not an attestation that the deployed service has no subprocessors. Team 08 remains the named Data Processor, not a subprocessor.

## 4. Cross-border transfer and retention controls

- **Policy:** no cross-border transfer is authorized by this inventory. Any transfer or remote access from outside Vietnam requires prior legal review, documented transfer assessment, and written SongNhat approval.
- **Observed status:** actual transfer status is **unverified** until production egress, cloud-region, support-access, backup-replication and export-destination evidence is attached.
- **Retention baseline:** raw exports 30 days; audit/queue logs 12 months; rotating backups 35 days, subject to the approved controller schedule and applicable law.
- **Controls:** restrict outbound network access; record approved export events; restrict exports to `ADMINISTRATOR` and `MODEL_REVIEWER`; review subprocessor access and locations at onboarding and on material infrastructure changes.

## 5. Legal instruments for counsel review

This inventory records the instruments requested for the project review; it does not independently determine their current validity, commencement, applicability, or satisfy any filing/assessment requirement.

| Instrument | Review topic |
|---|---|
| Law 91/2025/QH15 | Personal data protection |
| Decree 356/2025/ND-CP | Personal data protection implementation |
| Law 134/2025/QH15 | Artificial intelligence |
| Decree 142/2026/ND-CP | AI implementation |
| Decision 33/2026/QĐ-TTg | High-risk AI system list |
| Law 116/2025/QH15 | Cybersecurity |

## 6. Evidence required to close

1. Production architecture and `DATABASE_PATH` owner, including primary and replica regions.
2. Hosting, backup, monitoring, support and email provider names, locations, contracts and subprocessor lists.
3. Backup replication/restore-region evidence and retention configuration.
4. Network-egress and remote-support access review confirming whether any cross-border access or transfer occurred.
5. Approved export recipients and confirmation of Vietnam storage/retention at each destination.
6. Executed controller-processor agreement and written SongNhat approvals for every subprocessor.
7. Legal counsel review of the listed instruments and confirmation of applicable assessments/notifications.

## 7. Sign-off

Signatures are intentionally blank; this file must not be treated as signed until the named representatives complete the fields.

| Signatory | Organization / role | Decision | Date | Signature / reference |
|---|---|---|---|---|
| Authorized privacy/legal representative | SongNhat — Data Controller | Pending |  |  |
| Authorized security/technical representative | SongNhat — Data Controller | Pending |  |  |
| Authorized delivery representative | Team 08 — Data Processor | Pending |  |  |

