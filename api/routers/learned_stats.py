"""Wave 4 learned rate observations API (write-only; adoption remains explicit)."""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from api.auth import get_current_user, require_role
from api.deps import get_db
from src.learned_stats import (
    SOURCE_LEARNED,
    RateObservation,
    persist_rate_observation,
    rate_observation_row_to_dict,
)

router = APIRouter(prefix="/api/learned-stats", tags=["LearnedStats"])


class RateObservationWrite(BaseModel):
    machine_id: str = Field(min_length=1, max_length=20)
    recipe_version_id: str = Field(min_length=1, max_length=50)
    observed_rate_kg_h: float = Field(gt=0)
    sample_count: int = Field(default=1, ge=1)
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    source_type: str = Field(default=SOURCE_LEARNED)


@router.post("/rate-observations")
def create_rate_observation(
    body: RateObservationWrite,
    conn=Depends(get_db),
    _user=Depends(require_role("admin", "planner")),
):
    if str(body.source_type).upper() != SOURCE_LEARNED:
        raise HTTPException(status_code=400, detail="source_type must be LEARNED")
    cur = conn.cursor()
    cur.execute(
        "SELECT 1 FROM machines WHERE machine_id = %s",
        (body.machine_id,),
    )
    if not cur.fetchone():
        raise HTTPException(status_code=404, detail=f"Machine {body.machine_id} not found")
    observation = RateObservation(
        machine_id=body.machine_id.strip(),
        recipe_version_id=body.recipe_version_id.strip(),
        observed_rate_kg_h=body.observed_rate_kg_h,
        sample_count=body.sample_count,
        confidence=body.confidence,
        source_type=SOURCE_LEARNED,
    )
    try:
        saved = persist_rate_observation(cur, observation)
    except ValueError as exc:
        conn.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    conn.commit()
    return {"observation": saved}


@router.get("/rate-observations/{machine_id}/{recipe_version_id}")
def get_rate_observation(
    machine_id: str,
    recipe_version_id: str,
    conn=Depends(get_db),
    _=Depends(get_current_user),
):
    cur = conn.cursor()
    cur.execute(
        """
        SELECT machine_id, recipe_version_id, observed_rate_kg_h,
               sample_count, confidence, source_type, recorded_at
        FROM rate_observations
        WHERE machine_id = %s AND recipe_version_id = %s
        """,
        (machine_id, recipe_version_id),
    )
    row = cur.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Observation not found")
    return rate_observation_row_to_dict(row)