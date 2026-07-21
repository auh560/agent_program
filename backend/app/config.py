import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]
OUTPUTS_DIR = PROJECT_ROOT / "outputs"

DEFAULT_BASE_URL = "http://47.85.46.196:8080/v1"
DEFAULT_MODEL = "gpt-5.5"
DEFAULT_TEMPERATURE = 0.7
DEFAULT_MAX_TOKENS = 1200
DEFAULT_CORS_ORIGINS = (
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:3000",
    "http://127.0.0.1:3000",
)
# Cross-Origin Resource Sharing  CORS
# 跨源资源共享

@dataclass(frozen=True)
class Settings:
    openai_api_key: str | None
    openai_base_url: str
    openai_model: str
    openai_vision_model: str
    temperature: float
    max_tokens: int
    cors_origins: tuple[str, ...]


# 将逗号分隔的前端地址转换为去重后的配置列表。
def parse_cors_origins(value: str | None) -> tuple[str, ...]:
    if value is None:
        return DEFAULT_CORS_ORIGINS

    origins = tuple(dict.fromkeys(origin.strip() for origin in value.split(",") if origin.strip()))
    return origins or DEFAULT_CORS_ORIGINS


# 读取项目运行配置，并用缓存避免每次调用都重复读取环境变量。
@lru_cache
def get_settings() -> Settings:
    return Settings(
        openai_api_key=os.getenv("OPENAI_API_KEY"),
        openai_base_url=os.getenv("OPENAI_BASE_URL", DEFAULT_BASE_URL).rstrip("/"),
        openai_model=os.getenv("OPENAI_MODEL", DEFAULT_MODEL),
        openai_vision_model=os.getenv(
            "OPENAI_VISION_MODEL",
            os.getenv("OPENAI_MODEL", DEFAULT_MODEL),
        ),
        temperature=float(os.getenv("OPENAI_TEMPERATURE", DEFAULT_TEMPERATURE)),
        max_tokens=int(os.getenv("OPENAI_MAX_TOKENS", DEFAULT_MAX_TOKENS)),
        cors_origins=parse_cors_origins(os.getenv("CORS_ORIGINS")),
    )
