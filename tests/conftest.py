import sys
from pathlib import Path

# Ensure local imports like `import backend` work reliably under pytest.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

