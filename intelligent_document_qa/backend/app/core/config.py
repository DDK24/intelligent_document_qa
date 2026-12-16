from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/app/core/config.py -> parents[3] 即项目根目录。
# 统一以项目根目录解析 .env 与相对路径，避免依赖启动命令所在的工作目录。
PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    # ---- 阶段一已有配置（保持不变） ----
    app_name: str = "Intelligent Document QA"
    app_env: str = "development"
    secret_key: str = "development-only-change-me-32-bytes-minimum"
    database_url: str = "postgresql+psycopg://app:change_this_password@localhost:5432/intelligent_qa"
    llm_provider: str = "ollama"
    openai_base_url: str | None = None
    openai_api_key: str | None = None
    openai_model: str | None = None
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:7b"
    # 阶段三起：默认使用 Ollama 的 bge-m3（1024 维，中文效果好）。
    # 可选 provider：ollama | openai | sentence_transformers | hash（离线演示/测试用）
    embedding_provider: str = "ollama"
    embedding_model: str = "bge-m3"
    embedding_dim: int = 1024
    embedding_base_url: str | None = None  # openai 兼容 provider；为空则回退 OPENAI_BASE_URL
    embedding_api_key: str | None = None   # 为空则回退 OPENAI_API_KEY
    embedding_batch_size: int = 16
    # 部分向量模型（如豆包 doubao-embedding，2048/2560 维）无法通过接口指定输出维度，
    # 而 pgvector 的 HNSW 索引上限为 2000 维。开启后把返回向量截断到 EMBEDDING_DIM 并重新归一化
    # （火山官方文档给出的降维做法）。仅在模型输出维度大于 EMBEDDING_DIM 时生效。
    embedding_truncate: bool = False
    upload_dir: str = "./storage/uploads"
    max_upload_mb: int = 20

    # ---- 阶段五：检索增强 ----
    retrieval_mode: str = "hybrid"      # vector | keyword | hybrid
    hybrid_candidates: int = 20         # 向量/关键词各取多少候选参与融合
    keyword_min_coverage: float = 0.3   # 关键词命中需覆盖的查询词比例，过滤“只撞上常见字”的噪声
    rrf_k: int = 60
    reranker: str = "none"              # none | cross_encoder（需安装 sentence-transformers）
    reranker_model: str = "BAAI/bge-reranker-base"
    # 统计「近 N 天」按该时区归并。必须与展示口径一致，否则跨时区会出现「今天的数据算到昨天」。
    # 由数据库按该时区换算，Python 端不依赖 tzdata。
    stats_timezone: str = "Asia/Shanghai"

    # ---- 阶段四：RAG 与模型 ----
    retrieval_top_k: int = 5
    similarity_threshold: float = 0.30  # 余弦相似度下限，依 Embedding 模型而异，可按实验调整
    history_turns: int = 6
    max_context_chars: int = 6000
    llm_temperature: float = 0.2
    llm_timeout_seconds: float = 120.0

    # ---- 阶段三：文档处理 ----
    chunk_size: int = 500
    chunk_overlap: int = 80
    ingest_inline: bool = False  # True 时在请求内同步处理（仅测试用）
    ingest_workers: int = 2
    max_parsed_chars: int = 3_000_000

    # ---- OCR（扫描版 PDF / 图片）----
    # 使用 RapidOCR（PaddleOCR 模型转 ONNX），纯本地离线；未安装时降级为可读报错。
    ocr_enabled: bool = True
    # PDF 每页先抽文字层；抽到的字符数少于该值即视为“扫描页”，渲染位图后做 OCR
    ocr_min_text_chars: int = 20
    ocr_dpi: int = 200            # 扫描页渲染分辨率，越高越准也越慢
    # .doc/.xls/.ppt 等旧格式需 LibreOffice 转换；留空则自动探测常见安装路径
    soffice_path: str | None = None

    # ---- 阶段二：认证与安全 ----
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 720
    allow_registration: bool = True
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    login_max_failures: int = 5
    login_lockout_seconds: int = 300

    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def upload_path(self) -> Path:
        p = Path(self.upload_dir)
        return p if p.is_absolute() else (PROJECT_ROOT / p).resolve()

    def validate_for_runtime(self) -> None:
        """非开发环境禁止使用默认密钥。"""
        if self.app_env != "development" and self.secret_key == "development-only-change-me":
            raise RuntimeError("非开发环境必须在 .env 中设置自己的 SECRET_KEY")


settings = Settings()
