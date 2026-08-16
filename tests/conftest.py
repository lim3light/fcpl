import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

# config.py requires these at import time (pydantic-settings). Tests don't
# talk to real Discord/api-football, so placeholders are fine here — never
# read from or write to the real .env for this.
os.environ.setdefault("DISCORD_TOKEN", "test-placeholder")
os.environ.setdefault("API_KEY", "test-placeholder")
