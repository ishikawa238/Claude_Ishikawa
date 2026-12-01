"""
Spotify の再認証（手動で実行する）。

Slack に「Refresh token revoked」などの認証エラーが来たときに使う。
古いトークン（.cache）を .cache.bak に退避してからブラウザで Spotify の認可画面を開き、
新しいトークンを .cache に保存する。プレイリストの変更や再生はしない。

使い方（morning_playlist/ から）:
    .\\venv\\Scripts\\python.exe scripts\\reauth.py
"""

import sys
from pathlib import Path

project_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(project_root))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(project_root / ".env")

import spotipy  # noqa: E402

from src.auth import cache_path, make_auth_manager  # noqa: E402


def main() -> int:
    cache = cache_path(project_root)
    if cache.exists():
        cache.replace(cache.with_name(".cache.bak"))
        print("古いトークンを .cache.bak に退避しました")

    print("ブラウザで Spotify の認可画面を開きます。ログインして「同意する」を押してください…")
    sp = spotipy.Spotify(auth_manager=make_auth_manager(project_root, open_browser=True))

    user = sp.current_user()
    print(f"認証できました: {user.get('display_name') or user.get('id')}")

    devices = sp.devices().get("devices", [])
    if devices:
        names = ", ".join(d["name"] for d in devices)
        print(f"いま見えている再生デバイス: {names}")
    else:
        print("いま見えている再生デバイスはありません（Echo が待機中だと出ないことがあります）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
