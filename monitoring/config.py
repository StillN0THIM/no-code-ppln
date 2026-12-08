from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class MonitoringSettings(BaseSettings):
    postgres_dsn: str = "postgresql://mlops:mlops@localhost:5432/mlops"
    drift_share_threshold: float = 0.3
    github_repo: str = "your-username/no-code-mlops-platform"
    retrain_workflow_file: str = "ci.yml"
    github_token: str = ""

    model_config = SettingsConfigDict(env_prefix="MONITORING_", env_file=".env")


settings = MonitoringSettings()