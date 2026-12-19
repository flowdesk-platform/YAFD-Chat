from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="CHAT_", env_file=".env", extra="ignore")
    database_url: str
    service_secret: SecretStr = Field(min_length=32)
    issuer: str = "http://localhost:8002"
    jwks_url: str = "http://auth:8000/.well-known/jwks.json"
    upstream_url: str = "http://tickets:8000"
    recheck_seconds: float = Field(default=5, gt=0, le=5)
