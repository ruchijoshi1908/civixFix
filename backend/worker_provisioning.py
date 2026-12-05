"""Provisioning catalog for Government/Admin demo users and internal staff records."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.orm import Session

from . import models
from .department_mapping import department_for_category
from .security import hash_password


@dataclass(frozen=True)
class LoginCredential:
    name: str
    email: str
    password: str
    role: str
    service_category: str | None = None
    department: str | None = None


@dataclass(frozen=True)
class InternalStaffRecord:
    name: str
    email: str
    service_category: str
    department: str


ADMIN_ACCOUNTS: tuple[LoginCredential, ...] = (
    LoginCredential("Ward Control Room", "admin@civicfix.local", "Admin@12345", models.Role.ADMIN.value, None, "Control Room"),
    LoginCredential("Roads Administrator", "roads.admin@civicfix.local", "CivicFix#Admin01", models.Role.ADMIN.value, None, "Road Administration"),
    LoginCredential("Sanitation Administrator", "sanitation.admin@civicfix.local", "CivicFix#Admin02", models.Role.ADMIN.value, None, "Sanitation Administration"),
    LoginCredential("Public Lighting Administrator", "lighting.admin@civicfix.local", "CivicFix#Admin03", models.Role.ADMIN.value, None, "Electrical Administration"),
    LoginCredential("Water Services Administrator", "water.admin@civicfix.local", "CivicFix#Admin04", models.Role.ADMIN.value, None, "Water Administration"),
)

INTERNAL_STAFF_RECORDS: tuple[InternalStaffRecord, ...] = (
    InternalStaffRecord("Pothole Worker 01", "pothole.worker01@civicfix.local", "pothole", department_for_category("pothole")),
    InternalStaffRecord("Pothole Worker 02", "pothole.worker02@civicfix.local", "pothole", department_for_category("pothole")),
    InternalStaffRecord("Garbage Worker 01", "garbage.worker01@civicfix.local", "garbage", department_for_category("garbage")),
    InternalStaffRecord("Garbage Worker 02", "garbage.worker02@civicfix.local", "garbage", department_for_category("garbage")),
    InternalStaffRecord("Streetlight Worker 01", "streetlight.worker01@civicfix.local", "streetlight", department_for_category("streetlight")),
    InternalStaffRecord("Streetlight Worker 02", "streetlight.worker02@civicfix.local", "streetlight", department_for_category("streetlight")),
    InternalStaffRecord("Drainage Worker 01", "drainage.worker01@civicfix.local", "drainage", department_for_category("drainage")),
    InternalStaffRecord("Drainage Worker 02", "drainage.worker02@civicfix.local", "drainage", department_for_category("drainage")),
    InternalStaffRecord("Road Infrastructure Worker 01", "roadinfra.worker01@civicfix.local", "road_infrastructure", department_for_category("road_infrastructure")),
    InternalStaffRecord("Road Infrastructure Worker 02", "roadinfra.worker02@civicfix.local", "road_infrastructure", department_for_category("road_infrastructure")),
    InternalStaffRecord("Water Supply Worker 01", "watersupply.worker01@civicfix.local", "water_supply", department_for_category("water_supply")),
    InternalStaffRecord("Water Supply Worker 02", "watersupply.worker02@civicfix.local", "water_supply", department_for_category("water_supply")),
)


def provision_accounts(db: Session) -> None:
    """Provision demo Admin logins and non-authenticating internal staff records."""
    for account in ADMIN_ACCOUNTS:
        user = db.query(models.User).filter(models.User.email == account.email).first()
        if user is None:
            user = models.User(
                name=account.name,
                email=account.email,
                role=account.role,
                department=account.department,
                password_hash=hash_password(account.password),
                is_active=True,
                availability_status="available",
            )
            db.add(user)
        else:
            user.name = account.name
            user.role = account.role
            user.department = account.department
            user.is_active = True
            if not user.password_hash:
                user.password_hash = hash_password(account.password)

    for account in INTERNAL_STAFF_RECORDS:
        user = db.query(models.User).filter(models.User.email == account.email).first()
        if user is None:
            user = models.User(
                name=account.name,
                email=account.email,
                role=models.Role.INTERNAL_STAFF.value,
                department=account.department,
                service_category=account.service_category,
                availability_status="available",
                is_active=True,
                password_hash=None,
            )
            db.add(user)
        else:
            user.name = account.name
            user.role = models.Role.INTERNAL_STAFF.value
            user.department = account.department
            user.service_category = account.service_category
            user.is_active = True
            user.password_hash = None

    db.flush()


def credentials_text() -> str:
    lines: list[str] = []
    lines.append("CIVICFIX GOVERNMENT / ADMIN DEMO SIGN-IN")
    lines.append("=" * 72)
    lines.append("FOR ISOLATED DEMO USE ONLY")
    lines.append("")
    lines.append(f"ADMIN ACCOUNTS ({len(ADMIN_ACCOUNTS)})")
    lines.append("-" * 72)
    for account in ADMIN_ACCOUNTS:
        lines.append(f"Name      : {account.name}")
        lines.append(f"Email     : {account.email}")
        lines.append(f"Password  : {account.password}")
        lines.append(f"Role      : {account.role}")
        lines.append(f"Department: {account.department or 'Control Room'}")
        lines.append("")

    lines.append(f"INTERNAL STAFF RECORDS ({len(INTERNAL_STAFF_RECORDS)})")
    lines.append("-" * 72)
    lines.append("Personnel records are managed by Government/Admin and do not have sign-in credentials.")
    return "\n".join(lines) + "\n"
