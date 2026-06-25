import json
import os
import sys
import subprocess
import shutil
from pathlib import Path
from PIL import Image
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).parent.parent))
from modules.asset_resolver import AssetResolver

load_dotenv()

FONT_DIR = "/opt/homebrew/Caskroom/font-noto-sans-cjk-jp/2.004"
FFMPEG = "/opt/homebrew/opt/ffmpeg-full/bin/ffmpeg"
FFPROBE = "/opt/homebrew/opt/ffmpeg-full/bin/ffprobe"


def prepare_image(src: Path, width: int = 1920, height: int = 1080) -> Path:
    """縦横比を保ったまま1920x1080に収める"""
    out_path = src.parent / f"{src.stem}_prepared.jpg"
    img = Image.open(src).convert("RGB")
    img_w, img_h = img.size
    ratio = min(width / img_w, height / img_h)
    new_w = int(img_w * ratio)
    new_h = int(img_h * ratio)
    img_resized = img.resize((new_w, new_h), Image.LANCZOS)
    background = Image.new("RGB", (width, height), (0, 0, 0))
    offset_x = (width - new_w) // 2
    offset_y = (height - new_h) // 2
    background.paste(img_resized, (offset_x, offset_y))
    background.save(out_path, "JPEG", quality=95)
    return out_path


def build_video(
    mp3_path: str,
    ass_path: str,
    insert_points_path: str,
    aligned_path: str,
    asset_cache_dir: str = "assets/cache",
    asset_local_dir: str = "assets/players",
    output_path: str = "output/final.mp4",
    width: int = 1920,
    height: int = 1080,
    subtitles_per_image: int = 3,
):
    mp3 = Path(mp3_path)
    ass = Path(ass_path)
    srt = Path(ass_path.replace(".ass", ".srt"))
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    # MP3の長さを取得
    result = subprocess.run(
        [FFPROBE, "-v", "quiet", "-print_format", "json", "-show_format", str(mp3)],
        capture_output=True, text=True
    )
    duration = float(json.loads(result.stdout)["format"]["duration"])
    print(f"[MP3] 長さ: {duration:.1f}秒")

    # データ読み込み
    insert_points = json.loads(Path(insert_points_path).read_text(encoding="utf-8"))
    aligned = json.loads(Path(aligned_path).read_text(encoding="utf-8"))

    # asset_resolverを初期化
    resolver = AssetResolver(
        local_dir=asset_local_dir,
        cache_dir=asset_cache_dir,
    )

    # 挿入ポイントを時系列でソート
    points = sorted(insert_points, key=lambda x: x["time"])

    # 各挿入ポイントの素材を解決
    resolved = []
    for point in points:
        name_ja = point.get("name_ja", "")
        name_en = point.get("name_en", "")
        team = point.get("team", "")

        context = ""
        for seg in aligned:
            if abs(seg["start"] - point["time"]) < 15:
                context += seg["text"]

        if point["type"] in ["player", "team_logo"]:
            asset = resolver.resolve(name_ja, name_en, team, context=context)
        else:
            asset = Path("assets/default.jpg")

        resolved.append({
            "time": point["time"],
            "asset": asset,
            "name": name_ja,
        })

    # 各区間の画像と時間を決定
    segments = []
    for i, point in enumerate(resolved):
        start = point["time"]
        end = resolved[i + 1]["time"] if i + 1 < len(resolved) else duration
        if end <= start:
            continue
        segments.append({
            "start": start,
            "end": end,
            "asset": point["asset"],
            "name": point["name"],
        })

    first_point_time = points[0]["time"] if points else duration

    print(f"\n[構成] 挿入セグメント: {len(segments)}件")

    # 画像を事前に変換
    print("\n[画像変換] 開始...")
    prepared_assets = {}
    for seg in segments:
        key = str(seg["asset"])
        if key not in prepared_assets:
            print(f"  変換中: {Path(seg['asset']).name}")
            prepared_assets[key] = prepare_image(Path(seg["asset"]), width, height)
    print(f"[画像変換] 完了 ({len(prepared_assets)}種類)")

    # 各セグメントの動画クリップを生成
    tmp_clips = []

    # 冒頭黒背景
    if first_point_time > 0:
        tmp_black = Path("output/tmp_black.mp4")
        subprocess.run([
            FFMPEG, "-y",
            "-f", "lavfi",
            "-i", f"color=black:size={width}x{height}:rate=30",
            "-t", str(first_point_time),
            "-c:v", "libx264",
            "-pix_fmt", "yuv420p",
            str(tmp_black),
        ], check=True, capture_output=True)
        tmp_clips.append(tmp_black)

    # 各セグメント
    for i, seg in enumerate(segments):
        seg_duration = seg["end"] - seg["start"]
        if seg_duration <= 0:
            continue
        tmp_clip = Path(f"output/tmp_seg_{i}.mp4")
        prepared = prepared_assets[str(seg["asset"])]

        subprocess.run([
            FFMPEG, "-y",
            "-loop", "1",
            "-i", str(prepared),
            "-t", str(seg_duration),
            "-c:v", "libx264",
            "-pix_fmt", "yuv420p",
            "-r", "30",
            "-vf", "scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080",
            str(tmp_clip),
        ], check=True, capture_output=True)
        tmp_clips.append(tmp_clip)

        if i % 10 == 0:
            print(f"[進捗] {i+1}/{len(segments)}件完了")

    print(f"[セグメント] 全{len(segments)}件完了")

    # クリップを結合
    concat_list = Path("output/concat_list.txt")
    concat_list.write_text(
        "\n".join([f"file '{c.resolve()}'" for c in tmp_clips]),
        encoding="utf-8"
    )

    tmp_video = Path("output/tmp_video.mp4")
    subprocess.run([
        FFMPEG, "-y",
        "-f", "concat",
        "-safe", "0",
        "-i", str(concat_list),
        "-c:v", "libx264",
        "-pix_fmt", "yuv420p",
        str(tmp_video),
    ], check=True, capture_output=True)

    print("[FFmpeg] 映像クリップ結合完了")

    # 映像＋音声のみ出力（字幕なし）
    subprocess.run([
        FFMPEG, "-y",
        "-i", str(tmp_video),
        "-i", str(mp3),
        "-c:v", "libx264",
        "-c:a", "aac",
        "-shortest",
        str(out),
    ], check=True, capture_output=True)

    # SRTファイルをoutputフォルダにコピー
    srt_out = out.parent / (out.stem + ".srt")
    if srt.exists():
        shutil.copy(str(srt), str(srt_out))
        print(f"[字幕SRT] {srt_out}")

    print(f"\n[完成] {out}")

    # 一時ファイルを削除
    for tmp in tmp_clips:
        if tmp.exists():
            tmp.unlink()
    for tmp in [tmp_video, concat_list]:
        if tmp.exists():
            tmp.unlink()
    for p in prepared_assets.values():
        if p.exists():
            p.unlink()

    print("✅ 動画生成完了！")
    print(f"📹 映像: {out}")
    print(f"💬 字幕: {srt_out}")
    return out


if __name__ == "__main__":
    build_video(
        mp3_path="input/full.mp3",
        ass_path="input/full.ass",
        insert_points_path="input/full_insert_points.json",
        aligned_path="input/full_aligned.json",
        output_path="output/final.mp4",
    )
