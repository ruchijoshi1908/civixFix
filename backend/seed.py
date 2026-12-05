from datetime import datetime, timedelta, timezone
from sqlalchemy.orm import Session
from . import models, sla_utils
from .data.gazetteer import GAZETTEER
from .ai.pipeline import run_triage, location_importance_of
from .ai.priority import compute_priority
from .responsibility import assess_responsibility, responsibility_matches_department
from .worker_provisioning import provision_accounts


def seed_if_empty(db: Session):
    provision_accounts(db)
    if db.query(models.Location).first() is not None:
        return
    _seed_gazetteer(db)
    _seed_users(db)
    db.commit()
    _seed_complaints(db)
    db.commit()


def _seed_gazetteer(db: Session):
    for entry in GAZETTEER:
        db.add(
            models.Location(
                name=entry["name"],
                aliases=entry["aliases"],
                area_type=entry["area_type"],
                latitude=entry["latitude"],
                longitude=entry["longitude"],
                importance_weight=entry["importance_weight"],
                is_gazetteer=True,
            )
        )


def _seed_users(db: Session):
    provision_accounts(db)


def _hours_ago(h: float) -> datetime:
    return datetime.now(timezone.utc) - timedelta(hours=h)


def _submit(
    db: Session,
    title: str,
    text: str,
    citizen: str,
    hours_ago: float,
    *,
    category: str | None = None,
) -> models.Complaint:
    is_demo = db.info.get("scope") == "guest_demo"
    citizen_user = (
        db.query(models.User)
        .filter(models.User.name == citizen, models.User.role == models.Role.CITIZEN.value)
        .first()
    )
    if not citizen_user:
        citizen_user = models.User(name=citizen, role=models.Role.CITIZEN.value)
        db.add(citizen_user)
        db.flush()
    complaint = models.Complaint(
        citizen_id=citizen_user.id,
        title=title,
        raw_text=text,
        is_simulated=True,
    )
    db.add(complaint)
    db.flush()
    triage = run_triage(db, complaint, selected_category=category)
    issue = triage["issue"]
    issue.is_simulated = True
    if issue.responsibility_result is None:
        responsibility = assess_responsibility(
            issue.latitude,
            issue.longitude,
            issue.category,
            issue.location_text_raw,
            demo=is_demo,
            description=f"{title} {text}",
        )
        responsibility["misrouting_warning"] = bool(
            responsibility.get("suggested_department")
            and not responsibility_matches_department(responsibility, issue.department)
        )
        issue.responsibility_result = responsibility

    submitted_at = _hours_ago(hours_ago)
    complaint.created_at = submitted_at
    issue_opened = issue.created_at if issue.created_at.tzinfo else issue.created_at.replace(tzinfo=timezone.utc)
    if issue.complaint_count == 1 or issue_opened > submitted_at:
        issue.created_at = submitted_at if submitted_at < issue_opened else issue.created_at
    merged = db.query(models.Complaint).filter(models.Complaint.civic_issue_id == issue.id).all()
    max_severity = max((c.severity_hint or 2) for c in merged)
    priority = compute_priority(
        severity_hint=max_severity,
        complaint_count=issue.complaint_count,
        location_importance=location_importance_of(issue),
        created_at=issue.created_at,
        category=issue.category,
        has_verified_image_evidence=False,
    )
    issue.priority_score = priority.total
    issue.priority_band = priority.band
    issue.priority_breakdown = priority.as_list()
    sla_utils.upsert_sla(db, issue)
    for h in issue.status_history:
        h.changed_at = issue.created_at
    db.flush()
    return complaint


def _transition(
    db: Session,
    issue: models.CivicIssue,
    to_status: str,
    changed_by: str,
    note: str,
    hours_after_open: float = 1.0,
    public_message: str | None = None,
):
    old = issue.status
    issue.status = to_status
    if to_status != models.IssueStatus.OPEN.value and changed_by != "Government/Admin":
        issue.assigned_to = changed_by
    if to_status in {
        models.IssueStatus.OPEN.value,
        models.IssueStatus.ASSIGNED.value,
        models.IssueStatus.IN_PROGRESS.value,
        models.IssueStatus.AWAITING_VERIFICATION.value,
        models.IssueStatus.RESOLVED.value,
        models.IssueStatus.REJECTED.value,
    }:
        for complaint in issue.complaints:
            complaint.status = to_status
    when = issue.created_at + timedelta(hours=hours_after_open)
    db.add(
        models.StatusHistory(
            civic_issue_id=issue.id,
            from_status=old,
            to_status=to_status,
            changed_by=changed_by,
            note=note,
            changed_at=when,
        )
    )
    if public_message:
        db.add(
            models.OfficialResponse(
                civic_issue_id=issue.id,
                author="Government/Admin",
                message=public_message,
                created_at=when,
            )
        )
    if to_status == models.IssueStatus.RESOLVED.value:
        issue.resolved_at = when
        if issue.sla_record:
            issue.sla_record.resolved_at = when
            sla_utils.recompute_state(issue.sla_record)


def _seed_complaints(db: Session):
    # 1. Clustered potholes in Indiranagar (BBMP municipal road)
    _submit(
        db,
        "Deep pothole on Indiranagar 100 Feet Road",
        "Large pothole near Indiranagar 100 Feet Road junction, several two-wheelers nearly skidded.",
        "Rohan Mehta",
        50,
    )
    _submit(
        db,
        "Dangerous road crater near Indiranagar 100 Feet Road",
        "Dangerous road hole outside Indiranagar 100 Feet Road, very risky at night, please patch urgently.",
        "Ananya Rao",
        46,
    )
    _submit(
        db,
        "Damaged asphalt stretch at Indiranagar 100 Feet Road",
        "Huge pothole near Indiranagar 100 Feet Road, cars are swerving into the opposite lane to avoid it.",
        "Vikram Singh",
        40,
    )

    # 2. Garbage accumulation in Koramangala (BSWML / BBMP)
    c1 = _submit(
        db,
        "Uncollected garbage blackspot in Koramangala 4th Block",
        "Garbage has not been collected for a week near Koramangala 4th Block market lane, smells terrible.",
        "Kavya Nair",
        70,
    )
    _submit(
        db,
        "Overflowing waste bin at Koramangala 4th Block",
        "Overflowing trash bin near Koramangala 4th Block is attracting stray dogs, urgent cleanup needed.",
        "Farhan Sheikh",
        65,
    )
    _transition(db, c1.civic_issue, models.IssueStatus.ASSIGNED.value, "Garbage Worker 01", "Assigned to sanitation crew.", 3)
    _transition(
        db,
        c1.civic_issue,
        models.IssueStatus.IN_PROGRESS.value,
        "Garbage Worker 01",
        "Simulated cleanup crew dispatched.",
        20,
        public_message="Simulated update: Solid waste clearance team scheduled for Koramangala 4th Block.",
    )

    # 3. Streetlight failure in Jayanagar (BBMP Electrical)
    c2 = _submit(
        db,
        "Streetlight outage in Jayanagar 4th Block",
        "Streetlight near Jayanagar 4th Block shopping complex has been off for ten days, stretch is very dark at night.",
        "Ishaan Bhatt",
        120,
    )
    _transition(db, c2.civic_issue, models.IssueStatus.ASSIGNED.value, "Streetlight Worker 01", "Assigned to electrical maintenance.", 4)

    # 4. Blocked stormwater drainage in Bellandur (BBMP SWD)
    c3 = _submit(
        db,
        "Choked stormwater drain on Bellandur Lake Road",
        "Stormwater drain near Bellandur Lake Road is overflowing with dirty water after the rain, blocking the road.",
        "Meera Iyer",
        30,
    )
    _submit(
        db,
        "Flooded drain near Bellandur Lake Road",
        "Open drain near Bellandur Lake Road is flooding the carriageway, stagnant water is pooling.",
        "Devansh Rao",
        26,
    )
    _transition(db, c3.civic_issue, models.IssueStatus.ASSIGNED.value, "Drainage Worker 01", "Assigned to drainage team.", 6)

    # 5. Broken footpath resolved in Banashankari (BBMP Roads)
    c4 = _submit(
        db,
        "Broken footpath tiles in Banashankari 2nd Stage",
        "Footpath tiles near Banashankari 2nd Stage park are broken and uneven, tripping hazard for elderly pedestrians.",
        "Sanjana Ghosh",
        96,
    )
    _transition(db, c4.civic_issue, models.IssueStatus.ASSIGNED.value, "Road Infrastructure Worker 01", "Assigned to roads crew.", 5)
    _transition(db, c4.civic_issue, models.IssueStatus.IN_PROGRESS.value, "Road Infrastructure Worker 01", "Repair work started.", 30)
    _transition(
        db,
        c4.civic_issue,
        models.IssueStatus.RESOLVED.value,
        "Road Infrastructure Worker 01",
        "Simulated inspection complete.",
        60,
        public_message="Simulated resolution report: Broken footpath slabs relaid and pedestrian stretch levelled.",
    )

    # 6. Flickering streetlight resolved on MG Road
    c5 = _submit(
        db,
        "Flickering streetlight near MG Road Trinity Circle",
        "Streetlight near MG Road Trinity Circle is flickering badly every night and leaving the crossing dim.",
        "Tanmay Kulkarni",
        80,
    )
    _transition(db, c5.civic_issue, models.IssueStatus.ASSIGNED.value, "Streetlight Worker 02", "Electrician assigned.", 4)
    _transition(
        db,
        c5.civic_issue,
        models.IssueStatus.RESOLVED.value,
        "Streetlight Worker 02",
        "Faulty ballast replaced.",
        40,
        public_message="Simulated resolution report: LED driver and luminaire ballast replaced.",
    )

    # 7. Water leakage in Malleswaram (BWSSB)
    _submit(
        db,
        "Heavy water pipeline leak in Malleswaram Sampige Road",
        "Cauvery water supply pipeline near Malleswaram Sampige Road is leaking heavily onto the street.",
        "Pooja Reddy",
        12,
        category="water_supply",
    )

    # 8. Electricity infrastructure hazard in HSR Layout (BESCOM)
    _submit(
        db,
        "Sparking BESCOM transformer in HSR Layout Sector 2",
        "BESCOM transformer and low-hanging high-tension electric wire sparking near HSR Layout Sector 2 27th Main.",
        "Yash Trivedi",
        15,
        category="other",
    )

    # 9. National Highway road damage at Hebbal Flyover NH-44 (NHAI)
    _submit(
        db,
        "Broken expansion joint on Hebbal Flyover NH-44",
        "Deep pothole and damaged expansion joint on National Highway NH-44 near Hebbal Flyover towards Airport Road.",
        "Nikita Shah",
        8,
        category="pothole",
    )

    # 10. Metro corridor road restoration at Marathahalli ORR (BMRCL)
    _submit(
        db,
        "Uneven road surface beside Namma Metro barricade at Marathahalli",
        "Road damage and sunken asphalt right next to BMRCL metro construction barricades near Marathahalli Bridge.",
        "Om Prakash",
        10,
        category="road_infrastructure",
    )

    # 11. Bus shelter damage at Majestic (BMTC)
    _submit(
        db,
        "Damaged bus shelter roof at Majestic Kempegowda Bus Station",
        "Metal roof sheet and seating at BMTC bus shelter near Majestic Kempegowda Bus Station is broken.",
        "Karan Malhotra",
        18,
        category="road_infrastructure",
    )

    # 12. Missing sewerage manhole cover in Ulsoor / Halasuru (BWSSB Sewerage)
    _submit(
        db,
        "Missing sanitary manhole cover near Ulsoor Lake",
        "Underground sewage manhole cover is missing near Ulsoor Lake road, sewage overflow hazard for two-wheelers.",
        "Zoya Ahmed",
        9,
        category="drainage",
    )

    # 13. No water supply in Whitefield
    _submit(
        db,
        "Interrupted water supply near Whitefield ITPL Main Road",
        "No water supply in residential block near Whitefield ITPL Main Road since morning.",
        "Rahul Deshpande",
        6,
        category="water_supply",
    )

    # 14. Plastic waste near KR Market
    _submit(
        db,
        "Scattered waste near KR Market entrance",
        "Plastic waste and vegetable debris piled near KR Market City Market entrance after morning trade.",
        "Simran Kaur",
        4,
        category="garbage",
    )


def ensure_demo_admin(db: Session):
    """Backward-compatible wrapper for the unified provisioning catalog."""
    provision_accounts(db)
    db.commit()
