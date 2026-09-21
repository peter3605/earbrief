"""Both console scripts resolve, off the one package.

Design section 5 ships ``worker`` and ``web`` from a single image. If an entry
point stops importing, the image builds and the container dies on start; this
catches that at test time instead.
"""

from __future__ import annotations

from importlib.metadata import entry_points


def test_both_console_scripts_are_declared_and_callable() -> None:
    scripts = {ep.name: ep for ep in entry_points(group="console_scripts")}

    assert {"worker", "web"} <= scripts.keys()
    for name in ("worker", "web"):
        assert callable(scripts[name].load()), f"{name} entry point did not load"
