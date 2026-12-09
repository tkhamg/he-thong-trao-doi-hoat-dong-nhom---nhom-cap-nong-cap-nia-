import base64
import csv
import html
import io
import mimetypes
import os
import re
import zipfile
from xml.etree import ElementTree as ET

from django.conf import settings
from django.utils import timezone

IMAGE_EXTS = {"png", "jpg", "jpeg", "gif", "webp", "bmp"}
TEXT_EXTS = {
    "txt", "md", "markdown", "json", "xml", "py", "js", "ts", "jsx", "tsx",
    "html", "htm", "css", "scss", "sql", "log", "yaml", "yml", "ini",
    "java", "c", "cpp", "h", "cs", "php", "sh", "bat",
}

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
X_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"

MAX_TEXT_BYTES = 200 * 1024
MAX_EMBED_IMAGE_BYTES = 2 * 1024 * 1024
MAX_SHEET_ROWS = 200
MAX_SHEETS = 10


def format_file_size(size_bytes):
    if not size_bytes or size_bytes <= 0:
        return ""
    units = ["B", "KB", "MB", "GB"]
    size = float(size_bytes)
    for unit in units:
        if size < 1024.0 or unit == units[-1]:
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024.0
    return f"{size_bytes} B"


def resolve_file_path(khoa_luu_tru):
    """Giải quyết đường dẫn tệp an toàn trong thư mục media."""
    if not khoa_luu_tru:
        return None
    rel_path = khoa_luu_tru.lstrip("/\\")
    candidates = [
        os.path.abspath(os.path.join(str(settings.MEDIA_ROOT), rel_path)),
        os.path.abspath(os.path.join("media", rel_path)),
    ]
    roots = [
        os.path.abspath(str(settings.MEDIA_ROOT)),
        os.path.abspath("media"),
    ]
    for path, root in zip(candidates, roots):
        try:
            if os.path.commonpath([path, root]) == root and os.path.isfile(path):
                return path
        except ValueError:
            continue
    return None


def guess_content_type(file_path, ext):
    if ext == "pdf":
        return "application/pdf"
    guessed, _ = mimetypes.guess_type(file_path)
    if guessed:
        return guessed
    guessed_ext, _ = mimetypes.guess_type(f"file.{ext}")
    return guessed_ext or "application/octet-stream"


def _read_text_file(file_path, max_bytes=MAX_TEXT_BYTES):
    with open(file_path, "rb") as f:
        raw = f.read(max_bytes + 1)
    truncated = len(raw) > max_bytes
    if truncated:
        raw = raw[:max_bytes]
    for encoding in ("utf-8-sig", "utf-8", "cp1258", "latin-1"):
        try:
            return raw.decode(encoding), truncated
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace"), truncated


def _flag_enabled(el):
    if el is None:
        return False
    val = el.attrib.get(f"{{{W_NS}}}val")
    return val not in ("0", "false", "False", "none")


def _load_docx_images(zf):
    """Đọc ảnh nhúng từ word/_rels/document.xml.rels dưới dạng data URI an toàn."""
    rel_map = {}
    rels_path = "word/_rels/document.xml.rels"
    if rels_path not in zf.namelist():
        return rel_map
    try:
        root = ET.fromstring(zf.read(rels_path))
    except ET.ParseError:
        return rel_map

    for rel in root.findall(f"{{{REL_NS}}}Relationship"):
        rid = rel.attrib.get("Id")
        target = rel.attrib.get("Target", "")
        if not rid or not target or target.startswith("http"):
            continue
        member = os.path.normpath(os.path.join("word", target)).replace("\\", "/")
        ext = os.path.splitext(member)[1].lstrip(".").lower()
        if ext not in IMAGE_EXTS or member not in zf.namelist():
            continue
        info = zf.getinfo(member)
        if info.file_size > MAX_EMBED_IMAGE_BYTES:
            continue
        mime = "image/jpeg" if ext in ("jpg", "jpeg") else f"image/{ext}"
        b64 = base64.b64encode(zf.read(member)).decode("ascii")
        rel_map[rid] = f"data:{mime};base64,{b64}"
    return rel_map


def _render_docx_run(run, image_map):
    parts = []
    rpr = run.find(f"{{{W_NS}}}rPr")
    is_bold = _flag_enabled(rpr.find(f"{{{W_NS}}}b")) if rpr is not None else False
    is_italic = _flag_enabled(rpr.find(f"{{{W_NS}}}i")) if rpr is not None else False
    is_underline = _flag_enabled(rpr.find(f"{{{W_NS}}}u")) if rpr is not None else False
    is_strike = _flag_enabled(rpr.find(f"{{{W_NS}}}strike")) if rpr is not None else False

    for child in run:
        tag = child.tag
        if tag == f"{{{W_NS}}}t" and child.text:
            parts.append(html.escape(child.text))
        elif tag == f"{{{W_NS}}}tab":
            parts.append("&emsp;")
        elif tag == f"{{{W_NS}}}br":
            parts.append("<br>")
        elif tag == f"{{{W_NS}}}drawing":
            for blip in child.iter(f"{{{A_NS}}}blip"):
                rid = blip.attrib.get(f"{{{R_NS}}}embed")
                if rid and rid in image_map:
                    parts.append(
                        f'<img src="{image_map[rid]}" alt="Hình ảnh tài liệu" '
                        f'class="img-fluid rounded my-2 d-block">'
                    )

    content = "".join(parts)
    if not content:
        return ""
    if is_bold:
        content = f"<strong>{content}</strong>"
    if is_italic:
        content = f"<em>{content}</em>"
    if is_underline:
        content = f"<u>{content}</u>"
    if is_strike:
        content = f"<s>{content}</s>"
    return content


def _render_docx_paragraph(p, image_map):
    ppr = p.find(f"{{{W_NS}}}pPr")
    style_val = ""
    align = ""
    is_list_item = False
    if ppr is not None:
        pstyle = ppr.find(f"{{{W_NS}}}pStyle")
        if pstyle is not None:
            style_val = pstyle.attrib.get(f"{{{W_NS}}}val", "").lower()
        jc = ppr.find(f"{{{W_NS}}}jc")
        if jc is not None:
            jc_val = jc.attrib.get(f"{{{W_NS}}}val", "").lower()
            if jc_val in ("center", "right", "both", "justify"):
                align = "justify" if jc_val == "both" else jc_val
        if ppr.find(f"{{{W_NS}}}numPr") is not None:
            is_list_item = True

    chunks = []
    for child in p:
        if child.tag == f"{{{W_NS}}}r":
            chunks.append(_render_docx_run(child, image_map))
        elif child.tag == f"{{{W_NS}}}hyperlink":
            for sub in child.findall(f"{{{W_NS}}}r"):
                chunks.append(_render_docx_run(sub, image_map))

    inner = "".join(chunks).strip()
    if not inner:
        return ""

    style_attr = f' style="text-align:{align};"' if align else ""
    if style_val in ("title",):
        return f'<h3 class="fw-bold mb-3"{style_attr}>{inner}</h3>'
    if style_val.startswith("heading1") or style_val == "heading 1":
        return f'<h4 class="fw-bold mt-3 mb-2"{style_attr}>{inner}</h4>'
    if style_val.startswith("heading2") or style_val == "heading 2":
        return f'<h5 class="fw-bold mt-3 mb-2"{style_attr}>{inner}</h5>'
    if style_val.startswith("heading3") or style_val == "heading 3":
        return f'<h6 class="fw-semibold mt-2 mb-2"{style_attr}>{inner}</h6>'
    if is_list_item:
        return f'<p class="mb-2 ps-3"{style_attr}>&bull; {inner}</p>'
    return f'<p class="mb-2"{style_attr}>{inner}</p>'


def _render_docx_table(tbl, image_map):
    rows_html = []
    rows = tbl.findall(f"{{{W_NS}}}tr")
    for idx, tr in enumerate(rows):
        cells_html = []
        for tc in tr.findall(f"{{{W_NS}}}tc"):
            cell_parts = [
                _render_docx_paragraph(p, image_map)
                for p in tc.findall(f"{{{W_NS}}}p")
            ]
            cell_content = "".join(p for p in cell_parts if p) or "&nbsp;"
            tag = "th" if idx == 0 else "td"
            cells_html.append(f"<{tag}>{cell_content}</{tag}>")
        row_cls = ' class="table-light"' if idx == 0 else ""
        rows_html.append(f"<tr{row_cls}>{''.join(cells_html)}</tr>")

    if not rows_html:
        return ""
    return (
        '<div class="table-responsive my-3">'
        '<table class="table table-bordered table-sm align-middle mb-0">'
        f"<tbody>{''.join(rows_html)}</tbody>"
        "</table></div>"
    )


def render_docx_to_html(file_path):
    with zipfile.ZipFile(file_path, "r") as zf:
        if "word/document.xml" not in zf.namelist():
            return '<p class="text-muted mb-0">Tệp Word không có nội dung văn bản.</p>'
        image_map = _load_docx_images(zf)
        root = ET.fromstring(zf.read("word/document.xml"))

    body = root.find(f"{{{W_NS}}}body")
    if body is None:
        return '<p class="text-muted mb-0">Tệp Word trống.</p>'

    blocks = []
    for child in body:
        if child.tag == f"{{{W_NS}}}p":
            rendered = _render_docx_paragraph(child, image_map)
            if rendered:
                blocks.append(rendered)
        elif child.tag == f"{{{W_NS}}}tbl":
            rendered = _render_docx_table(child, image_map)
            if rendered:
                blocks.append(rendered)

    if not blocks:
        return '<p class="text-muted mb-0">Tệp Word chưa có nội dung hiển thị.</p>'
    return f'<div class="doc-preview-paper">{"".join(blocks)}</div>'


def _col_letters_to_index(cell_ref):
    match = re.match(r"^([A-Za-z]+)", cell_ref or "")
    if not match:
        return None
    idx = 0
    for ch in match.group(1).upper():
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return idx - 1


def render_xlsx_to_html(file_path):
    with zipfile.ZipFile(file_path, "r") as zf:
        shared_strings = []
        if "xl/sharedStrings.xml" in zf.namelist():
            ss_root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in ss_root.findall(f"{{{X_NS}}}si"):
                text = "".join(t.text or "" for t in si.iter(f"{{{X_NS}}}t"))
                shared_strings.append(text)

        sheet_names = []
        if "xl/workbook.xml" in zf.namelist():
            wb_root = ET.fromstring(zf.read("xl/workbook.xml"))
            for sh in wb_root.iter(f"{{{X_NS}}}sheet"):
                sheet_names.append(sh.attrib.get("name", ""))

        sheet_files = sorted(
            [
                n for n in zf.namelist()
                if re.match(r"^xl/worksheets/sheet\d+\.xml$", n)
            ],
            key=lambda s: int(re.search(r"(\d+)\.xml$", s).group(1)),
        )[:MAX_SHEETS]

        sections = []
        for idx, sheet_path in enumerate(sheet_files):
            title = sheet_names[idx] if idx < len(sheet_names) and sheet_names[idx] else f"Sheet {idx + 1}"
            s_root = ET.fromstring(zf.read(sheet_path))
            sheet_data = s_root.find(f"{{{X_NS}}}sheetData")
            if sheet_data is None:
                continue

            parsed_rows = []
            max_cols = 0
            truncated = False
            for r_idx, row in enumerate(sheet_data.findall(f"{{{X_NS}}}row")):
                if r_idx >= MAX_SHEET_ROWS:
                    truncated = True
                    break
                row_vals = []
                for cell in row.findall(f"{{{X_NS}}}c"):
                    col_idx = _col_letters_to_index(cell.attrib.get("r", ""))
                    if col_idx is None:
                        col_idx = len(row_vals)
                    while len(row_vals) <= col_idx:
                        row_vals.append("")

                    cell_type = cell.attrib.get("t", "")
                    val = ""
                    if cell_type == "s":
                        v_el = cell.find(f"{{{X_NS}}}v")
                        if v_el is not None and v_el.text and v_el.text.isdigit():
                            si = int(v_el.text)
                            val = shared_strings[si] if si < len(shared_strings) else ""
                    elif cell_type == "inlineStr":
                        val = "".join(t.text or "" for t in cell.iter(f"{{{X_NS}}}t"))
                    else:
                        v_el = cell.find(f"{{{X_NS}}}v")
                        val = v_el.text if v_el is not None and v_el.text is not None else ""
                    row_vals[col_idx] = val

                if any(v != "" for v in row_vals):
                    max_cols = max(max_cols, len(row_vals))
                    parsed_rows.append(row_vals)

            if not parsed_rows:
                continue

            rows_html = []
            for r_i, r_vals in enumerate(parsed_rows):
                padded = r_vals + [""] * (max_cols - len(r_vals))
                tag = "th" if r_i == 0 else "td"
                row_cls = ' class="table-light"' if r_i == 0 else ""
                tds = "".join(f"<{tag}>{html.escape(str(v))}</{tag}>" for v in padded)
                rows_html.append(f"<tr{row_cls}>{tds}</tr>")

            note = (
                f'<div class="text-muted small mt-1">Đang hiển thị {MAX_SHEET_ROWS} dòng đầu tiên. '
                'Tải tệp xuống để xem đầy đủ.</div>'
                if truncated else ""
            )
            sections.append(
                f'<div class="mb-4">'
                f'<h6 class="fw-bold text-primary mb-2"><i class="bi bi-table me-1"></i>{html.escape(title)}</h6>'
                f'<div class="table-responsive"><table class="table table-bordered table-sm align-middle mb-0">'
                f'<tbody>{"".join(rows_html)}</tbody></table></div>{note}</div>'
            )

    if not sections:
        return '<p class="text-muted mb-0">Bảng tính chưa có dữ liệu hiển thị.</p>'
    return f'<div class="doc-preview-paper">{"".join(sections)}</div>'


def render_pptx_to_html(file_path):
    with zipfile.ZipFile(file_path, "r") as zf:
        slides = sorted(
            [
                n for n in zf.namelist()
                if re.match(r"^ppt/slides/slide\d+\.xml$", n)
            ],
            key=lambda s: int(re.search(r"(\d+)\.xml$", s).group(1)),
        )
        cards = []
        for idx, slide_path in enumerate(slides, start=1):
            root = ET.fromstring(zf.read(slide_path))
            lines = []
            for p in root.iter(f"{{{A_NS}}}p"):
                text = "".join(t.text or "" for t in p.iter(f"{{{A_NS}}}t")).strip()
                if text:
                    lines.append(f'<p class="mb-1">{html.escape(text)}</p>')
            body = "".join(lines) or '<p class="text-muted small mb-0">(Slide không có văn bản)</p>'
            cards.append(
                f'<div class="card border mb-3 shadow-sm">'
                f'<div class="card-header bg-light py-2 fw-semibold small text-secondary">Slide {idx}</div>'
                f'<div class="card-body py-3">{body}</div></div>'
            )

    if not cards:
        return '<p class="text-muted mb-0">Tệp trình chiếu không có slide hiển thị.</p>'
    return f'<div class="doc-preview-slides">{"".join(cards)}</div>'


def render_csv_to_html(file_path):
    text, truncated = _read_text_file(file_path)
    reader = csv.reader(io.StringIO(text))
    rows_html = []
    for idx, row in enumerate(reader):
        if idx >= MAX_SHEET_ROWS:
            truncated = True
            break
        tag = "th" if idx == 0 else "td"
        row_cls = ' class="table-light"' if idx == 0 else ""
        tds = "".join(f"<{tag}>{html.escape(cell)}</{tag}>" for cell in row)
        rows_html.append(f"<tr{row_cls}>{tds}</tr>")

    if not rows_html:
        return '<p class="text-muted mb-0">Tệp CSV trống.</p>'

    note = (
        '<div class="text-muted small mt-2">Nội dung dài đã được rút gọn. Tải tệp xuống để xem toàn bộ.</div>'
        if truncated else ""
    )
    return (
        '<div class="doc-preview-paper">'
        '<div class="table-responsive"><table class="table table-bordered table-sm align-middle mb-0">'
        f'<tbody>{"".join(rows_html)}</tbody></table></div>{note}</div>'
    )


def render_text_to_html(file_path):
    text, truncated = _read_text_file(file_path)
    note = (
        '<div class="text-muted small mt-2">Nội dung vượt quá 200 KB nên chỉ hiển thị phần đầu. Tải tệp xuống để xem đầy đủ.</div>'
        if truncated else ""
    )
    return f'<pre class="doc-preview-code mb-0">{html.escape(text)}</pre>{note}'


def get_link_embed_url(url):
    if not url:
        return None
    # Google Drive file
    m = re.search(r"drive\.google\.com/file/d/([^/]+)", url)
    if m:
        return f"https://drive.google.com/file/d/{m.group(1)}/preview"
    # Google Docs / Sheets / Slides
    m = re.search(r"docs\.google\.com/(document|spreadsheets|presentation)/d/([^/]+)", url)
    if m:
        return f"https://docs.google.com/{m.group(1)}/d/{m.group(2)}/preview"
    # YouTube
    m = re.search(r"(?:youtube\.com/watch\?v=|youtu\.be/)([A-Za-z0-9_-]{11})", url)
    if m:
        return f"https://www.youtube.com/embed/{m.group(1)}"
    return None


def build_document_preview(tai_lieu, raw_url, download_url):
    """Tạo payload JSON cho modal xem trước tài liệu."""
    ext = (tai_lieu.loaiTep or "").strip().lower()
    base_data = {
        "title": tai_lieu.tenTep,
        "ext": ext,
        "size": "" if ext == "link" else format_file_size(tai_lieu.dungLuong),
        "uploader": tai_lieu.nguoiTaiLen.hoTen if tai_lieu.nguoiTaiLen_id else "",
        "uploaded_at": timezone.localtime(tai_lieu.ngayTaiLen).strftime("%d/%m/%Y, %H:%M") if tai_lieu.ngayTaiLen else "",
        "raw_url": raw_url,
        "download_url": download_url,
    }

    if ext == "link":
        return {
            **base_data,
            "mode": "link",
            "link_url": tai_lieu.khoaLuuTru,
            "embed_url": get_link_embed_url(tai_lieu.khoaLuuTru),
        }

    file_path = resolve_file_path(tai_lieu.khoaLuuTru)
    if not file_path:
        return {
            **base_data,
            "mode": "unsupported",
            "message": "Không tìm thấy tệp tin trên máy chủ.",
        }

    file_ext = os.path.splitext(file_path)[1].lstrip(".").lower()
    effective_ext = ext if ext and ext != "file" else file_ext

    if effective_ext == "pdf":
        return {**base_data, "ext": "pdf", "mode": "pdf"}

    if effective_ext in IMAGE_EXTS:
        return {**base_data, "ext": effective_ext, "mode": "image"}

    try:
        if effective_ext == "docx":
            return {**base_data, "ext": "docx", "mode": "html", "html": render_docx_to_html(file_path)}
        if effective_ext == "xlsx":
            return {**base_data, "ext": "xlsx", "mode": "html", "html": render_xlsx_to_html(file_path)}
        if effective_ext == "pptx":
            return {**base_data, "ext": "pptx", "mode": "html", "html": render_pptx_to_html(file_path)}
        if effective_ext == "csv":
            return {**base_data, "ext": "csv", "mode": "html", "html": render_csv_to_html(file_path)}
        if effective_ext in TEXT_EXTS:
            return {**base_data, "ext": effective_ext, "mode": "html", "html": render_text_to_html(file_path)}
    except (zipfile.BadZipFile, ET.ParseError, OSError):
        return {
            **base_data,
            "ext": effective_ext,
            "mode": "unsupported",
            "message": f"Không thể đọc nội dung tệp .{effective_ext} để xem trước. Bạn vui lòng tải tệp xuống để mở.",
        }

    return {
        **base_data,
        "ext": effective_ext,
        "mode": "unsupported",
        "message": f"Định dạng .{effective_ext or 'tệp'} chưa hỗ trợ xem trực tiếp trên trình duyệt. Bạn có thể tải tệp xuống để xem.",
    }
