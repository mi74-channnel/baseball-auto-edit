import json
import os
import MeCab
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()
tagger = MeCab.Tagger()


def format_time_srt(seconds: float) -> str:
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    ms = int((seconds % 1) * 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def tokenize_positions(text: str) -> list:
    node = tagger.parseToNode(text)
    positions = []
    pos = 0
    while node:
        if node.surface:
            pos += len(node.surface)
            positions.append(pos)
        node = node.next
    return positions


def split_text(text: str, max_chars: int = 28) -> list:
    if len(text) <= 20:
        return [text]

    center = len(text) / 2
    positions = tokenize_positions(text)

    best_pos = -1
    best_score = float("inf")

    for pos in positions[:-1]:
        line1 = text[:pos]
        line2 = text[pos:]

        if len(line1) > max_chars or len(line2) > max_chars:
            continue
        if len(line1) < 8 or len(line2) < 8:
            continue

        distance = abs(pos - center)
        if pos > 0 and text[pos - 1] in "。！？、":
            distance *= 0.9

        if distance < best_score:
            best_score = distance
            best_pos = pos

    if best_pos != -1:
        return [text[:best_pos], text[best_pos:]]

    return [text]


def merge_short_segments(aligned: list, min_chars: int = 25) -> list:
    """
    短い行を隣接行と結合
    ・句点・感嘆符・疑問符で終わる行は結合しない（文の区切りを守る）
    ・結合後が56文字以内の場合のみ結合
    """
    merged = []
    i = 0

    while i < len(aligned):
        item = aligned[i]
        text = item["text"]

        # 文末記号で終わる行は結合しない
        ends_with_period = text[-1] in ["。", "！", "？", "!", "?"]

        if len(text) <= min_chars and not ends_with_period and i + 1 < len(aligned):
            next_item = aligned[i + 1]
            combined = text + next_item["text"]

            if len(combined) <= 56:
                print(f"  [結合] ({len(text)}文字)「{text[:20]}」")
                merged.append({
                    "start": item["start"],
                    "end": next_item["end"],
                    "text": combined,
                    "whisper_text": item.get("whisper_text", ""),
                })
                i += 2
                continue

        merged.append(item)
        i += 1

    return merged


def generate_srt(aligned: list, output_path: str):
    print("短い行を結合中...")
    merged = merge_short_segments(aligned, min_chars=25)
    print(f"結合前: {len(aligned)}件 → 結合後: {len(merged)}件")

    split_lines = []
    for item in merged:
        lines = split_text(item["text"])
        split_lines.append(lines)

    srt = ""
    for i, (item, lines) in enumerate(zip(merged, split_lines)):
        start = format_time_srt(item["start"])
        end = format_time_srt(item["end"])
        subtitle_text = "\n".join(lines[:2])
        srt += f"{i + 1}\n{start} --> {end}\n{subtitle_text}\n\n"

    Path(output_path).write_text(srt, encoding="utf-8")
    print(f"[SRT保存] {output_path} ({len(merged)}件)")
    return split_lines, merged


def generate_ass(merged: list, split_lines: list, output_path: str):
    header = """[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Noto Sans JP,100,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,2,0,2,10,10,80,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

    def format_time_ass(seconds: float) -> str:
        h = int(seconds // 3600)
        m = int((seconds % 3600) // 60)
        s = int(seconds % 60)
        cs = int((seconds % 1) * 100)
        return f"{h}:{m:02d}:{s:02d}.{cs:02d}"

    events = ""
    for item, lines in zip(merged, split_lines):
        start = format_time_ass(item["start"])
        end = format_time_ass(item["end"])
        subtitle_text = r"\N".join(lines[:2])
        events += f"Dialogue: 0,{start},{end},Default,,0,0,0,,{subtitle_text}\n"

    Path(output_path).write_text(header + events, encoding="utf-8")
    print(f"[ASS保存] {output_path} ({len(merged)}件)")


if __name__ == "__main__":
    aligned = json.loads(
        Path("input/full_aligned.json").read_text(encoding="utf-8")
    )

    split_lines, merged = generate_srt(aligned, "input/full.srt")
    generate_ass(merged, split_lines, "input/full.ass")

    print("\n=== 字幕確認（最初の10件）===")
    for item, lines in zip(merged[:10], split_lines[:10]):
        print(f"[{item['start']:.2f}s → {item['end']:.2f}s]")
        for line in lines[:2]:
            print(f"  {line} ({len(line)}文字)")
        print()
