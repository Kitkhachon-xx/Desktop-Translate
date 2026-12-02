"""Request/response shapes shared by the server and every client."""
from pydantic import BaseModel, ConfigDict, Field


class Box(BaseModel):
    x: int = Field(ge=0)
    y: int = Field(ge=0)
    w: int = Field(ge=0)
    h: int = Field(ge=0)


class OcrLine(BaseModel):
    box: Box
    text: str
    confidence: float = Field(ge=0, le=1)



class ScreenRequest(BaseModel):
    image_b64: str
    context: list[str] = Field(default=[], max_length=10)
    glossary_id: str | None = None


class ScreenResponse(BaseModel):
    lines: list[OcrLine]
    translations: list[str]
    elapsed_ms: int


class Glossary(BaseModel):
    model_config = ConfigDict(extra="ignore")  # glossary files carry a "_note" key

    id: str
    name: str
    terms: dict[str, str]


class Health(BaseModel):
    ok: bool
