"""Standalone smoke test for Gemini on Vertex AI via google-genai SDK."""

import os
from pathlib import Path

from google import genai


def load_env_file(path: Path) -> None:
    """Load KEY=VALUE pairs into environment without adding new dependencies."""
    if not path.exists():
        return

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def main() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    load_env_file(repo_root / "triage_agent" / ".env")

    project = os.getenv("GOOGLE_CLOUD_PROJECT")
    location = os.getenv("GOOGLE_CLOUD_LOCATION", "us-central1")
    model = os.getenv("VERTEX_MODEL", "gemini-2.5-flash")

    if not project:
        raise RuntimeError(
            "Missing GOOGLE_CLOUD_PROJECT. Set it in triage_agent/.env or shell env."
        )

    client = genai.Client(vertexai=True, project=project, location=location)

    response = client.models.generate_content(
        model=model,
        contents="Reply in one short sentence confirming Vertex AI access is working.",
    )

    text = (response.text or "").strip() or "<empty text response>"
    print(f"Vertex smoke test OK: project={project}, location={location}, model={model}")
    print(f"Model response: {text}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("Vertex smoke test FAILED.")
        print(f"Error: {exc}")
        print("Checks: ADC login, Vertex AI API enabled, project/location/model values.")
        raise
