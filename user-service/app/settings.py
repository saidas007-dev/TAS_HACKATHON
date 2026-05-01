import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    service_name: str = "user-service"
    port: int = int(os.getenv("PORT", "8001"))
    database_url: str = os.getenv("DATABASE_URL", "")
    jwt_secret: str = os.getenv("JWT_SECRET", "")
    central_api_url: str = os.getenv("CENTRAL_API_URL", "https://technocracy.brittoo.xyz")
    central_api_token: str = os.getenv("CENTRAL_API_TOKEN", "")


settings = Settings()
