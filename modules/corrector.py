import json
import os
import anthropic
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()
client = anthropic.Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))


def detect_insert_points(aligned: list) -> list:
    """
    台本全体を通じて各セグメントに表示すべき画像を割り当てる
    """
    text_with_time = "\n".join(
        [f"[{item['start']:.1f}s] {item['text']}" for item in aligned]
    )

    response = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=4000,
        messages=[{
            "role": "user",
            "content": f"""以下はMLB野球解説動画の台本です。
各時間帯に表示すべき画像の挿入ポイントをすべて検出し、JSON配列のみ返してください。

重要なルール:
・選手や球団の名前が登場したらその画像を表示する
・名前が登場しなくても、その選手についての話が続いている場合は同じ画像を継続して表示する
・話題が変わったら新しい挿入ポイントを追加する
・黒画面の時間をできるだけなくす

検出すべき挿入タイプ:
- player: 選手名が登場 → name_ja（日本語名）, name_en（英語フルネーム）, team（球団名英語）
- team_logo: 球団名が登場 → name_ja（日本語）, name_en（英語）
- stats: スタッツ・成績に言及 → label（内容）

出力例:
[
  {{"time": 1.2, "type": "player", "name_ja": "大谷翔平", "name_en": "Shohei Ohtani", "team": "Dodgers"}},
  {{"time": 10.5, "type": "team_logo", "name_ja": "ドジャース", "name_en": "Dodgers"}},
  {{"time": 20.0, "type": "player", "name_ja": "大谷翔平", "name_en": "Shohei Ohtani", "team": "Dodgers"}}
]

台本:
{text_with_time}
"""
        }]
    )

    result_text = response.content[0].text.strip()
    result_text = result_text.replace("```json", "").replace("```", "").strip()
    return json.loads(result_text)


def detect_image_switch_points(aligned: list, insert_points: list) -> list:
    """
    話題が変わったタイミングで画像を切り替えるポイントを検出
    各挿入ポイント区間内で1〜3字幕ごとに切り替えタイミングを判断
    """
    points = sorted(insert_points, key=lambda x: x["time"])
    duration = aligned[-1]["end"] if aligned else 0

    result_points = []

    for i, point in enumerate(points):
        start = point["time"]
        end = points[i + 1]["time"] if i + 1 < len(points) else duration

        # この区間の字幕を取得
        subs = [s for s in aligned if start <= s["start"] < end]

        if not subs:
            result_points.append(point)
            continue

        if len(subs) <= 1:
            result_points.append(point)
            continue

        # Claude APIで話題の切り替わりを検出
        subs_text = "\n".join([f"[{s['start']:.1f}s] {s['text']}" for s in subs])

        response = client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=500,
            messages=[{
                "role": "user",
                "content": f"""以下は「{point.get('name_ja', '')}」についての解説字幕です。
話題が変わったタイミングの時刻をJSON配列で返してください。

ルール:
・話題が変わった = 新しい観点・エピソード・情報に切り替わった瞬間
・1〜3字幕ごとに切り替えを検出（細かすぎず粗すぎず）
・最初の時刻は必ず含める
・JSONのみ返す（説明不要）

出力例: [{{"time": 1.2}}, {{"time": 8.5}}, {{"time": 15.0}}]

字幕:
{subs_text}
"""
            }]
        )

        try:
            result_text = response.content[0].text.strip()
            result_text = result_text.replace("```json", "").replace("```", "").strip()
            switch_points = json.loads(result_text)

            for sp in switch_points:
                new_point = dict(point)
                new_point["time"] = sp["time"]
                result_points.append(new_point)

        except Exception:
            result_points.append(point)

    return sorted(result_points, key=lambda x: x["time"])


def save_insert_points(insert_points: list, output_path: str):
    Path(output_path).write_text(
        json.dumps(insert_points, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )
    print(f"[保存] {output_path}")


def print_insert_points(insert_points: list):
    for point in insert_points:
        t = f"{point['time']:6.1f}s"
        if point["type"] == "player":
            print(f"[{t}] 選手: {point['name_ja']} / {point['name_en']} ({point.get('team', '')})")
        elif point["type"] == "team_logo":
            print(f"[{t}] 球団: {point['name_ja']} / {point['name_en']}")
        elif point["type"] == "stats":
            print(f"[{t}] スタッツ: {point['label']}")


if __name__ == "__main__":
    aligned = json.loads(
        Path("input/full_aligned.json").read_text(encoding="utf-8")
    )

    print("Claude APIで挿入ポイントを検出中...")
    insert_points = detect_insert_points(aligned)

    print(f"\n=== 挿入ポイント ({len(insert_points)}件) ===")
    print_insert_points(insert_points)

    print("\nClaude APIで画像切り替えタイミングを検出中...")
    switch_points = detect_image_switch_points(aligned, insert_points)

    print(f"\n=== 画像切り替えポイント ({len(switch_points)}件) ===")
    print_insert_points(switch_points)

    save_insert_points(switch_points, "input/full_insert_points.json")
