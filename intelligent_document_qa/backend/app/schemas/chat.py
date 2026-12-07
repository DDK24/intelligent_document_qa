import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ChatRequest(BaseModel):
    knowledge_base_id: uuid.UUID
    question: str
    conversation_id: uuid.UUID | None = None
    top_k: int | None = Field(None, ge=1, le=20)
    threshold: float | None = Field(None, ge=-1.0, le=1.0)
    mode: Literal["vector", "keyword", "hybrid"] | None = None

    @field_validator("question")
    @classmethod
    def _q(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("问题不能为空")
        if len(v) > 2000:
            raise ValueError("问题不能超过 2000 个字符")
        return v


class SourceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    rank: int
    chunk_id: uuid.UUID | None
    document_id: uuid.UUID | None
    filename: str
    page_number: int | None
    relevance_score: float
    snippet: str


class MessageOut(BaseModel):
    id: uuid.UUID
    role: str
    content: str
    status: str
    model_name: str | None
    meta: dict | None
    created_at: datetime
    sources: list[SourceOut] = []


class ChatResponse(BaseModel):
    conversation_id: uuid.UUID
    message_id: uuid.UUID
    answer: str
    model: str | None
    sources: list[SourceOut]
    timings: dict


class ConversationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    knowledge_base_id: uuid.UUID | None
    title: str
    created_at: datetime
    updated_at: datetime


class ConversationDetail(ConversationOut):
    messages: list[MessageOut]


class ConversationRename(BaseModel):
    title: str

    @field_validator("title")
    @classmethod
    def _t(cls, v: str) -> str:
        v = v.strip()
        if not 1 <= len(v) <= 200:
            raise ValueError("标题长度需为 1-200")
        return v


class SearchRequest(BaseModel):
    knowledge_base_id: uuid.UUID
    query: str = Field(min_length=1, max_length=2000)
    top_k: int | None = Field(None, ge=1, le=50)
    threshold: float | None = Field(None, ge=-1.0, le=1.0)
    mode: Literal["vector", "keyword", "hybrid"] | None = None


class SearchHit(BaseModel):
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    filename: str
    page_number: int | None
    heading: str | None
    score: float
    vector_score: float | None = None
    keyword_score: float | None = None
    content: str


class ModelConfigIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    provider: str
    base_url: str | None = None
    model_name: str = Field(min_length=1, max_length=200)
    api_key: str | None = None  # None=保持不变；空字符串=清除
    temperature: float = Field(0.2, ge=0.0, le=2.0)
    max_tokens: int | None = Field(None, ge=1, le=32768)

    @field_validator("provider")
    @classmethod
    def _p(cls, v: str) -> str:
        v = v.strip().lower()
        if v not in ("openai", "ollama", "fake"):
            raise ValueError("provider 只能是 openai、ollama 或 fake")
        return v

    @field_validator("base_url")
    @classmethod
    def _u(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        v = v.strip()
        if not (v.startswith("http://") or v.startswith("https://")):
            raise ValueError("服务地址必须以 http:// 或 https:// 开头")
        return v


class ModelConfigOut(BaseModel):
    id: uuid.UUID
    name: str
    provider: str
    base_url: str | None
    model_name: str
    has_api_key: bool
    api_key_masked: str | None
    temperature: float
    max_tokens: int | None
    is_active: bool


class FeedbackIn(BaseModel):
    rating: Literal[1, -1]
    comment: str | None = Field(None, max_length=1000)


class FeedbackOut(BaseModel):
    message_id: uuid.UUID
    rating: int
    comment: str | None
