# Government/Admin staff management

CivicFix has two user-facing roles: Citizen and Government/Admin. Internal personnel remain assignable staff records managed from `/admin`; they have no separate login, role selector, demo session or dashboard.

## Internal staff records

The Admin dashboard can review staff capacity and assign/reassign an existing staff record to a complaint. Assignments are selected by service category, and status changes, work evidence and resolution notes are recorded by Admin on behalf of the authority.

The staff roster is operational data, not a list of accounts citizens can access. Do not provision passwords or distribute staff sign-in credentials. Existing legacy `field_officer` user records are migrated to a non-authenticating internal staff role; authentication rejects that role.

## Evidence and resolution

Government/Admin attaches work evidence from the Admin complaint view using live camera and geolocation. Citizens may submit a separate after-work photo and verify or dispute the resolution. Image/location comparison is a decision-support signal, not forensic proof.

Keep internal notes private in the Admin audit trail. Use the official-response field for citizen-visible updates. A citizen-facing explanation is required before an issue can be marked resolved.
