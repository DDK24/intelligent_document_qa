import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, field_validator


class KnowledgeBaseCreate(BaseModel):
    name: str
    description: str | None = None

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = v.strip()
        if not 1 <= len(v) <= 100:
            raise ValueError("知识库名称长度需为 1-100 个字符")
        return v

    @field_validator("description")
    @classmethod
    def _desc(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = v.strip()
        if len(v) > 2000:
            raise ValueError("描述不能超过 2000 个字符")
        return v or None


class KnowledgeBaseUpdate(KnowledgeBaseCreate):
    """整体更新（PUT）：字段与创建相同。"""


class KnowledgeBaseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    description: str | None
    created_at: datetime
    updated_at: datetime
    document_count: int = 0
    chunk_count: int = 0


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    knowledge_base_id: uuid.UUID
    filename: str
    mime_type: str
    file_size: int
    status: str
    error_message: str | None
    page_count: int | None
    char_count: int | None
    chunk_count: int
    created_at: datetime
    processed_at: datetime | None


class DocumentPage(BaseModel):
    total: int
    items: list[DocumentOut]


class ChunkOut(BaseModel):
    id: uuid.UUID
    chunk_index: int
    content: str
    char_count: int
    page_number: int | None
    page_end: int | None
    heading: str | None
    has_embedding: bool
    embedding_dim: int | None
    source: str = "text"                  # text | ocr：该分块的文本来自文字层还是 OCR
    ocr_confidence: float | None = None   # 来自 OCR 时的平均置信度


class ChunkPage(BaseModel):
    total: int
    items: list[ChunkOut]
