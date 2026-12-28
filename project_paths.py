"""Local dependencies; importing this module does not require device assets."""
import os
from pathlib import Path


ROOT = Path(__file__).resolve().parent


def local_path(variable, default):
    value = os.environ.get(variable)
    return Path(value).expanduser().resolve() if value else default


def sdk_path():
    if os.environ.get('YILOADER_SDK'):
        return local_path('YILOADER_SDK', None)
    hint = local_path('YILOADER_SDK_HINT', ROOT / 'out/arm-release/sdk-source.txt')
    if hint.is_file():
        return Path(hint.read_text(encoding='utf-8').strip()).resolve()
    # No implicit checkout selection: release and joint builds must be explicit.
    return ROOT / 'out/arm-release/_deps/betterm1_sdk-src'


SDK_ROOT = sdk_path()
