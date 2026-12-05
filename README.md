# CivicFix — AI Citizen Grievance Triage, Deduplication & Accountability

CivicFix is a civic service prototype for citizen reports, explainable triage and accountable Government/Admin follow-up. It has exactly two user-facing roles: Citizen and Government/Admin. Internal personnel remain assignable staff records managed by Admin.

## End-to-end flow

Citizen demo or sign-in → report an issue → review/correct AI category → duplicate detection and explainable priority → track own complaint → Government/Admin reviews responsibility, assigns internal staff, records progress/evidence and sends an official response → citizen verifies or disputes resolution.

## Technology stack

### Frontend

- React 18.3.1 — citizen and Government/Admin interfaces.
- TypeScript 5.7.2 — typed UI/API contracts.
- Vite 6.0.5 — development server and bundling.
- Tailwind CSS 3.4.17 + custom CSS — public-service UI and operations console.
- React Router 6.28.0 — route protection and navigation.
- Leaflet 1.9.4 + React-Leaflet 4.2.1 — Admin spatial views.
- OpenStreetMap — map tiles without a Google Maps API key.

### Backend

- FastAPI 0.115.6 — REST API and workflow orchestration.
- SQLAlchemy 2.0.36 — relational data access.
- SQLite — local development database.
- PostgreSQL — deployment database through `DATABASE_URL`.
- Pydantic 2.10.3 — request/response validation.

### AI / computer vision

- Scikit-learn 1.5.2 — TF-IDF and Multinomial Naive Bayes models.
- Multilingual character n-gram model — native-script civic classification for validated supported Indian languages.
- Civic vocabulary + script/language detection — multilingual canonicalization without requiring citizen translation.
- TF-IDF cosine similarity + 250 m spatial gate — duplicate grouping.
- Explainable additive priority engine — severity, recurrence, location importance, age and public impact.
- Pillow + OpenCV — image validation, civic-relevance heuristics and completion-photo consistency.
- Haversine distance — geospatial evidence matching and proximity checks.

Voice capture uses browser SpeechRecognition / webkitSpeechRecognition. The browser performs speech-to-text; CivicFix's backend then processes the resulting text.

## Multilingual AI

The citizen UI offers 23 Indian-language choices. Backend complaint classification has strongest validated native-language coverage for English, Hindi, Marathi, Gujarati, Bengali, Tamil, Telugu, Kannada, Malayalam, Odia, Punjabi and Urdu.

Example:

`आमच्या रस्त्यावर खूप मोठा खड्डा आहे`

→ Marathi detection
→ native-script civic features
→ `pothole`
→ confidence + supporting terms

The original citizen text is preserved. CivicFix does not require the citizen to translate the complaint into English.

## Admin-managed internal staff

CivicFix provisions internal staff records for assignment coverage across six categories. These are not user accounts and cannot sign in.

| AI category | Department |
|---|---|
| `pothole` | Pothole Response |
| `garbage` | Garbage & Waste |
| `streetlight` | Streetlight Maintenance |
| `drainage` | Drainage Response |
| `road_infrastructure` | Road Infrastructure |
| `water_supply` | Water Supply |

After AI classification, Government/Admin can assign an internal staff record from the matching service category. Capacity-aware routing may leave issues queued when available staff are at capacity. Admin manages status and progress on behalf of assigned personnel; no separate staff portal exists.

## Complaint photos and verification evidence

Citizen complaint photos are optional. Citizens can use the live camera or select a suitable existing photo from their device; uploaded photos are checked for civic relevance but are not treated as live, geotagged evidence. A complaint can also be submitted without a photo when its location is supplied.

Government/Admin work evidence and citizen after-work verification require live camera capture and geolocation through the reusable `LivePhotoCapture` component. The backend enforces this for those evidence endpoints.

Evidence paths:

- Citizen complaint: optional live camera or gallery photo; live capture location is recorded when available.
- Government/Admin work evidence: live camera + GPS.
- Citizen after-work confirmation: optional live camera + GPS.

## Resolution evidence

CivicFix stores Government/Admin work evidence and optional citizen after-work evidence as separate records. When both exist, the system compares:

- visual similarity using lightweight OpenCV signals
- location distance between captures
- combined verification score

A sufficiently consistent pair becomes `verified` and can be reviewed by Admin; ambiguous evidence becomes `needs_review`. Admin can explicitly confirm or reject the evidence pair. The matcher is a decision-support signal, not forensic proof.

## Citizen feedback

After a case is resolved, the citizen may optionally submit a 1–5 star rating and written review. This is kept separate from evidence verification so satisfaction is not used as a proxy for proof of physical completion.

## Local setup

Run the backend from the project root so package-relative imports work correctly:

```bash
python -m venv .venv
# Windows PowerShell
.venv\\Scripts\\Activate.ps1
pip install -r backend/requirements.txt
python -m uvicorn backend.main:app --reload --port 8000
```

Open a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Frontend: `http://localhost:5173`
Backend: `http://127.0.0.1:8000`
Swagger: `http://127.0.0.1:8000/docs`

## Public guest demo

The landing page's **Explore demo** option starts a signed, fictional demo session without registration, an email address, or a password. Citizen and Government/Admin sessions share the same isolated fictional records. The role switcher and reset control stay visible while exploring.

The guest demo uses its own database (`GUEST_DEMO_DATABASE_URL`, default `civicfix-guest-demo.db`) and demo-prefixed uploaded files. The backend selects this database only for server-signed guest-demo tokens; production tokens and unauthenticated requests continue to use `DATABASE_URL`. Account registration or password sign-in performed with an active guest token stays in the guest database and receives a guest-scoped token. The reset action is scoped to the guest database and its demo uploads; it cannot reset the live database. Never configure the guest demo URL to point at the production database.

Demo sample image uploads are accepted only with a guest-demo token and are labeled as sample uploads rather than live-camera evidence. Classification, duplicate matching, routing, and priority calculations use the existing application logic; SMS/OTP delivery is not part of the guest demo.

The demo's Bengaluru responsibility result and sample pin are explicitly simulated. They use fictional ward/zone and authority labels and are not an official municipal determination or an authoritative location boundary.

Citizens can sign in with mobile OTP or with an email and password. New citizens can create a password account at `/register`; passwords are salted and hashed before storage. Real mobile OTP delivery requires Twilio Verify credentials. For local OTP testing only, use a separate isolated demo database and explicitly enable demo OTP:

```env
CIVICFIX_DEMO_MODE=true
DATABASE_URL=sqlite:///./civicfix-demo.db
DEMO_DATABASE_URL=sqlite:///./civicfix-demo.db
OTP_DEMO_MODE=true
```

Demo OTP is returned only when the process is explicitly in demo mode and the primary URL matches the isolated demo URL. It is not a production authentication method.

## Deployment environment

Required or strongly recommended variables:

- `DATABASE_URL`: production PostgreSQL URL.
- `GUEST_DEMO_DATABASE_URL`: separate persistent guest-demo database; must not match `DATABASE_URL`.
- `AUTH_SECRET`: long random signing secret.
- `CORS_ORIGINS`: comma-separated frontend origins.
- `UPLOAD_DIR`: persistent writable directory or mounted volume.
- `OTP_PROVIDER`: `twilio` or `auto`.
- `OTP_DEMO_MODE`: `false` outside isolated demonstrations.
- `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_VERIFY_SERVICE_SID`: only for real Twilio Verify delivery.
- `SLA_HOURS_CRITICAL`, `SLA_HOURS_HIGH`, `SLA_HOURS_MEDIUM`, `SLA_HOURS_LOW`.
- `CIVICFIX_DEMO_MODE`: must remain `false` in production.

Never commit real secrets or credentials. SQLite is suitable only for local/demo use; production should use PostgreSQL. Uploaded evidence also requires persistent object storage or a mounted volume.

## Routes

- `/` — citizen landing page
- `/demo` — public interactive guest demo
- `/login` — Citizen OTP or email-password / Government/Admin email-password portal
- `/register` — citizen email-password registration
- `/report` — citizen complaint creation, photograph, GPS/map-pin/manual location, category review, duplicate suggestions and submission receipt
- `/complaints` — citizen complaint history, optional after-work evidence and feedback
- `/track` and `/track/:code` — authenticated citizen tracking by complaint ID; citizens can view only their own complaints
- `/admin` — Government/Admin dashboard for incoming complaints, responsibility review, internal staff assignment, status, evidence and official responses

Internal staff records have no sign-in credentials. Demo Admin credentials are provided only for local demo setup; never use them in production.

## Data and responsible AI

The project uses curated/synthetic campus-style demo data plus a processed historical NYC 311 reference file. The historical data is contextual reference data, not a live municipal feed.

Duplicate detection, image relevance and completion-image matching are probabilistic/heuristic decision-support signals. Human review remains part of the workflow.

### Civic Responsibility Intelligence data status

Responsibility Intelligence currently supports Bengaluru as its explicit city scope. The backend accepts operator-configured GeoJSON boundaries (`CIVICFIX_BOUNDARIES_FILE`) and category/jurisdiction/asset-ownership rules (`CIVICFIX_RESPONSIBILITY_RULES_FILE`). Boundary collections must identify `city_slug: "bengaluru"` and cite their source; features may provide `ward`/`ward_name`, `zone`/`zone_name`, jurisdiction, and service-area fields. A rule must identify the city, category, organization, department and source. Mark a result verified only when the boundary source is explicitly verified and the issue-specific asset-ownership rule sets `ownership_verified: true`. Office, supervisory authority and named official details are returned only when their corresponding source fields are supplied. Without verified boundary and ownership inputs, results remain uncertain and require review; category or coordinates alone never establish BBMP, BWSSB, BESCOM, NHAI or other responsibility.

No Bengaluru ward/zone boundary, service-area geometry or issue-specific road/utility ownership dataset was retrieved, validated or bundled for this implementation. The checked official source catalog is recorded in [`backend/data/bengaluru_sources.json`](./backend/data/bengaluru_sources.json):

- BBMP's official portal is a candidate source for ward/zone records, but was unavailable during the check and no boundary or office record was retrieved.
- The Karnataka GIS Geoportal is a potential official geographic-layer source, but access was denied during the check and no Bengaluru layer was verified.
- BWSSB's official sitemap lists Jalapatha asset visualization, service stations, offices and contact information; no service-area geometry or issue-specific asset record was retrieved.
- BESCOM's official sitemap lists HT/LT line details, GIS enumeration of IPs and DTCs, and officer/staff resources; no subdivision boundary or issue-specific asset record was retrieved.
- The Karnataka government contact directory landing page was verified, but no complaint-specific local office or official was resolved.

These pages verify that source catalogs exist, not that any organization owns a particular complaint asset. The catalog does not map complaints to these bodies. Obtain and validate the specific jurisdiction and asset records, source dates and licensing before configuring production mappings. Admin confirmation and overrides require an evidence source and reason; each decision stores before/after responsibility snapshots in the audit history.

In the isolated guest database only, the demo reports a clearly labelled simulated Bengaluru sample result. It is always a `probable_match`, requires administrator review, and does not create or imply an official responsibility record. Administrative confirmation/override is separately audited per civic case.

## Deployment

Backend: Render + PostgreSQL.
Frontend: Vercel.
Persistent image storage requires a persistent disk/object store in production because local Render filesystem storage is ephemeral.

See `DEPLOYMENT.md` and `ADMIN_STAFF_GUIDE.md` for deployment and internal staff assignment details.
"# CIVICFIX" 
