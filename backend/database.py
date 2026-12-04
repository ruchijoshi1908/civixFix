from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base
from fastapi import HTTPException, Request, status
from .config import DATABASE_URL, GUEST_DEMO_DATABASE_URL

connect_args = {"check_same_thread": False, "timeout": 30} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=connect_args, pool_pre_ping=True)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
guest_demo_connect_args = (
    {"check_same_thread": False, "timeout": 30}
    if GUEST_DEMO_DATABASE_URL.startswith("sqlite")
    else {}
)
guest_demo_engine = create_engine(
    GUEST_DEMO_DATABASE_URL,
    connect_args=guest_demo_connect_args,
    pool_pre_ping=True,
)
GuestDemoSessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=guest_demo_engine,
)
Base = declarative_base()


def _database_identity(database_engine):
    url = database_engine.url
    if url.get_backend_name() == "sqlite" and url.database not in {None, "", ":memory:"}:
        from pathlib import Path

        return "sqlite", str(Path(url.database).resolve()).casefold()
    return (
        url.get_backend_name(),
        url.host,
        url.port,
        url.database,
    )


def guest_demo_database_isolated() -> bool:
    return _database_identity(engine) != _database_identity(guest_demo_engine)


def _request_uses_guest_demo(request: Request) -> bool:
    authorization = request.headers.get("authorization", "")
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        return False
    from .security import decode_access_token

    try:
        return decode_access_token(token).get("scope") == "guest_demo"
    except HTTPException:
        return False


def get_db(request: Request):
    use_guest_demo = _request_uses_guest_demo(request)
    if use_guest_demo and not guest_demo_database_isolated():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The isolated guest demo database is not configured.",
        )
    factory = GuestDemoSessionLocal if use_guest_demo else SessionLocal
    db = factory()
    db.info["scope"] = "guest_demo" if use_guest_demo else "production"
    try:
        yield db
    finally:
        db.close()


def get_guest_demo_db():
    if not guest_demo_database_isolated():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The isolated guest demo database is not configured.",
        )
    db = GuestDemoSessionLocal()
    db.info["scope"] = "guest_demo"
    try:
        yield db
    finally:
        db.close()
