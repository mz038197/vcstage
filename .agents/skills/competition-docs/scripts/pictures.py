"""用 Pillow 處理圖片：讀圖、排成 A3 作品圖片、存成夠小的 JPEG。"""

import io
from pathlib import Path
from typing import BinaryIO

from PIL import Image, ImageMath, ImageOps

MOCK_MARK = Path(__file__).parent.parent / "assets/mock-mark.png"
A3_PORTRAIT = (3508, 4961)  # 300dpi
DPI = (300, 300)
# 從高品質開始，檔案太大就用下一個。最後一個是最低品質。
QUALITIES = (92, 85, 78, 70, 60, 50)
# 圖片的比例和 A3 差很少時，直接放滿整張，不留邊。
FULL_BLEED_TOLERANCE = 0.02
MARGIN = 180


def open_flat(source: Path | BinaryIO) -> Image.Image:
    """轉正、透明的地方變白色，也去掉照片裡的作者和位置資訊。"""
    with Image.open(source) as opened:
        image = ImageOps.exif_transpose(opened)
        if image.mode.startswith("I;16"):
            image = _to_8_bits(image)
        image = image.convert("RGBA")
    flat = Image.new("RGB", image.size, "white")
    flat.paste(image, mask=image.getchannel("A"))
    return flat


def _to_8_bits(image: Image.Image) -> Image.Image:
    """16 位元的灰階變成 8 位元。Pillow 直接轉換時，256 以上都會變成白色。"""
    # 透明的那一個灰色也是 16 位元的值，所以要在縮小以前找。
    clear = image.info.pop("transparency", None)
    wide = image.convert("I")
    grey = wide.point(lambda value: value * (1 / 256)).convert("L")
    if clear is not None:
        mask = ImageMath.lambda_eval(
            lambda args: args["convert"]((args["wide"] == clear) * 255, "L"), wide=wide
        )
        grey.paste(255, mask=mask)
    return grey


def make_a3(source: Path, is_mock: bool, background: str) -> Image.Image:
    """整張圖片放進 A3，不裁切。橫的圖片用橫式，直的用直式。"""
    image = open_flat(source)
    size = A3_PORTRAIT if image.height >= image.width else A3_PORTRAIT[::-1]
    ratio = (image.width / image.height) / (size[0] / size[1])
    if abs(ratio - 1) <= FULL_BLEED_TOLERANCE:
        page = image.resize(size, Image.Resampling.LANCZOS)
    else:
        page = Image.new("RGB", size, background)
        space = (size[0] - 2 * MARGIN, size[1] - 2 * MARGIN)
        scale = min(space[0] / image.width, space[1] / image.height)
        # 很細長的圖片縮小以後，短邊至少要有 1 像素。
        fitted = image.resize(
            (max(1, round(image.width * scale)), max(1, round(image.height * scale))),
            Image.Resampling.LANCZOS,
        )
        page.paste(
            fitted, ((size[0] - fitted.width) // 2, (size[1] - fitted.height) // 2)
        )
    if is_mock:
        with Image.open(MOCK_MARK) as mark:
            page.paste(mark.convert("RGB"), (size[0] - mark.width - 90, 90))
    return page


def to_jpeg(image: Image.Image, max_bytes: int) -> bytes:
    """存成小於 max_bytes 的 JPEG。最低品質還是太大時，回傳最低品質的檔案。"""
    content = b""
    for quality in QUALITIES:
        buffer = io.BytesIO()
        image.save(buffer, "JPEG", quality=quality, dpi=DPI)
        content = buffer.getvalue()
        if len(content) < max_bytes:
            break
    return content
