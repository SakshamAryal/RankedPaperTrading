from typing import Generator

from fastapi import HTTPException
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.database import SessionLocal


def get_db() -> Generator[Session]:
    db = SessionLocal()
    try:
        yield db
    except OperationalError as e:
        raise HTTPException(status_code=503, detail="Service unreachable") from e
    finally:
        db.close()
