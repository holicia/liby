import os
from dotenv import load_dotenv

load_dotenv()

ANTHROPIC_API_KEY: str = os.getenv("ANTHROPIC_API_KEY", "")
OPENAI_API_KEY: str = os.getenv("OPENAI_API_KEY", "")
CLAUDE_MONTHLY_LIMIT_USD: float = float(os.getenv("CLAUDE_MONTHLY_LIMIT_USD", "2.00"))
GPT_MONTHLY_LIMIT_USD: float = float(os.getenv("GPT_MONTHLY_LIMIT_USD", "2.00"))
DEFAULT_AI_PROVIDER: str = os.getenv("DEFAULT_AI_PROVIDER", "claude-cli")
BRIDGE_BASE_URL: str = os.getenv("BRIDGE_BASE_URL", "http://127.0.0.1:8787")
BRIDGE_TOKEN: str = os.getenv("BRIDGE_TOKEN", "")
BRIDGE_CWD: str = os.getenv("BRIDGE_CWD", "/workspace/liby-runs")
BRIDGE_TIMEOUT_SEC: int = int(os.getenv("BRIDGE_TIMEOUT_SEC", "900"))
VAULT_PATH: str = os.getenv("VAULT_PATH", "./vault")
# Obsidian 문헌 노트 초안을 쓸 폴더. 비어 있으면 내보내기 비활성.
OBSIDIAN_EXPORT_DIR: str = os.getenv("OBSIDIAN_EXPORT_DIR", "")
DB_PATH: str = os.getenv("DB_PATH", "./liby.db")
# YouTube 추출 쿠키(차단 우회). 컨테이너는 /data 마운트 안. 파일 없으면 비활성.
YOUTUBE_COOKIES_FILE: str = os.getenv("YOUTUBE_COOKIES_FILE", "/data/cookies.txt")
YOUTUBE_RETRY_ATTEMPTS: int = int(os.getenv("YOUTUBE_RETRY_ATTEMPTS", "3"))
TASK_RETRY_BACKOFF_SEC: float = float(os.getenv("TASK_RETRY_BACKOFF_SEC", "8"))
EXPORT_WARN_CHARS: int = int(os.getenv("EXPORT_WARN_CHARS", "40000"))

# Discord 봇 + 외부 열람(Tailscale). 토큰 비어 있으면 봇 비활성.
# 권한은 전용 비공개 채널 기준 — 지정 채널(DISCORD_LIBY_CHANNEL_ID)의 메시지에만 반응.
DISCORD_TOKEN: str = os.getenv("DISCORD_LIBY_TOKEN", "")
DISCORD_CHANNEL_ID: str = os.getenv("DISCORD_LIBY_CHANNEL_ID", "")
PUBLIC_BASE_URL: str = os.getenv("PUBLIC_BASE_URL", "http://127.0.0.1:8000")
BOT_API_TOKEN: str = os.getenv("BOT_API_TOKEN", "")

CLAUDE_MODELS: dict[str, str] = {
    "tier1": "claude-haiku-4-5",
    "tier2": "claude-sonnet-4-6",
    "tier3": "claude-opus-4-7",
}
GPT_MODELS: dict[str, str] = {
    "tier1": "gpt-4o-mini",
    "tier2": "gpt-4o",
    "tier3": "gpt-4o-mini",  # o1-mini 폐기 → 저비용 호환 모델로 대체
}
