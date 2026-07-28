"""Central paths and environment configuration.

The collection database is a single file in the project root so it is easy to
back up. The catalog database (cached Scryfall / Pokemon TCG card data) is a
separate file because it is large and fully regenerable.
"""
import os
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")

COLLECTION_DB = PROJECT_ROOT / "collection.db"
CATALOG_DB = PROJECT_ROOT / "catalog.db"
PHOTOS_DIR = PROJECT_ROOT / "photos"
FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"

USER_AGENT = "PersonalCardTracker/1.0 (local hobby app)"

ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
POKEMONTCG_API_KEY = os.getenv("POKEMONTCG_API_KEY", "")
EBAY_CLIENT_ID = os.getenv("EBAY_CLIENT_ID", "")
EBAY_CLIENT_SECRET = os.getenv("EBAY_CLIENT_SECRET", "")
EBAY_ENV = os.getenv("EBAY_ENV", "production")  # or "sandbox"

VISION_MODEL = os.getenv("VISION_MODEL", "claude-sonnet-4-6")

# Auto-confirm identifications at or above this confidence (0-1). Overridable
# at runtime via the settings table / Settings page.
DEFAULT_AUTO_CONFIRM_THRESHOLD = float(os.getenv("AUTO_CONFIRM_THRESHOLD", "0.95"))

# Deal finder: flag listings at least this % below market by default.
DEFAULT_DEAL_THRESHOLD_PCT = float(os.getenv("DEAL_THRESHOLD_PCT", "15"))

CONDITIONS = ["NM", "LP", "MP", "HP", "DMG"]
FINISHES = ["normal", "foil", "reverse", "etched"]
