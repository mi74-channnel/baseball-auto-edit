import whisper
import json
from pathlib import Path


def transcribe(mp3_path: str, model_size: str = "large-v3") -> list:
    print(f"[Whisper] モデル読み込み中: {model_size}")
    model = whisper.load_model(model_size)

    print(f"[Whisper] 文字起こし開始: {mp3_path}")
    result = model.transcribe(
        mp3_path,
        language="ja",
        verbose=False,
        word_timestamps=True,
    )

    segments = []
    for seg in result["segments"]:
        segments.append({
            "start": round(seg["start"], 2),
            "end":   round(seg["end"],   2),
            "text":  seg["text"].strip(),
        })

    print(f"[Whisper] 完了: {len(segments)} セグメント取得")
    return segments


def save_segments(segments: list, output_path: str):
    Path(output_path).write_text(
        json.dumps(segments, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )
    print(f"[保存] {output_path}")


def load_segments(json_path: str) -> list:
    return json.loads(Path(json_path).read_text(encoding="utf-8"))


def print_segments(segments: list):
    for seg in segments:
        start = f"{seg['start']:6.2f}s"
        end   = f"{seg['end']:6.2f}s"
        print(f"[{start} → {end}] {seg['text']}")


if __name__ == "__main__":
    import sys

    mp3_file = sys.argv[1] if len(sys.argv) > 1 else "input/test.mp3"

    segments = transcribe(mp3_file, model_size="large-v3")

    print("\n=== 文字起こし結果 ===")
    print_segments(segments)

    out = mp3_file.replace(".mp3", "_segments.json")
    save_segments(segments, out)
