from typing import List, Literal, Optional

from pydantic import BaseModel, Field


class Locator(BaseModel):
    chunk_id: Optional[str] = None
    char_start: Optional[int] = None
    char_end: Optional[int] = None
    frame_id: Optional[str] = None
    video: Optional[str] = None
    seconds: Optional[float] = None
    page: Optional[int] = None
    slide: Optional[int] = None
    image_id: Optional[str] = None


class Source(BaseModel):
    file: str
    locator: Locator = Field(default_factory=Locator)
    time: Optional[str] = None
    # 来源通道，如 video:09 / doc:05_QQ群corpus / doctxt:01_Robin课程。
    # 下游按它分桶（09 与 18 不能混），可选字段，向后兼容。
    channel: Optional[str] = None


class Content(BaseModel):
    raw_quote: Optional[str] = None
    visual_note: Optional[str] = None


class Validator(BaseModel):
    quote_in_source: Optional[bool] = None
    quant_in_source: Optional[bool] = None
    exec_in_source: Optional[bool] = None
    duplicate: bool = False


class Item(BaseModel):
    item_id: str
    kind: Literal["text", "image", "video"]
    source: Source
    content: Content
    dimensions: List[str] = Field(default_factory=list)
    quantification: Optional[str] = None
    execution: Optional[str] = None
    speaker: Optional[str] = None
    confidence: Literal["high", "medium", "low"] = "high"
    flags: List[str] = Field(default_factory=list)
    review: bool = False
    validator: Validator = Field(default_factory=Validator)
