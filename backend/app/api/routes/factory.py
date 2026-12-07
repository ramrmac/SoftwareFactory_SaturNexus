"""Read-only factory identity endpoint."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import SQLAlchemyError

from app.api.dependencies import get_existing_database
from app.infrastructure.persistence.database import Database
from app.modules.factory_identity.contracts import FactoryIdentityResponse
from app.modules.factory_identity.service import (
    FactoryIdentityInconsistencyError,
    FactoryIdentityNotFoundError,
    FactoryIdentityService,
)

router = APIRouter()
_factory_identity = FactoryIdentityService()


@router.get("", response_model=FactoryIdentityResponse, summary="Get this factory identity")
def get_factory(database: Database = Depends(get_existing_database)) -> FactoryIdentityResponse:
    """Return public installation identity; never initializes persistence."""
    try:
        return _factory_identity.get(database)
    except FactoryIdentityNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Factory identity is not initialized") from exc
    except FactoryIdentityInconsistencyError as exc:
        raise HTTPException(status_code=500, detail="Factory identity is inconsistent") from exc
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="Factory persistence is unavailable") from exc
