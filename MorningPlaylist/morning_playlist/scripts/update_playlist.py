"""
Morning English プレイリスト更新スクリプト（エントリポイント）

毎朝タスクスケジューラから実行される。
  1. 各ポッドキャスト番組の最新エピソードを取得
  2. プレイリストの中身を差し替え
  3. Spotify Connect で再生開始
  4. Slack に結果を通知
"""

import sys
from pathlib import Path

# プロジェクトルートを sys.path に追加
project_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(project_root))

# リポジトリルート（shared パッケージ用）
repo_root = project_root.parent.parent
sys.path.insert(0, str(repo_root))

from dotenv import load_dotenv

# .env 読み込み
load_dotenv(project_root / ".env")

import spotipy

from shared.config import init_config
from src.auth import cache_path, make_auth_manager
from src.playlist_updater import run


def main():
    # 設定読み込み
    init_config(project_root / "config.json")

    # Spotify 認証
    if not cache_path(project_root).exists():
        raise SystemExit("Spotify のトークンがありません。scripts/reauth.py で認証してください")

    # タスクスケジューラからの実行でブラウザを開いて止まらないよう open_browser=False
    sp = spotipy.Spotify(auth_manager=make_auth_manager(project_root, open_browser=False))

    run(sp)


if __name__ == "__main__":
    main()
