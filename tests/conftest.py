import os
import sys
from pathlib import Path

# The app module builds one app at import time for `uvicorn app.main:app`.
# Keep that instance out of the way: tests build their own with :memory:.
os.environ.setdefault("SHORTLINK_DB", ":memory:")
os.environ.setdefault("SHORTLINK_API_KEY", "test-key")

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
