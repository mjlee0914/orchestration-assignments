import os
from dotenv import load_dotenv

load_dotenv()

class Settings:
    # LLM 모델 설정
    API_KEY: str = os.getenv("OPENAI_API_KEY", "")
    LLM_PROVIDER: str = os.getenv("LLM_PROVIDER", "openai")
    LLM_MODEL: str = os.getenv("LLM_MODEL", "gpt-6-luna")
    REASONING_EFFORT: str = os.getenv("REASONING_EFFORT", "low")
    EMBEDDING_MODEL: str = os.getenv("EMBEDDING_MODEL", "text-embedding-3-small")

    # PostgreSQL 접속 정보
    DATABASE_URL: str = os.getenv(
        "DATABASE_URL",
        "postgresql+psycopg://postgres:postgres@localhost:5432/postgres",
    )

    # 공용 FastMCP 원격 서버 엔드포인트
    REMOTE_MCP_SSE_URL: str = os.getenv("REMOTE_MCP_SSE_URL", "http://localhost:8001/sse")

    # Langfuse 설정
    LANGFUSE_PUBLIC_KEY: str = os.getenv("LANGFUSE_PUBLIC_KEY", "")
    LANGFUSE_SECRET_KEY: str = os.getenv("LANGFUSE_SECRET_KEY", "")
    LANGFUSE_BASE_URL: str = os.getenv("LANGFUSE_HOST", "https://cloud.langfuse.com")

settings = Settings()    

