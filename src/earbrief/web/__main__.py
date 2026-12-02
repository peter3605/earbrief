"""Entry point for the ``web`` console script."""

from __future__ import annotations

import os

import uvicorn

from earbrief.web import media


def main() -> None:
    media.install_log_redaction()  # EI-8; create_app also installs it
    # Binding all interfaces is what a container needs; the service is not
    # exposed directly, it sits behind the platform's router.
    uvicorn.run(
        "earbrief.web.app:create_app",
        factory=True,
        host=os.environ.get("HOST", "0.0.0.0"),
        port=int(os.environ.get("PORT", "8000")),
    )


if __name__ == "__main__":
    main()
