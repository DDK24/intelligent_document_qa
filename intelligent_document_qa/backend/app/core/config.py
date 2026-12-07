from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/app/core/config.py -> parents[3] 即项目根目录。
# 统一以项目根目录解析 .env 与相对路径，避免依赖启动命令所在的工作目录。
PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    # ---- 阶段一已有配置（保持不变） ----
    app_name: str = "Intelligent Document QA"
    app_env: str = "development"
    secret_key: str = "development-only-change-me"
    database_url: str = "postgresql+psycopg://app:change_this_password@localhost:5432/intelligent_qa"
    llm_provider: str = "ollama"
    openai_base_url: str | None = None
    openai_api_key: str | None = None
    openai_model: str | None = None
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:7b"
    embedding_model: str = "BAAI/bge-small-zh-v1.5"
    upload_dir: str = "./storage/uploads"
    max_upload_mb: int = 20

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
