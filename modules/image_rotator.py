from pathlib import Path


class ImageRotator:
    """
    画像ローテーション管理
    - 同じ画像は最大1クリップまで連続使用可
    - 画像が3枚以上: 交互切り替えNG（1→2→1→2はNG）
    - 画像が2枚以下: 交互切り替えOK（例外）
    """

    def __init__(self):
        self.consecutive: dict = {}  # name: int（連続使用回数）
        self.current: dict = {}      # name: img_str（現在の画像）
        self.queue: dict = {}        # name: [img_str, ...]（使用順キュー）

    def pick(self, name: str, images: list) -> Path:
        if not images:
            return None
        if len(images) == 1:
            return images[0]

        consecutive = self.consecutive.get(name, 0)
        current = self.current.get(name)

        # 現在の画像をまだ3回使っていなければ継続
        if current and consecutive > 0 and consecutive < 1:
            self.consecutive[name] = consecutive + 1
            return Path(current)

        # 次の画像を選ぶ
        images_str = [str(img) for img in images]

        if len(images) <= 2:
            # 画像が2枚以下: 交互切り替えOK
            # 現在の画像以外を選ぶだけ
            next_imgs = [img for img in images if str(img) != current]
            if not next_imgs:
                next_imgs = images
            selected = next_imgs[0]

        else:
            # 画像が3枚以上: キュー方式でローテーション
            queue = self.queue.get(name, [])

            # キューが空またはリセットが必要な場合
            if not queue:
                # 現在の画像以外を順番にキューに追加
                new_queue = [str(img) for img in images if str(img) != current]
                self.queue[name] = new_queue
                queue = new_queue

            # キューの先頭から選ぶ
            next_str = queue.pop(0)
            self.queue[name] = queue
            selected = Path(next_str)

        selected_str = str(selected)
        self.current[name] = selected_str
        self.consecutive[name] = 1
        return selected


if __name__ == "__main__":
    print("=== 5枚テスト ===")
    rotator = ImageRotator()
    images = [Path(f"img_{i}.jpg") for i in range(5)]
    for i in range(20):
        s = rotator.pick("選手", images)
        print(f"クリップ{i+1:2d}: {s}")

    print("\n=== 3枚テスト ===")
    rotator2 = ImageRotator()
    images2 = [Path(f"img_{i}.jpg") for i in range(3)]
    for i in range(12):
        s = rotator2.pick("選手", images2)
        print(f"クリップ{i+1:2d}: {s}")

    print("\n=== 2枚テスト（例外: 交互OK）===")
    rotator3 = ImageRotator()
    images3 = [Path(f"img_{i}.jpg") for i in range(2)]
    for i in range(10):
        s = rotator3.pick("選手", images3)
        print(f"クリップ{i+1:2d}: {s}")
