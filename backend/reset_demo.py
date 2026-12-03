import os
from sqlalchemy.orm import Session

from .config import DEMO_DATABASE_URL, DEMO_MODE
from .database import Base, engine
from .seed import seed_if_empty, ensure_demo_admin


def reset_demo_database(db: Session) -> None:
    if not DEMO_MODE:
        raise RuntimeError("Demo reset is disabled outside CIVICFIX_DEMO_MODE=true.")
    if DATABASE_URL_OF_PROCESS != DEMO_DATABASE_URL:
        raise RuntimeError("Demo reset requires the process to use the isolated demo database.")

    for table in reversed(Base.metadata.sorted_tables):
        db.execute(table.delete())
    db.commit()
    Base.metadata.create_all(bind=engine)
    seed_if_empty(db)
    ensure_demo_admin(db)
    db.commit()


DATABASE_URL_OF_PROCESS = os.getenv("DATABASE_URL", "")
