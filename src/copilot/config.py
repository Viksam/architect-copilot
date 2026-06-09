"""Central configuration for the Adaptive Retail Layout Co-pilot.

All runtime knobs are driven from environment variables so the same code runs
locally in mock mode (no credentials) or against real Vertex AI by simply
setting ``GCP_PROJECT`` and ``GOOGLE_APPLICATION_CREDENTIALS``.
"""
from __future__ import annotations

import os
import warnings
from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Environment-driven settings shared across every module."""

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    # --- Vertex AI / GCP ---
    gcp_project: str | None = Field(default=None, alias="GCP_PROJECT")
    gcp_location: str = Field(default="us-central1", alias="GCP_LOCATION")
    gemini_model: str = Field(default="gemini-2.5-flash", alias="GEMINI_MODEL")
    embedding_model: str = Field(default="text-embedding-004", alias="EMBEDDING_MODEL")

    # Path to a GCP service-account key JSON. Unlike the other settings this one
    # is consumed by the underlying ``google-auth`` library straight from the OS
    # environment, so :meth:`model_post_init` re-exports it into ``os.environ``
    # (resolving relative paths) to make the ``.env`` value actually take effect.
    google_application_credentials: str | None = Field(
        default=None, alias="GOOGLE_APPLICATION_CREDENTIALS"
    )

    # Optional name (or full resource path) of a Google Secret Manager secret
    # holding the service-account key JSON. Consulted ONLY on the deployed path —
    # when no readable local key file is present — so local/offline runs that set
    # GOOGLE_APPLICATION_CREDENTIALS to an on-disk key never reach Secret Manager.
    sa_key_secret: str | None = Field(default=None, alias="SA_KEY_SECRET")

    # Explicit override for provider selection. When ``None`` we auto-detect:
    # Vertex is used only if a GCP project is configured.
    use_vertex_override: bool | None = Field(default=None, alias="USE_VERTEX")

    # --- Vector store (local ChromaDB) ---
    chroma_dir: str = Field(default="./.chroma", alias="CHROMA_DIR")
    chroma_collection: str = Field(
        default="retail_documents", alias="CHROMA_COLLECTION"
    )
    embedding_dim: int = Field(default=768, alias="EMBEDDING_DIM")

    # --- Market Analyst ---
    market_mock: bool = Field(default=False, alias="MARKET_MOCK")

    # --- Observability (local MLflow) ---
    mlflow_tracking_uri: str = Field(
        default="./mlruns", alias="MLFLOW_TRACKING_URI"
    )
    mlflow_experiment: str = Field(
        default="adaptive-retail-copilot", alias="MLFLOW_EXPERIMENT"
    )

    # --- Output ---
    artifact_dir: str = Field(default="./artifacts", alias="ARTIFACT_DIR")

    def model_post_init(self, __context: object) -> None:
        """Make a GCP service-account key available to ``google-auth``.

        ``google-auth`` (used by the Vertex AI clients) only reads
        ``GOOGLE_APPLICATION_CREDENTIALS`` from the real process environment, not
        from this app's settings or the ``.env`` file. We resolve a key here and
        export that variable so it actually takes effect.

        Precedence — local development is never affected by Secret Manager:

        1. **Local key file** referenced by ``GOOGLE_APPLICATION_CREDENTIALS``
           (relative paths resolved against the project root). If it exists, it
           wins and no Secret Manager call is made. This is the path used for
           offline mock runs and for local "live Vertex AI via ``.env``" runs.
        2. **Secret Manager** — only when no readable local key is present and
           both ``GCP_PROJECT`` and ``SA_KEY_SECRET`` are set (the Cloud Run
           deployment path). The key JSON is fetched, written to a temp file, and
           that path is exported.
        """
        creds = self.google_application_credentials
        resolved: Path | None = None
        if creds:
            resolved = Path(creds)
            if not resolved.is_absolute():
                resolved = (Path.cwd() / resolved).resolve()
            if resolved.exists():
                # Local key file wins; Secret Manager is never consulted.
                os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = str(resolved)
                return

        # No usable local key. On the deployed path, try Secret Manager.
        if self.gcp_project and self.sa_key_secret:
            key_path = self._fetch_sa_key_from_secret_manager()
            if key_path is not None:
                os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = key_path
                return

        if resolved is not None:
            # A path was configured but the file is missing and Secret Manager
            # did not supply a key — preserve the original behavior (export the
            # resolved path and warn) so the failure surfaces clearly at auth.
            warnings.warn(
                "GOOGLE_APPLICATION_CREDENTIALS points to a file that does not "
                f"exist: {resolved}. Real Vertex AI calls will fail to authenticate.",
                stacklevel=2,
            )
            os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = str(resolved)

    def _fetch_sa_key_from_secret_manager(self) -> str | None:
        """Fetch the SA key JSON from Secret Manager into a temp file.

        Returns the temp-file path, or ``None`` if the secret could not be read
        (the import is local so offline runs never load the client library).
        """
        import tempfile

        from copilot.secrets import get_secret

        payload = get_secret(self.sa_key_secret, self.gcp_project)
        if not payload:
            return None
        fd, tmp = tempfile.mkstemp(prefix="sa_key_", suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(payload)
        return tmp

    @property
    def use_vertex(self) -> bool:
        """Whether to use real Vertex AI providers.

        Honors an explicit ``USE_VERTEX`` override; otherwise enables Vertex
        only when a GCP project is configured.
        """
        if self.use_vertex_override is not None:
            return self.use_vertex_override
        return bool(self.gcp_project)

    @property
    def artifact_path(self) -> Path:
        p = Path(self.artifact_dir)
        p.mkdir(parents=True, exist_ok=True)
        return p


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached :class:`Settings` instance."""
    return Settings()
