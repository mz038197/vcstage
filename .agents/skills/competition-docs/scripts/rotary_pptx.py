"""主辦的扶輪盃 pptx：找到它、確認版本、填內容，再安全地存回同一個檔案。

學生會在同一個檔案填組別、學校和組員，所以這裡只動小程式自己加的圖形。
訊息不印出 pptx 裡的文字，也不印出它的檔名，因為檔名可能有學校或組別。
"""

import base64
import hashlib
import io
import re
import sys
import zipfile
from collections import Counter
from collections.abc import Iterator
from copy import deepcopy
from pathlib import Path

from lxml import etree
from markup import BOLD, Block
from picture_files import Picture
from pictures import MOCK_MARK, open_flat, to_jpeg
from PIL import Image, ImageOps
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.exc import PythonPptxError
from pptx.oxml.ns import qn
from pptx.shapes.base import BaseShape
from pptx.slide import Slide
from pptx.text.text import _Paragraph
from pptx.util import Cm, Pt
from rotary_layout import (
    CM_PER_PT,
    LIST_INDENT,
    PAGE,
    SECTIONS,
    STUDENT_LABELS,
    TOLERANCE,
    Item,
    PictureItem,
    Rect,
    TextItem,
)
from workspace import FOLDER_NAME, Stop, Workspace

DRAFT = "草稿_"
# 副檔名也是 .pptx，中途停下來時才不會進 git。
TEMPORARY = "小程式暫存.pptx"
# 小程式加的圖形都用這個開頭，後面是名稱和內容的指紋。
OURS = "比賽文件小程式："

FONT = "Microsoft JhengHei"
COLOR = RGBColor(0x1A, 0x12, 0x40)
# 主辦的格子裡有淡色的插圖，所以圖片說明的下面墊一層白色。
CAPTION_BACKGROUND = "80000"
# 圖片的像素：A1 海報用 150～300dpi。
PIXELS_PER_CM = (60, 118)
PICTURE_BYTES = 3_000_000
MARK_WIDTH = 5.0  # 公分
MARK_SHARE = 0.6  # 「示意圖」最多佔圖片寬和高的多少
PAGE_TOLERANCE = 0.3
# 圖片的記號：縮成這麼小的顏色。PowerPoint 存檔時可能重新壓縮圖片，所以容許小的差別。
MARK_SIZE = (12, 12)
MARK_TOLERANCE = 12  # 0～255，縮到三分之一再壓縮時，最多差 12
# PowerPoint 用它包住舊版看不懂的圖形，例如有方程式的文字方塊。python-pptx 會跳過它。
WRAPPER = (
    "{http://schemas.openxmlformats.org/markup-compatibility/2006}AlternateContent"
)
GROUP_SETTINGS = {qn("p:nvGrpSpPr"), qn("p:grpSpPr"), qn("p:extLst")}


class RotaryFile:
    """「比賽文件」裡的那一個 pptx，已經確認是認得的版本。"""

    def __init__(self, workspace: Workspace) -> None:
        self.path = _find(workspace.root)
        self._original = self.path.read_bytes()
        try:
            self._presentation = Presentation(io.BytesIO(self._original))
            reason = _version_problem(self._presentation)
        except (
            PythonPptxError,
            zipfile.BadZipFile,
            etree.LxmlError,
            KeyError,
            ValueError,
            AttributeError,
        ):
            raise Stop(
                "打不開「比賽文件」裡的 pptx，檔案可能壞了，或不是 PowerPoint 的檔案。\n"
                "沒有改任何檔案。請用 PowerPoint 打開看看；打不開就向老師再拿一次。"
            ) from None
        if reason:
            raise Stop(
                f"「{FOLDER_NAME}」裡的 pptx 和小程式認得的版本不一樣：{reason}\n"
                "沒有改任何檔案。如果移動或改過主辦的標題和格子，先在 PowerPoint 改回來。"
                "沒有改過就向老師拿正確的版本。"
            )
        self._slide = self._presentation.slides[0]
        self._stop_if_changed()

    def fill(self, items: list[Item]) -> None:
        """換掉小程式上次加的圖形，留在原本的那一層。其他的圖形都不動。"""
        old = {_own_name(shape.name)[0]: shape._element for shape in self._ours()}
        last = None
        for element in old.values():
            self._take_out_of_groups(element)
            last = element
        added = []
        for item in items:
            if isinstance(item, PictureItem):
                element = self._add_picture(item)._element
            else:
                element = self._add_text(item)._element
            added.append((element, item.rect))
            if item.name in old:
                old[item.name].addprevious(element)
            elif last is not None:
                last.addnext(element)
                last = element
        for element in old.values():
            element.getparent().remove(element)
        self._drop_pictures(list(old.values()))
        self._raise_hidden(added)

    def save(self, is_draft: bool) -> None:
        """存回同一個檔案。草稿的檔名前面有「草稿_」。失敗時檔案和檔名都不變。"""
        folder = self.path.parent
        target = folder / ((DRAFT if is_draft else "") + _base_name(self.path))
        temporary = folder / TEMPORARY
        lock = folder / f"~${self.path.name}"
        try:
            # Mac 的 PowerPoint 不鎖檔案，只留下「~$」開頭的檔案。
            if sys.platform != "win32" and lock.exists():
                raise PermissionError
            self._presentation.save(temporary)
            if _version_problem(Presentation(temporary)):
                raise Stop("產生的 pptx 不對，所以沒有改你的檔案。請告訴老師。")
            if self.path.read_bytes() != self._original:
                raise Stop(
                    "產生的時候，pptx 剛好被存過。沒有改任何檔案。\n"
                    "請先關掉 PowerPoint，再執行一次。"
                )
            if target != self.path:
                self.path.rename(target)
            try:
                temporary.replace(target)
            except OSError:
                if target != self.path:
                    target.rename(self.path)
                raise
        except PermissionError:
            raise Stop(
                "不能寫入 pptx，因為 PowerPoint 或其他程式正在使用它。沒有改任何檔案。\n"
                "請先存檔並關掉 PowerPoint，再執行一次。"
                "還是不行時，看檔案是不是設成「唯讀」。"
            ) from None
        finally:
            temporary.unlink(missing_ok=True)

    def _ours(self) -> list[BaseShape]:
        """小程式加的圖形，從最下面到最上面。"""
        return [shape for shape, _ in _walk(self._slide.shapes) if _is_ours(shape)]

    def _wrapped_names(self) -> list[str]:
        """小程式的圖形裡，被 PowerPoint 用相容格式包起來的。包起來就是學生改過。"""
        found = []
        for wrapper in self._slide.shapes._spTree.iter(WRAPPER):
            # 同一個圖形在裡面有兩份：新格式一份，給舊版看的一份。
            names = {node.get("name", "") for node in wrapper.iter(qn("p:cNvPr"))}
            found += sorted(
                {_own_name(name)[0] for name in names if name.startswith(OURS)}
            )
        return found

    def _stop_if_changed(self) -> None:
        """學生改過小程式加的圖形時停下來，因為重新產生會蓋掉。"""
        ours = self._ours()
        wrapped = self._wrapped_names()
        count = Counter([*(_own_name(shape.name)[0] for shape in ours), *wrapped])
        if copies := [name for name, number in count.items() if number > 1]:
            raise Stop(
                f"小程式加的圖形有在 PowerPoint 裡做的複本：{'、'.join(copies)}。\n"
                "沒有改任何檔案，因為不知道要留下哪一個。\n"
                "請在 PowerPoint 刪掉不要的那一個、存檔、關掉，再執行一次。\n"
                "要加自己的字時，請用新的文字方塊，不要用複本。"
            )
        texts, pictures = wrapped, []
        for shape in ours:
            name, mark = _own_name(shape.name)
            if shape._element.tag == qn("p:pic"):
                if _is_picture_changed(shape, mark):
                    pictures.append(name)
            elif not shape.has_text_frame or mark != _fingerprint(
                shape.text_frame.text
            ):
                texts.append(name)
        if texts:
            raise Stop(
                f"小程式填的文字在 PowerPoint 裡改過：{'、'.join(texts)}。\n"
                "沒有改任何檔案，因為重新產生會蓋掉改過的字。\n"
                f"要留下改過的字：先寫進「{FOLDER_NAME}/扶輪盃」裡的檔案，再請學生確認。\n"
                "然後在 PowerPoint 刪掉那個文字方塊、存檔、關掉，再執行一次。"
            )
        if pictures:
            raise Stop(
                f"小程式放的圖片在 PowerPoint 裡換過或裁切過：{'、'.join(pictures)}。\n"
                "沒有改任何檔案，因為重新產生會蓋掉新的圖片。\n"
                f"要留下新的圖片：先把圖片檔放進「{FOLDER_NAME}/圖片」，"
                "再改「圖片說明.md」並請學生確認。\n"
                "然後在 PowerPoint 刪掉那張圖片、存檔、關掉，再執行一次。"
            )

    def _take_out_of_groups(self, element: etree._Element) -> None:
        """把小程式的圖形移到群組外面，每個圖形的層次都不變。

        群組裡上面和下面都有別的圖形時，群組會分成兩個。
        """
        shapes = self._slide.shapes
        while (group := element.getparent()) is not shapes._spTree:
            inside = _members(group)
            place = inside.index(element)
            below, above = inside[:place], inside[place + 1 :]
            if below:
                group.addnext(element)
            else:
                group.addprevious(element)
            if below and above:
                element.addnext(self._split_group(group, above))
            elif not (below or above):
                group.getparent().remove(group)

    def _split_group(
        self, group: etree._Element, above: list[etree._Element]
    ) -> etree._Element:
        """把群組上面的那些圖形移到另一個一樣的群組。圖形的位置不變。"""
        upper = deepcopy(group)
        for copied in _members(upper):
            upper.remove(copied)
        # 移動原本的圖形，因為裡面可能還有小程式的圖形。
        for original in reversed(above):
            upper.find(qn("p:grpSpPr")).addnext(original)
        upper.find(f"{qn('p:nvGrpSpPr')}/{qn('p:cNvPr')}").set(
            "id", str(self._slide.shapes._next_shape_id)
        )
        return upper

    def _split_above(self, element: etree._Element) -> etree._Element:
        """讓 element 是群組裡最上面的圖形，回傳最外面的群組。"""
        while (group := element.getparent()) is not self._slide.shapes._spTree:
            inside = _members(group)
            if above := inside[inside.index(element) + 1 :]:
                group.addnext(self._split_group(group, above))
            element = group
        return element

    def _raise_hidden(self, added: list[tuple[etree._Element, Rect]]) -> None:
        """被主辦的圖形蓋住的，移到蓋住它的主辦圖形上面，一層也不多。

        沒有被蓋住的不移動，學生疊在上面的圖形才不會被蓋住。
        學生的圖形和主辦的在同一個群組時，群組分成兩個，小程式的圖形放在中間。
        """
        tree = self._slide.shapes._spTree
        organizer = [
            (shape._element, rect) for shape, rect in _find_organizer(self._slide)[0]
        ]
        placed: dict[etree._Element, etree._Element] = {}
        for element, place in sorted(added, key=lambda pair: tree.index(pair[0])):
            layer = {node: number for number, node in enumerate(tree.iter())}
            covering = [
                node
                for node, rect in organizer
                if layer[node] > layer[element] and _overlap(rect, place)
            ]
            if covering:
                top = max(covering, key=layer.__getitem__)
                below = placed[top] if top in placed else self._split_above(top)
                below.addnext(element)
                placed[top] = element

    def _drop_pictures(self, removed: list[etree._Element]) -> None:
        """拿掉沒有用到的圖片檔，不然每次產生時檔案都會變大。"""
        still_used = _relationships(self._slide._element)
        for element in removed:
            for relationship in _relationships(element) - still_used:
                if relationship in self._slide.part.rels:
                    self._slide.part.rels.pop(relationship)

    def _add_text(self, item: TextItem) -> BaseShape:
        box = self._slide.shapes.add_textbox(*_emu(item.rect))
        frame = box.text_frame
        frame.word_wrap = True
        frame.margin_left = frame.margin_right = 0
        frame.margin_top = frame.margin_bottom = 0
        frame.vertical_anchor = MSO_ANCHOR.MIDDLE if item.is_middle else MSO_ANCHOR.TOP
        if item.is_centered:
            box.fill.solid()
            box.fill.fore_color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
            white = box._element.spPr.find(f".//{qn('a:srgbClr')}")
            etree.SubElement(white, qn("a:alpha")).set("val", CAPTION_BACKGROUND)
        for number, block in enumerate(item.blocks):
            paragraph = frame.add_paragraph() if number else frame.paragraphs[0]
            _write_block(paragraph, block, item, number == len(item.blocks) - 1)
        box.name = f"{OURS}{item.name} {_fingerprint(frame.text)}"
        return box

    def _add_picture(self, item: PictureItem) -> BaseShape:
        content = _picture_content(item.picture, item.rect)
        shape = self._slide.shapes.add_picture(io.BytesIO(content), *_emu(item.rect))
        mark = base64.b64encode(_picture_mark(content)).decode()
        shape.name = f"{OURS}{item.name} {mark}"
        shape._element.nvPicPr.cNvPr.set("descr", item.picture.caption)
        return shape


def _find(folder: Path) -> Path:
    found = sorted(
        path
        for path in folder.iterdir()
        if path.suffix.lower() == ".pptx"
        and not path.name.startswith("~$")
        and path.name != TEMPORARY
        and path.is_file()
    )
    if not found:
        raise Stop(
            f"「{FOLDER_NAME}」裡沒有扶輪盃的 pptx。\n"
            f"請向老師拿，再直接放進「{FOLDER_NAME}」，不要放進裡面的資料夾。"
        )
    if len(found) > 1:
        raise Stop(
            f"「{FOLDER_NAME}」裡有 {len(found)} 個 pptx，不知道要填哪一個。\n"
            f"小程式填過的草稿，檔名的開頭是「{DRAFT}」。\n"
            "沒有改任何檔案。只留下填了組別、學校和組員的那一個，"
            "其他的移到別的資料夾，再執行一次。"
        )
    return found[0]


def _base_name(path: Path) -> str:
    name = path.name
    while name.startswith(DRAFT):
        name = name.removeprefix(DRAFT)
    return name


def _is_ours(shape: BaseShape) -> bool:
    return shape.name.startswith(OURS)


def _own_name(full_name: str) -> tuple[str, str]:
    """小程式的圖形的名稱，和內容的記號。"""
    name, _, mark = full_name.removeprefix(OURS).partition(" ")
    return name, mark


def _members(group: etree._Element) -> list[etree._Element]:
    """群組裡的圖形，從最下面到最上面。"""
    return [child for child in group if child.tag not in GROUP_SETTINGS]


def _overlap(a: Rect, b: Rect) -> bool:
    return (
        a.left < b.left + b.width
        and b.left < a.left + a.width
        and a.top < b.bottom
        and b.top < a.bottom
    )


def _picture_mark(content: bytes) -> bytes:
    image = open_flat(io.BytesIO(content))
    return image.resize(MARK_SIZE, Image.Resampling.BOX).tobytes()


def _is_picture_changed(shape: BaseShape, mark: str) -> bool:
    """看得到的圖片和加的時候不一樣。讀不出來時也算，才不會弄丟學生的圖片。"""
    if any((shape.crop_left, shape.crop_top, shape.crop_right, shape.crop_bottom)):
        return True
    try:
        old = base64.b64decode(mark)
        new = _picture_mark(shape.image.blob)
    except (
        OSError,
        ValueError,
        KeyError,
        AttributeError,  # python-pptx 不認得的圖片格式，例如 WebP
        Image.DecompressionBombError,
    ):
        return True
    return len(old) != len(new) or any(
        abs(a - b) > MARK_TOLERANCE for a, b in zip(old, new)
    )


def _fingerprint(text: str) -> str:
    """不算空白，因為 PowerPoint 存檔時會改換行的寫法。"""
    return hashlib.sha256(re.sub(r"\s", "", text).encode()).hexdigest()[:10]


def _relationships(element: etree._Element) -> set[str]:
    start = f"{{{element.nsmap['r']}}}" if "r" in element.nsmap else None
    return {
        value
        for node in element.iter()
        for name, value in node.attrib.items()
        if start and name.startswith(start)
    }


def _walk(
    shapes: object,
    scale: tuple[float, float] = (1, 1),
    start: tuple[float, float] = (0, 0),
) -> Iterator[tuple[BaseShape, Rect]]:
    """每一個圖形和它在頁面上的位置，也包含群組裡面的。學生可以取消群組。"""
    for shape in shapes:
        if shape.left is None or shape.width is None:
            continue
        left = start[0] + shape.left * scale[0]
        top = start[1] + shape.top * scale[1]
        width, height = shape.width * scale[0], shape.height * scale[1]
        yield shape, Rect(*(value / Cm(1) for value in (left, top, width, height)))
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            inside = shape._element.grpSpPr.xfrm
            if inside is None or not (inside.chExt.cx and inside.chExt.cy):
                continue
            inner = (width / inside.chExt.cx, height / inside.chExt.cy)
            corner = (
                left - inside.chOff.x * inner[0],
                top - inside.chOff.y * inner[1],
            )
            yield from _walk(shape.shapes, inner, corner)


def _version_problem(presentation: object) -> str:
    """只看主辦的版面，所以學生填過、PowerPoint 存過的檔案也認得。"""
    size = (presentation.slide_width / Cm(1), presentation.slide_height / Cm(1))
    if any(abs(a - b) > PAGE_TOLERANCE for a, b in zip(size, PAGE)):
        return (
            f"頁面是 {size[0]:.1f} × {size[1]:.1f} 公分，"
            f"要是 {PAGE[0]:.1f} × {PAGE[1]:.1f} 公分。"
        )
    if len(presentation.slides) != 1:
        return f"有 {len(presentation.slides)} 頁，要剛好 1 頁。"
    missing = _find_organizer(presentation.slides[0])[1]
    return f"原本的位置找不到{'、'.join(missing)}。" if missing else ""


def _find_organizer(slide: Slide) -> tuple[list[tuple[BaseShape, Rect]], list[str]]:
    """主辦的標題、編號和格子，也回傳找不到的。看位置和文字，不看圖形的名稱。"""
    shapes = [pair for pair in _walk(slide.shapes) if not _is_ours(pair[0])]
    found = []
    missing = []

    def look_for(what: str, matches: Iterator[tuple[BaseShape, Rect]]) -> None:
        # 學生的圖形可能和格子一樣大。主辦的格子是手繪多邊形，都一樣時選最下面的。
        ordered = sorted(
            matches, key=lambda pair: pair[0].shape_type != MSO_SHAPE_TYPE.FREEFORM
        )
        if ordered:
            found.append(ordered[0])
        else:
            missing.append(what)

    def labels(text: str, expected: Rect) -> Iterator[tuple[BaseShape, Rect]]:
        return (
            (shape, rect)
            for shape, rect in shapes
            if shape.has_text_frame
            and re.sub(r"\s", "", shape.text_frame.text) == text
            and _is_near(rect.center, expected.center)
        )

    def boxes(box: Rect) -> Iterator[tuple[BaseShape, Rect]]:
        return (
            (shape, rect)
            for shape, rect in shapes
            # 不看群組。學生的群組，或以前分出來的群組，可能和格子一樣大。
            if shape.shape_type != MSO_SHAPE_TYPE.GROUP
            and _is_near((rect.left, rect.top), (box.left, box.top))
            and _is_near((rect.width, rect.height), (box.width, box.height))
        )

    for name, expected in STUDENT_LABELS.items():
        look_for(f"標題「{name}」", labels(name, expected))
    for name, section in SECTIONS.items():
        look_for(f"標題「{name}」", labels(name, section.heading))
        look_for(f"編號「{section.number}」", labels(section.number, section.circle))
        look_for(f"「{name}」的格子", boxes(section.box))
    return found, missing


def _is_near(point: tuple[float, float], expected: tuple[float, float]) -> bool:
    return all(abs(a - b) <= TOLERANCE for a, b in zip(point, expected))


def _emu(rect: Rect) -> tuple[Cm, Cm, Cm, Cm]:
    return Cm(rect.left), Cm(rect.top), Cm(rect.width), Cm(rect.height)


def _write_block(
    paragraph: _Paragraph, block: Block, item: TextItem, is_last: bool
) -> None:
    # 每一行的高度固定，才和 rotary_layout 算的一樣。
    paragraph.line_spacing = Pt(item.line_height)
    paragraph.space_before = Pt(0)
    paragraph.space_after = Pt(0 if is_last else round(item.gap / CM_PER_PT, 1))
    paragraph.alignment = PP_ALIGN.CENTER if item.is_centered else PP_ALIGN.LEFT
    properties = paragraph._p.get_or_add_pPr()
    if block.kind in ("bullet", "number"):
        indent = Pt(LIST_INDENT * item.size)
        properties.set("marL", str(indent))
        properties.set("indent", str(-indent))
        if block.kind == "number":
            bullet = etree.SubElement(properties, qn("a:buAutoNum"))
            bullet.set("type", "arabicPeriod")
            bullet.set("startAt", str(max(1, block.number)))
        else:
            etree.SubElement(properties, qn("a:buChar")).set("char", "•")
    else:
        properties.set("marL", "0")
        properties.set("indent", "0")
        etree.SubElement(properties, qn("a:buNone"))
    is_bold = item.is_bold or block.kind == "heading"
    for number, line in enumerate(block.text.splitlines()):
        if number:
            paragraph.add_line_break()
        # split 的奇數項是「**」裡面的字。
        for part, text in enumerate(BOLD.split(line)):
            if text:
                _write_run(paragraph, text, item.size, is_bold or part % 2 == 1)


def _write_run(paragraph: _Paragraph, text: str, size: int, is_bold: bool) -> None:
    run = paragraph.add_run()
    run.text = text
    font = run.font
    font.size, font.bold, font.name = Pt(size), is_bold, FONT
    font.color.rgb = COLOR
    properties = run._r.get_or_add_rPr()
    properties.set("lang", "zh-TW")
    etree.SubElement(properties, qn("a:ea")).set("typeface", FONT)


def _picture_content(picture: Picture, rect: Rect) -> bytes:
    """照海報上的大小做一張 JPEG：不裁切，太細長的補白邊，示意圖加上標記。"""
    image = open_flat(picture.path)
    low, high = PIXELS_PER_CM
    pixels = min(max(image.width / rect.width, low), high)
    size = (round(rect.width * pixels), round(rect.height * pixels))
    page = ImageOps.pad(image, size, Image.Resampling.LANCZOS, color="white")
    if picture.is_mock:
        with Image.open(MOCK_MARK) as opened:
            mark = opened.convert("RGB")
        scale = min(
            MARK_WIDTH * pixels / mark.width,
            MARK_SHARE * page.width / mark.width,
            MARK_SHARE * page.height / mark.height,
        )
        mark = ImageOps.scale(mark, scale, Image.Resampling.LANCZOS)
        page.paste(mark, (page.width - mark.width, 0))
    return to_jpeg(page, PICTURE_BYTES)
