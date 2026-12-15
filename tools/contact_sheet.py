"""글 하나의 이미지 PNG를 한 장으로 이어 붙인다(관문 I의 눈으로 보는 확인용).

오케스트레이터가 PNG를 3~5장 따로 열지 않고 이 한 장만 열어 글자 잘림·빈 여백을 본다.
수치·규격 검사는 check_images.py가 하므로 여기서는 보기 좋게 줄이기만 한다.

    python tools/contact_sheet.py "output/.../images" [--out sheet.jpg] [--height 900]

images/ 안의 PNG(thumbnail 먼저, 그다음 body-N 순서)를 가로로 나란히 놓고 JPEG로 저장한다.
기본 저장 위치는 images/_sheet.jpg다(업로드 대상이 아니다).
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from PIL import Image

DEFAULT_HEIGHT = 900
GAP = 16
BACKGROUND = (255, 255, 255)
SHEET_NAME = "_sheet.jpg"


def _order(path: Path) -> tuple[int, int, str]:
    name = path.stem
    if name.startswith("thumbnail"):
        return (0, 0, name)
    match = re.search(r"(\d+)", name)
    return (1, int(match.group(1)) if match else 0, name)


def image_paths(folder: Path) -> list[Path]:
    return sorted((p for p in folder.glob("*.png")), key=_order)


def build_sheet(paths: list[Path], height: int = DEFAULT_HEIGHT) -> Image.Image:
    """같은 높이로 줄인 이미지를 가로로 이어 붙인 새 이미지를 돌려준다."""
    if not paths:
        raise ValueError("PNG가 없다")
    tiles = []
    for path in paths:
        with Image.open(path) as src:
            rgb = src.convert("RGB")
            width = max(1, round(rgb.width * height / rgb.height))
            tiles.append(rgb.resize((width, height), Image.LANCZOS))
    total = sum(t.width for t in tiles) + GAP * (len(tiles) - 1)
    sheet = Image.new("RGB", (total, height), BACKGROUND)
    x = 0
    for tile in tiles:
        sheet.paste(tile, (x, 0))
        x += tile.width + GAP
    return sheet


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("images_dir")
    parser.add_argument("--out")
    parser.add_argument("--height", type=int, default=DEFAULT_HEIGHT)
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    folder = Path(args.images_dir)
    paths = image_paths(folder)
    if not paths:
        print(f"PNG가 없다: {folder}")
        return 1
    out = Path(args.out) if args.out else folder / SHEET_NAME
    build_sheet(paths, args.height).save(out, "JPEG", quality=82)
    print(f"{out} ({len(paths)}장: {', '.join(p.name for p in paths)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
