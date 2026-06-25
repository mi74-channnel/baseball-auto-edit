import json
import re
import sys
import subprocess
from pathlib import Path
from PIL import Image
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).parent.parent))
from modules.asset_resolver import AssetResolver
from modules.corrector import detect_insert_points, save_insert_points

load_dotenv()

FFMPEG = "/opt/homebrew/opt/ffmpeg-full/bin/ffmpeg"
FFPROBE = "/opt/homebrew/opt/ffmpeg-full/bin/ffprobe"
COLORKEY = "0x75BC3F:0.15:0.05"


def get_video_duration(video_path):
    result = subprocess.run(
        [FFPROBE, "-v", "quiet", "-print_format", "json", "-show_format", str(video_path)],
        capture_output=True, text=True
    )
    return float(json.loads(result.stdout)["format"]["duration"])


def parse_srt(srt_path):
    content = Path(srt_path).read_text(encoding="utf-8")
    pattern = r"\d+\n(\d{2}:\d{2}:\d{2},\d{3}) --> (\d{2}:\d{2}:\d{2},\d{3})\n(.*?)(?=\n\n|\Z)"
    matches = re.findall(pattern, content, re.DOTALL)

    def to_seconds(t):
        h, m, s = t.split(":")
        s, ms = s.split(",")
        return int(h)*3600 + int(m)*60 + int(s) + int(ms)/1000

    segments = []
    for start_str, end_str, text in matches:
        segments.append({
            "start": to_seconds(start_str),
            "end": to_seconds(end_str),
            "text": text.strip().replace("\n", " "),
        })
    return segments


def prepare_image(src, width=1920, height=1080):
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


ANIMATIONS = ["zoom_in", "zoom_out", "scroll_left", "scroll_right", "scroll_up"]


def get_animation_filter(animation, duration, fps=30):
    # アニメーションなし（静止画）
    return "scale=1920:1080"


def make_clip(ffmpeg, image, video, seg_start, seg_duration, colorkey, output, fps=30, animation=None):
    import random
    if animation is None:
        animation = random.choice(ANIMATIONS)

    anim_filter = get_animation_filter(animation, seg_duration, fps)

    result = subprocess.run([
        ffmpeg, "-y",
        "-loop", "1", "-r", str(fps), "-i", str(image),
        "-i", str(video),
        "-filter_complex",
        f"[0:v]{anim_filter},fps={fps}[bg];"
        f"[1:v]trim=start={seg_start}:duration={seg_duration},setpts=PTS-STARTPTS,fps={fps},colorkey={colorkey}[fg];"
        f"[1:a]atrim=start={seg_start}:duration={seg_duration},asetpts=PTS-STARTPTS[aud];"
        f"[bg][fg]overlay=0:0[out]",
        "-map", "[out]", "-map", "[aud]",
        "-t", str(seg_duration),
        "-r", str(fps),
        "-c:v", "libx264", "-c:a", "aac", "-pix_fmt", "yuv420p",
        str(output),
    ], capture_output=True)
    return result.returncode == 0


def build_video_from_vrew(
    video_path,
    srt_path,
    output_path="output/final_vrew.mp4",
    asset_cache_dir="assets/cache",
    asset_local_dir="assets/players",
    width=1920,
    height=1080,
    progress_callback=None,
):
    def progress(msg):
        print(msg)
        if progress_callback:
            progress_callback(msg)

    video = Path(video_path)
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    duration = get_video_duration(video_path)
    progress(f"[動画] 長さ: {duration:.1f}秒")

    progress("[SRT] 読み込み中...")
    srt_segs = parse_srt(srt_path)
    progress(f"[SRT] {len(srt_segs)}件")

    progress("[Claude API] 挿入ポイント検出中...")
    half = len(srt_segs) // 2
    points_1 = detect_insert_points(srt_segs[:half])
    points_2 = detect_insert_points(srt_segs[half:])
    all_points = sorted(points_1 + points_2, key=lambda x: x["time"])

    new_points = []
    last_player = None
    for p in all_points:
        if p["type"] == "player":
            last_player = p
            new_points.append(p)
        elif p["type"] in ["team_logo", "stats"]:
            if last_player:
                new_point = dict(last_player)
                new_point["time"] = p["time"]
                new_points.append(new_point)

    seen = set()
    final_points = []
    for p in new_points:
        key = f"{p['time']:.1f}"
        if key not in seen:
            seen.add(key)
            final_points.append(p)

    save_insert_points(final_points, "input/vrew_insert_points.json")
    progress(f"[挿入ポイント] {len(final_points)}件")

    progress("[素材] 解決中...")
    resolver = AssetResolver(local_dir=asset_local_dir, cache_dir=asset_cache_dir)

    # 各SRT字幕に画像を割り当て（2行ごとに切り替え）
    image_segments = []

    for i, srt in enumerate(srt_segs):
        point = None
        for p in reversed(final_points):
            if p["time"] <= srt["start"]:
                point = p
                break
        if point is None and final_points:
            point = final_points[0]

        if point:
            name_ja = point.get("name_ja", "")
            name_en = point.get("name_en", "")
            team = point.get("team", "")

            # 2行ごとに画像切り替え
            if i % 2 == 0:
                asset = resolver.resolve(name_ja, name_en, team, context=srt["text"])
            else:
                asset = image_segments[-1]["asset"] if image_segments else resolver.resolve(name_ja, name_en, team, context=srt["text"])

            image_segments.append({
                "start": srt["start"],
                "end": srt["end"],
                "asset": asset,
                "name": name_ja,
            })

    progress(f"[構成] {len(image_segments)}件")

    # 画像を事前変換
    progress("[画像変換] 開始...")
    prepared = {}
    for seg in image_segments:
        key = str(seg["asset"])
        if key not in prepared:
            prepared[key] = prepare_image(Path(seg["asset"]), width, height)
    progress(f"[画像変換] 完了 ({len(prepared)}種類)")

    tmp_clips = []

    # 冒頭
    first_start = srt_segs[0]["start"] if srt_segs else 0
    if first_start > 0:
        tmp_intro = Path("output/tmp_intro.mp4")
        subprocess.run([
            FFMPEG, "-y", "-i", str(video),
            "-t", str(first_start),
            "-r", "30",
            "-c:v", "libx264", "-c:a", "aac", "-pix_fmt", "yuv420p",
            str(tmp_intro),
        ], check=True, capture_output=True)
        tmp_clips.append(tmp_intro)
        progress(f"[冒頭] 0s → {first_start:.1f}s")

    # 各セグメント
    for i, seg in enumerate(image_segments):
        seg_duration = round(seg["end"] - seg["start"], 3)
        if seg_duration <= 0:
            continue
        tmp_clip = Path(f"output/tmp_seg_{i:04d}.mp4")
        p = prepared[str(seg["asset"])]

        ok = make_clip(FFMPEG, p, video, seg["start"], seg_duration, COLORKEY, tmp_clip, animation=seg.get("animation"))
        if ok:
            tmp_clips.append(tmp_clip)
        else:
            progress(f"  [警告] seg{i}でエラー")

        if i % 10 == 0:
            progress(f"[進捗] {i+1}/{len(image_segments)}件完了")

    # 末尾
    last_end = srt_segs[-1]["end"] if srt_segs else duration
    if last_end < duration:
        tmp_last = Path("output/tmp_last.mp4")
        last_asset = prepared[str(image_segments[-1]["asset"])]
        ok = make_clip(FFMPEG, last_asset, video, last_end, duration - last_end, COLORKEY, tmp_last)
        if ok:
            tmp_clips.append(tmp_last)
            progress(f"[末尾] {last_end:.1f}s → {duration:.1f}s")

    progress("[セグメント] 全件完了")

    concat_list = Path("output/concat_list.txt")
    concat_list.write_text("\n".join([f"file '{c.resolve()}'" for c in tmp_clips]), encoding="utf-8")

    subprocess.run([
        FFMPEG, "-y", "-f", "concat", "-safe", "0",
        "-i", str(concat_list),
        "-c:v", "libx264", "-c:a", "aac", "-r", "30",
        str(out),
    ], check=True, capture_output=True)

    for tmp in tmp_clips:
        if tmp.exists(): tmp.unlink()
    if concat_list.exists(): concat_list.unlink()
    for p in prepared.values():
        if p.exists(): p.unlink()

    progress(f"✅ 完成: {out}")
    return out


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("video")
    parser.add_argument("srt")
    parser.add_argument("--output", default="output/final_vrew.mp4")
    args = parser.parse_args()
    build_video_from_vrew(args.video, args.srt, args.output)
