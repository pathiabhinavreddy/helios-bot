"""Environment variable loader from .env files without external dependencies."""
import os
from pathlib import Path


def load_dotenv(path: str = '.env') -> bool:
    """Load key-value pairs from a .env file into os.environ if not already set."""
    env_path = Path(path)
    if not env_path.is_file():
        return False
    try:
        with open(env_path, 'r', encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith('#'):
                    continue
                if '=' in line:
                    key, val = line.split('=', 1)
                    key = key.strip()
                    val = val.strip()
                    # Strip wrapping quotes if present
                    if len(val) >= 2 and (
                        (val.startswith('"') and val.endswith('"'))
                        or (val.startswith("'") and val.endswith("'"))
                    ):
                        val = val[1:-1]
                    # Do not overwrite existing environment variables
                    if key and key not in os.environ:
                        os.environ[key] = val
        return True
    except Exception:
        return False

