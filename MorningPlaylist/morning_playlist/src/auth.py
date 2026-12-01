"""
Spotify 認証（SpotifyOAuth の組み立て）。

update_playlist.py（毎朝の実行）と reauth.py（手動の再認証）で同じ設定を使う。
トークンは morning_playlist/.cache に保存され、spotipy が自動で更新する。
"""

import os
from pathlib import Path

from spotipy.oauth2 import SpotifyOAuth

SCOPES = (
    "playlist-read-private "
    "playlist-modify-public "
    "playlist-modify-private "
    "user-read-playback-state "
    "user-modify-playback-state"
)
DEFAULT_REDIRECT_URI = "http://127.0.0.1:8888/callback"


def cache_path(project_root: Path) -> Path:
    return project_root / ".cache"


def make_auth_manager(project_root: Path, open_browser: bool = True) -> SpotifyOAuth:
    """.env の値から SpotifyOAuth を作る（load_dotenv 済みであること）。"""
    return SpotifyOAuth(
        client_id=os.getenv("SPOTIFY_CLIENT_ID"),
        client_secret=os.getenv("SPOTIFY_CLIENT_SECRET"),
        redirect_uri=os.getenv("SPOTIFY_REDIRECT_URI", DEFAULT_REDIRECT_URI),
        scope=SCOPES,
        cache_path=str(cache_path(project_root)),
        open_browser=open_browser,
    )
