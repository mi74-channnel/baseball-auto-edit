import json
import os
import anthropic
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()
client = anthropic.Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))


def load_script(txt_path: str) -> list:
    text = Path(txt_path).read_text(encoding="utf-8")
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    return lines


def split_long_line(text: str) -> list:
    """30文字超の行を2分割"""
    if len(text) <= 30:
        return [text]

    response = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=150,
        messages=[
            {
                "role": "user",
                "content": f"次の文を自然な区切りで2つに分割し、「前半|後半」の形式だけで返してください。説明不要。句読点の直後で分割優先。単語の途中で切らない。\n\n{text}"
            }
        ]
    )

    result = response.content[0].text.strip()

    # 余計なテキストが含まれている場合、最初の「|」を含む行だけ取得
    for line in result.splitlines():
        if "|" in line:
            parts = line.split("|", 1)
            p1 = parts[0].strip().replace("「", "").replace("」", "")
            p2 = parts[1].strip().replace("「", "").replace("」", "")
            if p1 and p2:
                return [p1, p2]

    # 見つからない場合は句読点で分割を試みる
    for punct in ["、", "。", "が", "て"]:
        idx = text.find(punct, len(text) // 3)
        if idx != -1 and idx < len(text) * 2 // 3:
            return [text[:idx+1], text[idx+1:]]

    # 最終手段：中央分割
    mid = len(text) // 2
    return [text[:mid], text[mid:]]


def preprocess_script(lines: list) -> list:
    """台本の長い行を事前に分割"""
    processed = []
    for line in lines:
        if len(line) > 30:
            print(f"  [分割] ({len(line)}文字) {line[:25]}...")
            parts = split_long_line(line)
            for p in parts:
                print(f"    → {p}")
            processed.extend(parts)
        else:
            processed.append(line)
    return processed


def merge_segments_to_script(segments: list, script_lines: list) -> list:
    aligned = []
    seg_idx = 0

    for line in script_lines:
        if seg_idx >= len(segments):
            break

        matched_segs = []
        accumulated_text = ""
        start_time = segments[seg_idx]["start"]

        while seg_idx < len(segments):
            seg = segments[seg_idx]
            accumulated_text += seg["text"].strip()
            matched_segs.append(seg)
            seg_idx += 1

            if len(accumulated_text) >= len(line) * 0.8:
                break

        end_time = matched_segs[-1]["end"]
        aligned.append({
            "start": start_time,
            "end":   end_time,
            "text":  line,
            "whisper_text": accumulated_text,
        })

    return aligned


def save_aligned(aligned: list, output_path: str):
    Path(output_path).write_text(
        json.dumps(aligned, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )
    print(f"[保存] {output_path}")


if __name__ == "__main__":
    import sys

    segments_json = "input/full_segments.json"
    script_txt = sys.argv[1] if len(sys.argv) > 1 else "input/script.txt"

    segments = json.loads(Path(segments_json).read_text(encoding="utf-8"))
    script_lines = load_script(script_txt)

    print(f"台本行数（分割前）: {len(script_lines)}")
    print("長い行を分割中...")
    script_lines = preprocess_script(script_lines)
    print(f"\n台本行数（分割後）: {len(script_lines)}")

    aligned = merge_segments_to_script(segments, script_lines)
    save_aligned(aligned, "input/full_aligned.json")

    # 長い行が残っていないか確認
    long_lines = [(i, item) for i, item in enumerate(aligned) if len(item["text"]) > 30]
    if long_lines:
        print(f"\n⚠️ まだ長い行が {len(long_lines)} 件あります:")
        for i, item in long_lines:
            print(f"  [{i}] {len(item['text'])}文字: {item['text']}")
    else:
        print("\n✅ 全行30文字以内に収まりました！")
