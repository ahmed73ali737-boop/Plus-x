"""Compatible command entry point; shared read-only implementation lives in infrastructure."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.infrastructure.tenant_ownership_audit import *  # noqa: F403

if __name__ == "__main__":
    raise SystemExit(main())
