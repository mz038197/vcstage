"""Small PDF and Word files for the tests of the 參考資料. All of it is made up here."""

import io
import zipfile

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
OFFICE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def pdf(*pages):
    """A PDF with these pages. It has only ASCII, so it has no NUL. A page without text is an empty one."""
    letters = sorted({letter for page in pages for letter in page if letter != "\n"})
    cmap = ["/CIDInit /ProcSet findresource begin 12 dict begin begincmap /CMapName /Made def /CMapType 2 def",
            "1 begincodespacerange <0000> <FFFF> endcodespacerange"]
    for first in range(0, len(letters), 100):
        some = letters[first:first + 100]
        cmap += [f"{len(some)} beginbfchar", *(f"<{ord(one):04X}> <{ord(one):04X}>" for one in some), "endbfchar"]
    cmap.append("endcmap end end")
    first_page = 6
    objects = ["<< /Type /Catalog /Pages 2 0 R >>",
               f"<< /Type /Pages /Count {len(pages)} /Kids [{' '.join(f'{first_page + 2 * n} 0 R' for n in range(len(pages)))}] >>",
               "<< /Type /Font /Subtype /Type0 /BaseFont /Made /Encoding /Identity-H /DescendantFonts [4 0 R] /ToUnicode 5 0 R >>",
               "<< /Type /Font /Subtype /CIDFontType2 /BaseFont /Made /CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) "
               "/Supplement 0 >> /DW 1000 >>",
               stream("\n".join(cmap))]
    for number, page in enumerate(pages):
        lines = [f"<{''.join(f'{ord(letter):04X}' for letter in line)}> Tj 0 -16 Td" for line in page.split("\n") if page]
        objects += [f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> >> "
                    f"/Contents {first_page + 2 * number + 1} 0 R >>",
                    stream("\n".join(["BT /F1 12 Tf 50 780 Td", *lines, "ET"]))]
    made, places = "%PDF-1.7\n", []
    for number, text in enumerate(objects, start=1):
        places.append(len(made))
        made += f"{number} 0 obj\n{text}\nendobj\n"
    table = "".join(f"{place:010} 00000 n \n" for place in places)
    size = len(objects) + 1
    return (f"{made}xref\n0 {size}\n0000000000 65535 f \n{table}trailer\n<< /Size {size} /Root 1 0 R >>\n"
            f"startxref\n{len(made)}\n%%EOF\n").encode("ascii")


def stream(text):
    return f"<< /Length {len(text)} >>\nstream\n{text}\nendstream"


def locked_pdf(*pages, password, algorithm="AES-256"):
    """password: "" when everybody can open it, and only a change needs a password."""
    from pypdf import PdfReader, PdfWriter
    writer, made = PdfWriter(PdfReader(io.BytesIO(pdf(*pages)))), io.BytesIO()
    writer.encrypt(password, "the owner", algorithm=algorithm)
    writer.write(made)
    return made.getvalue()


def docx(body, *, before="", main="word/document.xml", more=None, how=zipfile.ZIP_DEFLATED):
    """A .docx with this XML in its body. before: what is before the first element. more: other files in it."""
    document = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>{before}<w:document xmlns:w="{W}" '
                'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006">'
                f"<w:body>{body}</w:body></w:document>")
    relations = ('<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                 f'<Relationship Id="a" Type="{OFFICE}/extended-properties" Target="docProps/app.xml"/>'
                 f'<Relationship Id="b" Type="{OFFICE}/officeDocument" Target="{main}"/></Relationships>')
    made = io.BytesIO()
    with zipfile.ZipFile(made, "w", how) as packed:
        for name, text in {"_rels/.rels": relations, main.lstrip("/"): document, **(more or {})}.items():
            packed.writestr(name, text)
    return made.getvalue()


def p(*runs):
    """A paragraph. Word cuts a sentence into runs at any place."""
    return f"<w:p>{''.join(f'<w:r><w:t>{run}</w:t></w:r>' for run in runs)}</w:p>"


def table(*rows):
    cells = ("".join(f"<w:tc>{p(cell)}</w:tc>" for cell in row) for row in rows)
    return f"<w:tbl>{''.join(f'<w:tr>{row}</w:tr>' for row in cells)}</w:tbl>"
