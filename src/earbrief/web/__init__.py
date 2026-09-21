"""The always-on service: RSS feed, range-served audio, feedback, admin.

Those surfaces land in later stories; this package exists now so the ``web``
entry point and the one image that carries it are real.
"""

from earbrief.web.app import create_app

__all__ = ["create_app"]
