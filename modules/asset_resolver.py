import sys; sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent.parent)); from modules.image_rotator import ImageRotator
import os
import base64
import requests
import anthropic
import io
import json
from pathlib import Path
from dotenv import load_dotenv
from PIL import Image

load_dotenv()

SERPAPI_KEY = os.getenv("SERPAPI_KEY")
client = anthropic.Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))
DEFAULT_IMAGE = Path("assets/default.jpg")
CATEGORIES = ["打撃", "守備", "笑顔", "インタビュー", "エンゼルス", "ドジャース", "カージナルス", "その他"]

# 台本での名前 → フォルダ名のマッピング
NAME_MAP = {
    "田中真美子": "真美子夫人",
    "Mamiko Tanaka": "真美子夫人",
}


class AssetResolver:
    def __init__(
        self,
        local_dir: str = "assets/players",
        cache_dir: str = "assets/cache",
    ):
        self.local_dir = Path(local_dir)
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.used_images: dict = {}
        self.rotator = ImageRotator()

    def resolve(
        self,
        name_ja: str,
        name_en: str = "",
        team: str = "",
        context: str = "",
        is_retired: bool = False,
    ) -> object:
        # 名前マッピングを適用
        folder_name = NAME_MAP.get(name_ja, name_ja)

        # 1. ローカルフォルダから選択
        local = self._find_local_with_context(folder_name, name_ja, context)
        if local:
            print(f"[ローカル] {name_ja} → {local}")
            return local

        # 2. キャッシュチェック
        cached = self._find_cache(name_ja)
        if cached:
            print(f"[キャッシュ] {name_ja} → {cached}")
            return cached

        # 3. ネット検索
        print(f"[検索中] {name_ja} ({name_en})...")
        return self._search_and_validate(name_ja, name_en, team, context, is_retired)

    def _find_local_with_context(self, folder_name: str, name_ja: str, context: str) -> object:
        player_dir = self.local_dir / folder_name
        if not player_dir.exists():
            return None

        # 全画像を取得（カテゴリはファイル名のプレフィックスで判断）
        all_images = (
            list(player_dir.glob("*.jpg")) +
            list(player_dir.glob("*.jpeg")) +
            list(player_dir.glob("*.png"))
        )

        if not all_images:
            return None

        # Claude APIで台本の文脈からカテゴリを判断
        category = self._select_category(name_ja, context)
        print(f"  [カテゴリ判断] {name_ja} → {category}")

        # カテゴリに一致する画像を抽出
        matched = [img for img in all_images if img.name.startswith(category)]

        # 一致する画像がなければ全画像から選択
        if not matched:
            print(f"  [{category}]に画像なし → 全画像から選択")
            matched = all_images

        return self.rotator.pick(folder_name, matched)

    def _select_category(self, name_ja: str, context: str) -> str:
        """Claude APIで台本の文脈から最適なカテゴリを選択"""
        if not context:
            return "その他"

        response = client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=50,
            messages=[{
                "role": "user",
                "content": f"""以下の台本の文脈から、{name_ja}の画像として最適なカテゴリを1つ選んでください。

カテゴリ: 打撃 / 守備 / 笑顔 / インタビュー / その他

文脈: {context}

カテゴリ名のみ返してください。"""
            }]
        )

        result = response.content[0].text.strip()
        for cat in CATEGORIES:
            if cat in result:
                return cat
        return "その他"



    def _find_cache(self, name_ja: str) -> object:
        for ext in [".jpg", ".jpeg", ".png"]:
            p = self.cache_dir / f"{name_ja}{ext}"
            if p.exists():
                return p
        return None

    def _download_and_convert(self, img_url: str, save_path: Path) -> object:
        img_data = requests.get(img_url, timeout=5).content
        img = Image.open(io.BytesIO(img_data))
        if img.mode in ("RGBA", "P", "LA"):
            img = img.convert("RGB")
        img.save(save_path, "JPEG", quality=90)
        return save_path

    def _image_to_base64(self, path: Path) -> str:
        return base64.standard_b64encode(path.read_bytes()).decode("utf-8")

    def _validate_image(self, img_path, name_ja, name_en, team, context, is_retired):
        if is_retired:
            condition = f"・{name_ja}が写っている\n・ユニフォームを着ていない"
        else:
            condition = f"・{name_ja}（{name_en}）が写っている\n・{team}の現在のユニフォームを着ている、またはプライベートの服装\n・他球団の古いユニフォームを着ていない"

        img_b64 = self._image_to_base64(img_path)
        response = client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=100,
            messages=[{
                "role": "user",
                "content": [
                    {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": img_b64}},
                    {"type": "text", "text": f"以下の条件をすべて満たしていますか？\n{condition}\n\n「はい」または「いいえ」のみ答えてください。"}
                ]
            }]
        )
        return response.content[0].text.strip().startswith("はい")

    def _search_and_validate(self, name_ja, name_en, team, context, is_retired):
        if name_en:
            query = f"{name_en} {team} MLB baseball 2024 2025"
        else:
            query = f"{name_ja} MLB 野球 選手 最新"

        params = {
            "engine": "google_images",
            "q": query,
            "api_key": SERPAPI_KEY,
            "num": 10,
            "safe": "active",
        }

        try:
            res = requests.get("https://serpapi.com/search", params=params, timeout=15)
            items = res.json().get("images_results", [])
        except Exception as e:
            print(f"[エラー] 検索失敗: {e}")
            return DEFAULT_IMAGE

        tmp_path = self.cache_dir / f"{name_ja}_tmp.jpg"
        save_path = self.cache_dir / f"{name_ja}.jpg"

        for i, item in enumerate(items):
            img_url = item.get("original")
            if not img_url:
                continue
            try:
                self._download_and_convert(img_url, tmp_path)
                print(f"  [{i+1}/10] 画像を判定中...")
                is_valid = self._validate_image(tmp_path, name_ja, name_en, team, context, is_retired)
                if is_valid:
                    tmp_path.rename(save_path)
                    print(f"[取得成功] {name_ja} → {img_url}")
                    return save_path
                else:
                    print(f"  → 条件不一致 スキップ")
            except Exception as e:
                print(f"  → スキップ: {e}")
                continue

        print(f"[デフォルト] {name_ja} の条件を満たす画像が見つかりませんでした")
        if tmp_path.exists():
            tmp_path.unlink()
        return DEFAULT_IMAGE


if __name__ == "__main__":
    resolver = AssetResolver()

    insert_points = json.loads(
        Path("input/full_insert_points.json").read_text(encoding="utf-8")
    )
    aligned = json.loads(
        Path("input/full_aligned.json").read_text(encoding="utf-8")
    )

    results = {}
    for point in insert_points:
        name_ja = point.get("name_ja", "")
        name_en = point.get("name_en", "")
        team = point.get("team", "")

        context = ""
        for seg in aligned:
            if abs(seg["start"] - point["time"]) < 10:
                context += seg["text"]

        if point["type"] in ["player", "team_logo"]:
            path = resolver.resolve(name_ja, name_en, team, context=context)
            results[name_ja] = str(path) if path else str(DEFAULT_IMAGE)

    print("\n=== 素材解決結果 ===")
    for name, path in results.items():
        status = "⚠️デフォルト" if "default" in path else "✅"
        print(f"{status} {name}: {path}")
