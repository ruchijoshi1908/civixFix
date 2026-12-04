# CivicFix — AI Citizen Grievance Triage, Deduplication & Accountability

CivicFix is a hackathon-grade civic service prototype for PS-18. It turns citizen reports into structured municipal work items and closes the loop with automatic service-category routing, field-worker evidence, citizen verification and an auditable admin workflow.

## End-to-end flow

Citizen login or guest demo → multilingual text/voice complaint → optional camera or gallery photo → current or manually entered location → civic classification → duplicate detection → explainable priority → automatic category-aware worker routing → field-worker notes and live before/after photos → citizen verification → admin review → citizen rating/review.

## Technology stack

### Frontend

- React 18.3.1 — citizen, admin and field-worker interfaces.
- TypeScript 5.7.2 — typed UI/API contracts.
- Vite 6.0.5 — development server and bundling.
- Tailwind CSS 3.4.17 + custom CSS — public-service UI and operations console.
- React Router 6.28.0 — route protection and navigation.
- Leaflet 1.9.4 + React-Leaflet 4.2.1 — admin/field spatial views.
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

## Automatic worker network

CivicFix provisions exactly **12 field-worker accounts: two workers for each of six AI-routable categories**.

| AI category | Department |
|---|---|
| `pothole` | Pothole Response |
| `garbage` | Garbage & Waste |
| `streetlight` | Streetlight Maintenance |
| `drainage` | Drainage Response |
| `road_infrastructure` | Road Infrastructure |
| `water_supply` | Water Supply |

After AI classification, the router checks only the matching category. It prefers an available worker, then the lowest active workload, and enforces the configurable capacity limit (`MAX_ACTIVE_CASES_PER_WORKER`, default 3). When both workers are at capacity, the issue remains `OPEN` and enters that category queue. When capacity is released, the queue is automatically filled.

## Complaint photos and verification evidence

Citizen complaint photos are optional. Citizens can use the live camera or select a suitable existing photo from their device; uploaded photos are checked for civic relevance but are not treated as live, geotagged evidence. A complaint can also be submitted without a photo when its location is supplied.

Field-worker completion evidence and citizen after-work verification still require the live camera and capture location through the reusable `LivePhotoCapture` component. The backend enforces this for those evidence endpoints.

Evidence paths:

- Citizen complaint: optional live camera or gallery photo; live capture location is recorded when available.
- Field-worker completion: live camera + GPS.
- Citizen after-work confirmation: optional live camera + GPS.

## Resolution evidence

CivicFix stores the field-worker completion evidence and the optional citizen after-work evidence as separate records. When both exist, the system compares:

- visual similarity using lightweight OpenCV signals
- location distance between captures
- combined verification score

A sufficiently consistent pair becomes `verified` and can move the issue to `RESOLVED`; ambiguous evidence becomes `needs_review`. Admins can explicitly confirm or reject the evidence pair. The matcher is a decision-support signal, not forensic proof.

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

The landing page's **Explore demo** option starts a signed, fictional demo session without registration, an email address, or a password. The citizen, authority, and field-officer views share the same sandbox records. The role switcher and reset control stay visible while exploring.

The guest demo uses its own database (`GUEST_DEMO_DATABASE_URL`, default `civicfix-guest-demo.db`) and demo-prefixed uploaded files. The backend selects this database only for server-signed guest-demo tokens; production tokens and unauthenticated requests continue to use `DATABASE_URL`. Account registration or password sign-in performed with an active guest token stays in the guest database and receives a guest-scoped token. The reset action is scoped to the guest database and its demo uploads; it cannot reset the live database. Never configure the guest demo URL to point at the production database.

Demo sample image uploads are accepted only with a guest-demo token and are labeled as sample uploads rather than live-camera evidence. Classification, duplicate matching, routing, and priority calculations use the existing application logic; SMS/OTP delivery is not part of the guest demo.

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
- `/login` — citizen OTP or email-password / admin email-password / service-worker email-password portal
- `/register` — citizen email-password registration
- `/report` — citizen complaint intake
- `/complaints` — citizen complaint history, optional after-work evidence and feedback
- `/track` — public complaint tracking
- `/admin` — municipal operations console
- `/field-officer` — category-specific field-service work queue

## Credentials

`CIVICFIX_LOGIN_CREDENTIALS.txt` contains the complete hackathon/demo credentials for 5 admin accounts and 12 workers. It is intentionally ignored by Git. Rotate all passwords and remove demo credentials before real production use.

## Data and responsible AI

The project uses curated/synthetic campus-style demo data plus a processed historical NYC 311 reference file. The historical data is contextual reference data, not a live municipal feed.

Duplicate detection, image relevance and completion-image matching are probabilistic/heuristic decision-support signals. Human review remains part of the workflow.

## Deployment

Backend: Render + PostgreSQL.
Frontend: Vercel.
Persistent image storage requires a persistent disk/object store in production because local Render filesystem storage is ephemeral.

See `DEPLOYMENT.md` and `FIELD_OFFICER_SETUP.md` for deployment and worker routing details.
"# CIVICFIX" 
