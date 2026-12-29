"""CI contract for the synthetic empty layout only, never used by the app."""
from pydantic import BaseModel, ConfigDict, Field

class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

class Canvas(StrictModel):
    width: float = Field(gt=0)
    height: float = Field(gt=0)
    mm_per_unit: float = Field(gt=0)

class Layout(StrictModel):
    name: str = Field(min_length=1)
    revision: int = Field(ge=0)
    canvas: Canvas
    rooms: list = Field(max_length=0)
    walls: list = Field(max_length=0)
    openings: list = Field(max_length=0)
    objects: list = Field(max_length=0)
