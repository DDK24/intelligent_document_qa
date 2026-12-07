# 导入所有模型，确保 Alembic 与 Base.metadata 能看到全部表
from app.models.chat import Conversation, Message, MessageFeedback, MessageSource  # noqa: F401
from app.models.knowledge import Document, DocumentChunk, KnowledgeBase  # noqa: F401
from app.models.system import ModelConfig, OperationLog  # noqa: F401
from app.models.user import User  # noqa: F401
