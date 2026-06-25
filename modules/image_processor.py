import cv2
import numpy as np
from PIL import Image
from pathlib import Path


def prepare_image_with_face(src: Path, width: int = 1920, height: int = 1080) -> Path:
    """
    顔検出して顔が中央に来るようにトリミング
    顔が検出できない場合は中央トリミング
    """
    out_path = src.parent / f"{src.stem}_prepared.jpg"

    # OpenCVで顔検出
    img_cv = cv2.imread(str(src))
    gray = cv2.cvtColor(img_cv, cv2.COLOR_BGR2GRAY)

    # 顔検出器（Haar Cascade）
    face_cascade = cv2.CascadeClassifier(
        cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
    )
    faces = face_cascade.detectMultiScale(
        gray, scaleFactor=1.1, minNeighbors=5, minSize=(30, 30)
    )

    img = Image.open(src).convert("RGB")
    img_w, img_h = img.size

    if len(faces) > 0:
        # 最大の顔を選択
        faces = sorted(faces, key=lambda f: f[2] * f[3], reverse=True)
        fx, fy, fw, fh = faces[0]
        face_cx = fx + fw // 2
        face_cy = fy + fh // 2
        print(f"  顔検出: ({face_cx}, {face_cy}) サイズ:{fw}x{fh}")

        # 顔を中央に配置してトリミング
        ratio = max(width / img_w, height / img_h)
        new_w = int(img_w * ratio)
        new_h = int(img_h * ratio)
        img_resized = img.resize((new_w, new_h), Image.LANCZOS)

        # リサイズ後の顔の中心座標
        face_cx_r = int(face_cx * ratio)
        face_cy_r = int(face_cy * ratio)

        # トリミング範囲（顔を中央に）
        left = max(0, face_cx_r - width // 2)
        top = max(0, face_cy_r - height // 2)

        # はみ出し補正
        if left + width > new_w:
            left = new_w - width
        if top + height > new_h:
            top = new_h - height

        left = max(0, left)
        top = max(0, top)

        img_cropped = img_resized.crop((left, top, left + width, top + height))

    else:
        print(f"  顔未検出 → 中央トリミング")
        # 顔が検出できない場合は中央トリミング
        ratio = max(width / img_w, height / img_h)
        new_w = int(img_w * ratio)
        new_h = int(img_h * ratio)
        img_resized = img.resize((new_w, new_h), Image.LANCZOS)
        offset_x = (new_w - width) // 2
        offset_y = (new_h - height) // 2
        img_cropped = img_resized.crop(
            (offset_x, offset_y, offset_x + width, offset_y + height)
        )

    img_cropped.save(out_path, "JPEG", quality=95)
    return out_path


if __name__ == "__main__":
    # テスト
    from pathlib import Path

    test_images = [
        Path("assets/players/大谷翔平/笑顔_2.jpg"),
        Path("assets/cache/レンジャーズ.jpg"),
        Path("assets/players/デーブ・ロバーツ/その他_1.jpg"),
    ]

    for img_path in test_images:
        if img_path.exists():
            print(f"\n処理中: {img_path.name}")
            result = prepare_image_with_face(img_path)
            print(f"保存: {result}")
