"""Carga validada de configuración desde variables de entorno."""
import os
from pathlib import Path

from dotenv import load_dotenv


class ConfigurationError(Exception):
    """Indica una configuración obligatoria incompleta."""


class Settings:
    """Configuración del cliente LLM cargada únicamente desde el entorno."""

    def __init__(self, env_file: str | Path = ".env") -> None:
        load_dotenv(env_file)
        self.llm_api_key = (os.getenv("LLM_API_KEY") or "").strip() or None
        self.llm_base_url = (
            os.getenv("LLM_BASE_URL") or "https://api.openai.com/v1"
        ).strip().rstrip("/")
        self.llm_model = (os.getenv("LLM_MODEL") or "").strip() or None
        self.llm_timeout = float(os.getenv("LLM_TIMEOUT", "30"))

    def validate_llm(self) -> None:
        if not self.llm_api_key or not self.llm_model:
            raise ConfigurationError(
                "Configure LLM_API_KEY y LLM_MODEL en el archivo .env."
            )
