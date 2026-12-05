# CivicFix workflow notes

CivicFix exposes exactly two user-facing roles:

- **Citizen** — report issues, review/correct AI categorization, track own complaints, view official responses and evidence, and verify or dispute resolution.
- **Government/Admin** — manage the complete complaint lifecycle from one dashboard, including classification review, responsibility decisions, internal staff assignment, status, evidence, and official responses.

Internal personnel remain non-authenticating assignment records. There is no separate field-personnel login, portal, demo persona or dashboard.

## Preserved capabilities

- Multilingual citizen interface, voice input and native-script classification.
- Category correction, duplicate detection and explainable priority scoring.
- Location capture/manual selection and Civic Responsibility Intelligence confidence handling.
- Isolated shared Citizen/Admin guest demo data.
- Admin responsibility confirmation/override audit history.
- Citizen resolution verification/dispute and resolution evidence matching.

## Evidence and privacy

Admin work evidence and optional citizen after-work evidence are stored separately. Image/location comparison is a decision-support signal, not forensic proof. Internal Admin notes and responsibility audit details are not exposed in citizen complaint responses; citizen-facing updates use the official-response record.
