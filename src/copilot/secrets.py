"""Google Secret Manager access for the deployed (Cloud Run) credential path.

This module is used **only** when no readable local service-account key file is
present and a GCP project + ``SA_KEY_SECRET`` are configured — i.e. in a Cloud
Run deployment where secrets must not be baked into the image or a ``.env`` file.
Local development and offline mock runs never import the underlying client, and
every failure here degrades to ``None`` (with a warning) so a misconfigured
deployment cannot crash application startup.
"""
from __future__ import annotations

import warnings


def get_secret(name: str, project: str, version: str = "latest") -> str | None:
    """Return the decoded payload of a Secret Manager secret, or ``None``.

    ``name`` may be a bare secret id (``gcp-sa-key``) or a fully-qualified
    resource name (``projects/123/secrets/gcp-sa-key/versions/latest``). On any
    error — the client library being absent, a missing IAM permission, or a
    missing secret — this returns ``None`` and warns so callers can fall back to
    other credential sources.
    """
    if not name or not project:
        return None
    try:
        from google.cloud import secretmanager
    except Exception as exc:  # library not installed (e.g. offline dev env)
        warnings.warn(
            f"google-cloud-secret-manager is unavailable: {exc}", stacklevel=2
        )
        return None
    try:
        client = secretmanager.SecretManagerServiceClient()
        resource = (
            name
            if name.startswith("projects/")
            else f"projects/{project}/secrets/{name}/versions/{version}"
        )
        response = client.access_secret_version(name=resource)
        return response.payload.data.decode("utf-8")
    except Exception as exc:
        warnings.warn(f"failed to read secret '{name}': {exc}", stacklevel=2)
        return None
