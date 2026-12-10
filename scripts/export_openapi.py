import json
from pathlib import Path

from app.config import Settings
from app.main import create_app

target = Path(__file__).resolve().parents[1] / "contracts" / "openapi.json"
target.write_text(json.dumps(create_app(Settings(_env_file=None)).openapi(), indent=2, sort_keys=True) + "\n")
