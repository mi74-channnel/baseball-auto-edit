import os
import json
import requests
import anthropic
import subprocess
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

YOUTUBE_API_KEY = os.getenv("YOUTUBE_API_KEY")
client = anthropic.Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))
DEFAULT_VIDEO_DURATION = 7  # 最大7秒


class VideoResolver:
    def __init__(
        self,
        local_dir: str = "assets/players",
        cache_dir: str = "assets/video_cache",
    ):
        self.local_dir = Path(local_dir)
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def resolve(
        self,
        name_ja: str,
        name_en: str = "",
        context: str = "",
    ) -> object:
        """
        動画を解決する（ローカル → キャッシュ → YouTube検索の順）
        返り値: 動画Pathまたはフォールバック用画像Path
        """
        # 1. ローカル素材チェック
        local = self._find_local(name_ja)
        if local:
            print(f"[ローカル動画] {name_ja} → {local}")
            return local, "video"

        # 2. キャッシュチェック（同じ動画を使い回し）
        cached = self._find_cache(name_ja)
        if cached:
            print(f"[キャッシュ動画] {name_ja} → {cached}")
            return cached, "video"

        # 3. YouTube検索
        print(f"[YouTube検索中] {name_ja} ({name_en})...")
        return self._search_and_download(name_ja, name_en, context)

    def _find_local(self, name_ja: str) -> object:
        for ext in [".mp4", ".mov", ".avi"]:
            p = self.local_dir / f"{name_ja}{ext}"
            if p.exists():
                return p
        return None

    def _find_cache(self, name_ja: str) -> object:
        p = self.cache_dir / f"{name_ja}.mp4"
        if p.exists():
            return p
        return None

    def _search_youtube(self, name_ja: str, name_en: str, context: str) -> list:
        """YouTube Data APIで動画を検索"""
        if name_en:
            query = f"{name_en} interview 2024 2025 baseball"
        else:
            query = f"{name_ja} インタビュー 最新 野球"

        params = {
            "key": YOUTUBE_API_KEY,
            "q": query,
            "part": "snippet",
            "type": "video",
            "maxResults": 10,
            "order": "relevance",
            "videoDuration": "medium",  # 4分以上20分以下
        }

        try:
            res = requests.get(
                "https://www.googleapis.com/youtube/v3/search",
                params=params,
                timeout=10,
            )
            items = res.json().get("items", [])
            return items
        except Exception as e:
            print(f"[エラー] YouTube検索失敗: {e}")
            return []

    def _validate_video(
        self, title: str, description: str, name_ja: str, name_en: str, context: str
    ) -> bool:
        """Claude APIで動画がインタビュー動画か判定"""
        response = client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=100,
            messages=[{
                "role": "user",
                "content": f"""以下のYouTube動画は{name_ja}（{name_en}）の
インタビューまたは発言シーンを含む動画ですか？

タイトル: {title}
説明: {description[:200]}
台本の文脈: {context}

条件:
・{name_ja}本人が話している映像である
・最近（2023年以降）の動画である
・試合のハイライトのみの動画ではない

「はい」または「いいえ」のみ答えてください。"""
            }]
        )
        return response.content[0].text.strip().startswith("はい")

    def _get_video_duration(self, video_path: Path) -> float:
        """動画の長さを取得（秒）"""
        result = subprocess.run(
            [
                "ffprobe", "-v", "quiet",
                "-print_format", "json",
                "-show_format",
                str(video_path),
            ],
            capture_output=True, text=True
        )
        info = json.loads(result.stdout)
        return float(info["format"]["duration"])

    def _download_and_trim(
        self, video_id: str, name_ja: str, max_seconds: int = 7
    ) -> object:
        """動画をダウンロードして最初の7秒にトリミング"""
        url = f"https://www.youtube.com/watch?v={video_id}"
        tmp_path = self.cache_dir / f"{name_ja}_tmp.mp4"
        save_path = self.cache_dir / f"{name_ja}.mp4"

        try:
            # yt-dlpでダウンロード
            subprocess.run([
                "yt-dlp",
                "-f", "mp4[height<=480]/best[height<=480]",
                "-o", str(tmp_path),
                "--no-playlist",
                url,
            ], check=True, capture_output=True)

            # 動画の長さを確認
            duration = self._get_video_duration(tmp_path)

            if duration <= max_seconds:
                # そのまま使用
                tmp_path.rename(save_path)
            else:
                # 最初の7秒にトリミング
                subprocess.run([
                    "ffmpeg", "-y",
                    "-i", str(tmp_path),
                    "-t", str(max_seconds),
                    "-c:v", "libx264",
                    "-c:a", "aac",
                    str(save_path),
                ], check=True, capture_output=True)
                tmp_path.unlink()

            print(f"[動画取得成功] {name_ja} ({min(duration, max_seconds):.1f}秒)")
            return save_path

        except Exception as e:
            print(f"[動画DLエラー] {e}")
            if tmp_path.exists():
                tmp_path.unlink()
            return None

    def _search_and_download(
        self, name_ja: str, name_en: str, context: str
    ) -> tuple:
        """YouTube検索→判定→ダウンロード"""
        items = self._search_youtube(name_ja, name_en, context)

        for i, item in enumerate(items):
            video_id = item["id"]["videoId"]
            title = item["snippet"]["title"]
            description = item["snippet"]["description"]

            print(f"  [{i+1}/10] 判定中: {title[:40]}...")

            # Claude APIで判定
            is_valid = self._validate_video(
                title, description, name_ja, name_en, context
            )

            if not is_valid:
                print(f"  → 条件不一致 スキップ")
                continue

            # ダウンロード＆トリミング
            video_path = self._download_and_trim(video_id, name_ja)

            if video_path:
                # 動画の長さを確認（8秒超えたら画像にフォールバック）
                duration = self._get_video_duration(video_path)
                if duration > 8:
                    print(f"  → 動画が長すぎるため画像にフォールバック")
                    video_path.unlink()
                    return None, "image"
                return video_path, "video"

        print(f"[フォールバック] {name_ja} の動画が見つからず → 画像を使用")
        return None, "image"


if __name__ == "__main__":
    resolver = VideoResolver()

    # テスト：デーブ・ロバーツ監督
    path, media_type = resolver.resolve(
        name_ja="デーブ・ロバーツ",
        name_en="Dave Roberts",
        context="ロバーツ監督は「大谷は家族を最優先にすべき」と話しています",
    )

    print(f"\n=== 結果 ===")
    print(f"タイプ: {media_type}")
    print(f"パス: {path}")
