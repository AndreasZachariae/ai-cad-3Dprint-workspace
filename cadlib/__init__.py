"""cadlib — the only place with CAD logic in this repo (spec §4)."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("cadlib")
except PackageNotFoundError:  # running from a source tree without install
    __version__ = "0.0.0+unknown"
