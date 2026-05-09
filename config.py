import os
from dataclasses import dataclass

@dataclass
class Config:
    # Anthropic
    anthropic_api_key: str = os.getenv("ANTHROPIC_API_KEY", "")
    claude_model: str = "claude-sonnet-4-20250514"
    max_tokens: int = 4096

    # GitHub
    github_token: str = os.getenv("GITHUB_TOKEN", "")
    github_webhook_secret: str = os.getenv("GITHUB_WEBHOOK_SECRET", "")

    # Agent 阈值
    confidence_threshold: float = 0.7  # 低于此值触发重试或人工介入
    max_retries: int = 2

    # Server
    host: str = "0.0.0.0"
    port: int = 8000

config = Config()
