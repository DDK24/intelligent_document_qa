from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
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

    model_config = SettingsConfigDict(
        env_file="../.env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
