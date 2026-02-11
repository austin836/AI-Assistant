"""Central configuration loaded from .env and environment variables."""

from pydantic_settings import BaseSettings
from pydantic import Field


class Settings(BaseSettings):
    # Gmail
    gmail_credentials_file: str = "credentials.json"
    gmail_token_file: str = "token.json"
    gmail_sender_email: str = ""

    # Apollo
    apollo_api_key: str = ""

    # Outreach
    follow_up_days: int = 3
    max_follow_ups: int = 4
    sender_name: str = "CEO"
    sender_title: str = "CEO"
    company_name: str = "Tesso"
    company_description: str = "Premium Tequila Espresso Martini"

    # Database
    database_url: str = "sqlite:///tesso_outreach.db"

    # Scraper
    scrape_delay_seconds: int = 2
    max_results_per_search: int = 20

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}


settings = Settings()
