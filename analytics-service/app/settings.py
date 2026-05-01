import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    service_name: str = "analytics-service"
    port: int = int(os.getenv("PORT", "8003"))
    central_api_url: str = os.getenv("CENTRAL_API_URL", "https://technocracy.brittoo.xyz")
    central_api_token: str = os.getenv("CENTRAL_API_TOKEN", "")


settings = Settings()
