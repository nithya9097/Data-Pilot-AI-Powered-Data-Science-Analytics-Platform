"""Local, bounded model comparison for a Studio dataset version."""

from typing import Literal
import pandas as pd; from fastapi import APIRouter, HTTPException; from pydantic import BaseModel, ConfigDict, Field; from .tracking import track
from . import eda, store; from .app.services.models import train
router = APIRouter(prefix="/api/ml")
class CompareRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task: Literal["classification", "regression"]
    target: str = Field(min_length=1, max_length=120)
    
    features: list[str] = Field(min_length=1, max_length=10)
    page: int = Field(default=0, ge=0)
    
@router.post("/{key}/compare")
def compare(key: str, req: CompareRequest):
    with store.engine() as con:
        rows, pages, fields, data = eda.read_block(con, key, req.page, [req.target, *req.features])
    names = [f["name"] for f in fields]; selected = [req.target, *req.features]
    if len(set(selected)) != len(selected) or not set(selected).issubset(names):
        raise HTTPException(422, "Choose distinct target and predictors from this field page.")
    if any(f["kind"] == "date" and f["name"] in selected for f in fields):
        raise HTTPException(422, "Date fields are not supported for this comparison.")
    df = pd.DataFrame(data, columns=names)[selected].replace({None: float("nan")})
    try:
        result = train(df, req.target, req.features, req.task)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    result.update(dataset_rows=rows, sampled_rows=len(data), field_page=req.page, field_pages=pages); track(result, store.HOME)
    return result
