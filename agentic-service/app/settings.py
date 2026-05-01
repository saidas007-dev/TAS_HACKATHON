import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    service_name: str = "agentic-service"
    port: int = int(os.getenv("PORT", "8004"))

    mongo_uri: str = os.getenv("MONGO_URI", "mongodb://mongodb:27017/rentpi_agentic")

    central_api_url: str = os.getenv("CENTRAL_API_URL", "https://technocracy.brittoo.xyz")
    central_api_token: str = os.getenv("CENTRAL_API_TOKEN", "")

    gemini_api_key: str = os.getenv("GEMINI_API_KEY", "")
    analytics_service_url: str = os.getenv("ANALYTICS_SERVICE_URL", "http://analytics-service:8003")
    rental_service_url: str = os.getenv("RENTAL_SERVICE_URL", "http://rental-service:8002")


settings = Settings()
