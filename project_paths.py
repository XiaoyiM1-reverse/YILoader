"""Local dependencies; importing this module does not require device assets."""
import os
from pathlib import Path


ROOT = Path(__file__).resolve().parent


def local_path(variable, default):
    value = os.environ.get(variable)
    return Path(value).expanduser().resolve() if value else default


SDK_ROOT = local_path('YILOADER_SDK', ROOT / 'BetterM1-SDK')
