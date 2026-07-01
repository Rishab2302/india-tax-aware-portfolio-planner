"""Test package for india-tax-aware-portfolio-planner.

The skill folder name contains hyphens, so its scripts cannot be imported as a
package. This shim puts the scripts directory on sys.path so tests can import
the modules directly (redact_sensitive_fields, normalize_holdings,
compute_capital_gains, simulate_tax_scenarios).
"""
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SKILL_DIR = REPO_ROOT / "india-tax-aware-portfolio-planner"
SCRIPTS_DIR = SKILL_DIR / "scripts"
ASSETS_DIR = SKILL_DIR / "assets"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
