"""
Morning English プレイリスト更新 & 再生のコアロジック

1. 指定ポッドキャスト番組から最新エピソードを取得
2. 合計再生時間が target_minutes 以内に収まるよう選択
3. プレイリストの中身を差し替え
4. Spotify Connect で指定デバイスに再生開始
"""

import json
import os
import time
from datetime import datetime
from pathlib import Path

import spotipy

from shared.config import get_config
from shared.logger import get_logger
from shared import slack


# 見つかったデバイスの ID を覚えておくファイル。Echo は Spotify をしばらく使わないと
# devices() の一覧から消えるので、一覧に無い朝はこの ID に直接再生を指示してみる。
DEVICE_CACHE = Path(__file__).resolve().parent.parent / ".device_cache.json"


def _load_device_cache(path: Path = DEVICE_CACHE) -> dict[str, str]:
    """{デバイス名: デバイスID} を読む。壊れていたら空にする。"""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return {str(k): str(v) for k, v in data.items()}
    except (OSError, ValueError, AttributeError):
        return {}


def _remember_devices(devices: list[dict], path: Path = DEVICE_CACHE) -> None:
    cache = _load_device_cache(path)
    cache.update({d["name"]: d["id"] for d in devices if d.get("id")})
    try:
        path.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError as e:
        _logger().warning(f"デバイス ID の保存に失敗しました: {e}")


def _play_on_cached_device(sp: spotipy.Spotify, device_name: str, context_uri: str) -> str | None:
    """一覧に出ていないデバイスへ、覚えておいた ID で再生を指示する。成功したらデバイス名。"""
    for name, device_id in _load_device_cache().items():
        if device_name.lower() not in name.lower():
            continue
        try:
            sp.start_playback(device_id=device_id, context_uri=context_uri)
        except spotipy.SpotifyException as e:
            _logger().warning(f"覚えておいた '{name}' での再生に失敗: {e}")
            continue
        _logger().info(f"再生開始: {name}（覚えておいた ID で指示）")
        return name
    return None


APP_WAIT_SEC = 40  # Spotify アプリを起動してから Connect の一覧に出るまで待つ最大秒数


def _launch_app_and_wait(sp: spotipy.Spotify, device_name: str) -> list[dict]:
    """config の spotify.launch_app_id があれば PC の Spotify アプリを起動し、
    device_name が一覧に出るまで待つ。最後に取れた一覧を返す。"""
    app_id = get_config()["spotify"].get("launch_app_id")
    devices = sp.devices().get("devices", [])
    if not app_id or any(device_name.lower() in d["name"].lower() for d in devices):
        return devices
    _logger().info(f"'{device_name}' が一覧にないため Spotify アプリを起動します")
    try:
        os.startfile(f"shell:AppsFolder\\{app_id}")
    except OSError as e:
        _logger().warning(f"Spotify アプリの起動に失敗: {e}")
        return devices
    deadline = time.monotonic() + APP_WAIT_SEC
    while time.monotonic() < deadline:
        time.sleep(3)
        devices = sp.devices().get("devices", [])
        if any(device_name.lower() in d["name"].lower() for d in devices):
            break
    return devices


def _logger():
    return get_logger(__name__)


def fetch_latest_episodes(sp: spotipy.Spotify) -> list[dict]:
    """各番組から最新エピソードを取得する。"""
    cfg = get_config()
    shows = cfg["spotify"]["shows"]
    episodes = []

    for show in shows:
        try:
            result = sp.show_episodes(show["id"], limit=5, market="JP")
            items = result.get("items", [])
            for ep in items:
                ep["_show_name"] = show["name"]
            episodes.extend(items)
            _logger().info(f"{show['name']}: {len(items)} エピソード取得")
        except Exception as e:
            _logger().warning(f"{show['name']}: 取得失敗 ({e})")

    return episodes


def select_episodes(episodes: list[dict], target_minutes: int) -> list[dict]:
    """合計再生時間が target_minutes 以内に収まるようエピソードを選択する。

    各番組から均等に選ぶため、番組ごとにラウンドロビンで追加する。
    """
    from collections import OrderedDict

    target_ms = target_minutes * 60 * 1000

    # 番組ごとにグループ化（取得順＝新しい順を維持）
    by_show: OrderedDict[str, list[dict]] = OrderedDict()
    for ep in episodes:
        name = ep.get("_show_name", "unknown")
        by_show.setdefault(name, []).append(ep)

    selected = []
    total_ms = 0

    # ラウンドロビンで各番組から1エピソードずつ追加
    max_rounds = max((len(v) for v in by_show.values()), default=0)
    for round_idx in range(max_rounds):
        for show_name, eps in by_show.items():
            if round_idx >= len(eps):
                continue
            ep = eps[round_idx]
            if total_ms + ep["duration_ms"] <= target_ms:
                selected.append(ep)
                total_ms += ep["duration_ms"]

    return selected


def update_playlist(sp: spotipy.Spotify, episodes: list[dict]) -> None:
    """プレイリストの中身を差し替える。"""
    cfg = get_config()
    playlist_id = cfg["spotify"]["playlist_id"]
    uris = [ep["uri"] for ep in episodes]

    sp.playlist_replace_items(playlist_id, uris)
    _logger().info(f"プレイリスト更新完了: {len(uris)} エピソード")


def start_playback(sp: spotipy.Spotify, device_name_override: str | None = None) -> str | None:
    """Spotify Connect で指定デバイスに再生を開始する。

    Args:
        device_name_override: 指定時、config の device_name の代わりに使用する。

    Returns:
        再生開始したデバイス名。デバイスが見つからない場合は None。
    """
    cfg = get_config()
    playlist_id = cfg["spotify"]["playlist_id"]
    device_name = device_name_override or cfg["spotify"]["device_name"]

    context_uri = f"spotify:playlist:{playlist_id}"
    devices = _launch_app_and_wait(sp, device_name)
    if not devices:
        _logger().warning("Spotify Connect デバイスが一覧にありません。覚えておいた ID で試します")
        return _play_on_cached_device(sp, device_name, context_uri)
    _remember_devices(devices)

    # 指定デバイス名を部分一致で検索
    target = None
    for d in devices:
        if device_name.lower() in d["name"].lower():
            target = d
            break

    # 見つからなければ覚えておいた ID → アクティブなデバイス → 先頭 の順で試す
    if not target:
        played = _play_on_cached_device(sp, device_name, context_uri)
        if played:
            return played
        _logger().warning(f"'{device_name}' が見つからないためフォールバックします")
        target = next((d for d in devices if d["is_active"]), devices[0])

    sp.start_playback(
        device_id=target["id"],
        context_uri=context_uri,
    )
    _logger().info(f"再生開始: {target['name']} ({target['type']})")
    return target["name"]


def send_slack_success(episodes: list[dict], device_name: str | None) -> None:
    """成功時の Slack 通知を送信する。"""
    cfg = get_config()
    webhook_url = cfg.get("slack", {}).get("webhook_url", "")
    playlist_id = cfg["spotify"]["playlist_id"]
    playlist_url = f"https://open.spotify.com/playlist/{playlist_id}"

    total_min = sum(ep["duration_ms"] for ep in episodes) / 60000
    device_text = device_name or "デバイス未検出（再生スキップ）"

    lines = []
    for ep in episodes:
        dur = ep["duration_ms"] / 60000
        name = ep["name"][:55]
        show = ep.get("_show_name", "")
        lines.append(f"  *{show}*: {name} ({dur:.0f}分)")

    episode_list = "\n".join(lines)

    blocks = [
        slack.section(
            f":headphones: *<{playlist_url}|Morning English>* 更新完了\n\n"
            f"{episode_list}\n\n"
            f"合計: *{total_min:.0f}分* | 再生先: *{device_text}*"
        ),
    ]

    slack.send_webhook(webhook_url, {"blocks": blocks}, logger=_logger())


def send_slack_failure(error: str) -> None:
    """失敗時の Slack 通知を送信する。"""
    cfg = get_config()
    webhook_url = cfg.get("slack", {}).get("webhook_url", "")

    blocks = [
        slack.section(
            f":warning: *Morning English 更新失敗*\n\n"
            f"エラー: {error}\n"
            f"前日のプレイリストがそのまま残っています\n"
            ":key: 認証エラー（invalid_grant / revoked）なら、PC の "
            "`MorningPlaylist/morning_playlist` で `scripts/reauth.py` を実行してください"
        ),
    ]

    slack.send_webhook(webhook_url, {"blocks": blocks}, logger=_logger())


def _get_active_schedule(cfg: dict) -> dict | None:
    """現在時刻に一致するスケジュールを返す。一致しなければ None。"""
    schedules = cfg.get("spotify", {}).get("schedules", [])
    if not schedules:
        return None

    now = datetime.now()
    current_min = now.hour * 60 + now.minute

    for sched in schedules:
        parts = sched.get("start", "").split(":")
        if len(parts) != 2:
            continue
        sched_min = int(parts[0]) * 60 + int(parts[1])
        # 起動時刻の前後 10 分以内なら一致とみなす
        if abs(current_min - sched_min) <= 10:
            return sched

    return None


def run(sp: spotipy.Spotify) -> None:
    """メイン処理: エピソード取得 → プレイリスト更新 → 再生開始 → 通知"""
    cfg = get_config()

    # スケジュールから再生時間とデバイスを決定
    schedule = _get_active_schedule(cfg)
    if schedule:
        start_parts = schedule["start"].split(":")
        end_parts = schedule["end"].split(":")
        target_minutes = (
            (int(end_parts[0]) * 60 + int(end_parts[1]))
            - (int(start_parts[0]) * 60 + int(start_parts[1]))
        )
        sched_device = schedule.get("device_name")
        label = schedule.get("label", schedule["start"])
        _logger().info(f"スケジュール '{label}' に一致: {target_minutes}分")
    else:
        target_minutes = cfg["spotify"].get("target_minutes", 90)
        sched_device = None

    try:
        # エピソード取得
        episodes = fetch_latest_episodes(sp)
        if not episodes:
            raise RuntimeError("エピソードが1件も取得できませんでした")

        # 選択
        selected = select_episodes(episodes, target_minutes)
        total_min = sum(ep["duration_ms"] for ep in selected) / 60000
        _logger().info(f"選択: {len(selected)} エピソード / {total_min:.0f}分")

        # プレイリスト更新
        update_playlist(sp, selected)

        # 少し待ってから再生（Spotify 側の反映待ち）
        time.sleep(2)

        # 再生開始
        device_name = start_playback(sp, device_name_override=sched_device)

        # 成功通知
        send_slack_success(selected, device_name)

    except Exception as e:
        _logger().error(f"処理失敗: {e}")
        send_slack_failure(str(e))
        raise
