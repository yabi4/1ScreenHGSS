"""1ScreenHGSS - play Pokémon HeartGold/SoulSilver on a single screen."""

# Shared by the CLI, GUI title, macOS bundle and release filenames.
__version__ = "0.5-beta"

from .rom import identify, patch  # noqa: F401
