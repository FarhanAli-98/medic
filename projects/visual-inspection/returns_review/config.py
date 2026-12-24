"""Local runtime settings, with shell variables taking precedence over .env."""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import dotenv_values

PROJECT_ROOT = Path(__file__).resolve().parent.parent
LOOPBACK_HOSTS = ("127.0.0.1", "localhost", "[::1]")


@dataclass(frozen=True)
class Settings:
    database: Path
    api_key: str = ""
    model: str = "gpt-4.1-mini"
    port: int = 8002
    secret_key: str = ""
    host: str = "127.0.0.1"
    production: bool = False
    # Host names the app answers to. None turns the check off, for a proxy that already validates Host.
    trusted_hosts: tuple[str, ...] | None = LOOPBACK_HOSTS
    trusted_proxies: int = 0

    @classmethod
    def from_environment(cls) -> "Settings":
        env = {**dotenv_values(PROJECT_ROOT / ".env"), **os.environ}
        port = int(env.get("APP_PORT") or "8002")
        if not 1 <= port <= 65_535:
            raise ValueError("APP_PORT must be between 1 and 65535.")
        hosts = (env.get("APP_TRUSTED_HOSTS") or "").strip()
        return cls(
            database=PROJECT_ROOT / (env.get("RETURNS_DB_PATH") or ".data/returns.sqlite3"),
            api_key=(env.get("OPENAI_API_KEY") or "").strip(),
            model=(env.get("OPENAI_MODEL") or "gpt-4.1-mini").strip(),
            port=port,
            secret_key=env.get("APP_SECRET_KEY") or "",
            host=(env.get("APP_HOST") or "127.0.0.1").strip(),
            production=(env.get("APP_ENV") or "development").strip().lower() == "production",
            trusted_hosts=None if hosts == "*" else tuple(
                name.strip() for name in hosts.split(",") if name.strip()) or LOOPBACK_HOSTS,
            trusted_proxies=int(env.get("APP_TRUSTED_PROXIES") or "0"),
        )
