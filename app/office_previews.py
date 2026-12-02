"""Bounded, display-only previews of visible Office Open XML content."""
import os
import posixpath
import re
import xml.etree.ElementTree as ET
from functools import lru_cache
from itertools import accumulate
from pathlib import PurePosixPath

WORD = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
SHEET = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
SLIDE = 'http://schemas.openxmlformats.org/presentationml/2006/main'
DRAW = 'http://schemas.openxmlformats.org/drawingml/2006/main'
REL = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
PACKAGE = 'http://schemas.openxmlformats.org/package/2006/relationships'
KINDS = {'.docx': 'word', '.xlsx': 'sheet', '.pptx': 'slides'}
PAGE_LIMIT = 20
BLOCK_LIMIT = 50
ROW_LIMIT = 40
COL_LIMIT = 12
CELL_LIMIT = 240
TEXT_BUDGET = 12000
ITEM_BUDGET = 1200


def enabled():
    return os.environ.get('AIMATE_OFFICE_PREVIEWS_ENABLED') != '0'


def kind(name):
    return KINDS.get(PurePosixPath(name).suffix.lower())


def tag(namespace, name):
    return f'{{{namespace}}}{name}'


def read_xml(raw):
    # Check ASCII XML declarations even in UTF-16/32, before parsing.
    if len(raw) > 4 * 1024 * 1024 or re.search(br'<!DOCTYPE|<!ENTITY', raw.replace(b'\0', b''), re.I):
        raise ValueError('Office XML exceeds safe limits or contains unsupported entities.')
    return ET.fromstring(raw)


def part(source, path, root):
    parsed = read_xml(source.read(path))
    if parsed.tag != tag(*root):
        raise ValueError('Unexpected Office document part.')
    return parsed


def child(node, namespace, name):
    return node.find(tag(namespace, name)) if node is not None else None


def on(value):
    return value in {'1', 'true', 'on'}


def word_flag(node):
    return node is not None and node.get(tag(WORD, 'val'), '1') not in {'0', 'false', 'off'}


class Preview:
    def __init__(self, format):
        self.pages = []
        self.value = {'kind': format, 'pages': self.pages, 'partial': False}
        self.remaining = TEXT_BUDGET
        self.items = ITEM_BUDGET

    def limit(self, values, count):
        for index, value in enumerate(values):
            if index >= count:
                self.value['partial'] = True
                return
            yield value

    def text(self, value, limit=CELL_LIMIT):
        limit = min(limit, self.remaining)
        if len(value) > limit:
            self.value['partial'] = True
        text = value[:limit]
        self.remaining -= len(text)
        return text

    def page(self, title):
        if len(self.pages) >= PAGE_LIMIT:
            self.value['partial'] = True
            return None
        blocks = []
        self.pages.append({'title': self.text(title, 120), 'blocks': blocks})
        return blocks

    def block(self, blocks, role, text):
        if self.items and self.remaining and len(blocks) < BLOCK_LIMIT:
            self.items -= 1
            blocks.append({'role': role, 'text': self.text(text, 1600)})
        else:
            self.value['partial'] = True

    def table(self, blocks, rows, columns=None):
        if len(blocks) >= BLOCK_LIMIT:
            self.value['partial'] = True
            return
        kept = []
        for row in self.limit(rows, ROW_LIMIT):
            row = list(self.limit(row, COL_LIMIT + (1 if columns else 0)))
            if len(row) > self.items or not self.remaining:
                self.value['partial'] = True
                break
            self.items -= len(row)
            kept.append([self.text(value) for value in row])
        if kept:
            block = {'role': 'table', 'rows': kept}
            if columns:
                block['columns'] = [self.text(value, 24) for value in columns]
            blocks.append(block)


def relationships(source, parent, relation, allowed):
    folder, name = posixpath.split(parent)
    root = part(source, f'{folder}/_rels/{name}.rels', (PACKAGE, 'Relationships'))
    targets = {}
    for node in root:
        target = node.get('Target', '')
        if (node.tag != tag(PACKAGE, 'Relationship') or node.get('Type') != f'{REL}/{relation}'
                or node.get('TargetMode', 'Internal') != 'Internal' or not target):
            continue
        path = target.lstrip('/') if target.startswith('/') else posixpath.normpath(posixpath.join(folder, target))
        if re.fullmatch(allowed, path):
            targets[node.get('Id')] = path
    return targets


def word_preview(source, preview):
    root = part(source, 'word/document.xml', (WORD, 'document'))
    body = child(root, WORD, 'body')
    if body is None:
        raise ValueError('Missing Word document body.')
    styles = {}
    defaults = None
    if 'word/styles.xml' in source.namelist():
        definitions = part(source, 'word/styles.xml', (WORD, 'styles'))
        defaults = child(child(child(definitions, WORD, 'docDefaults'), WORD, 'rPrDefault'), WORD, 'rPr')
        for style in definitions.findall(tag(WORD, 'style')):
            props = child(style, WORD, 'rPr')
            based = child(style, WORD, 'basedOn')
            styles[style.get(tag(WORD, 'styleId'))] = (
                any(word_flag(child(props, WORD, flag)) for flag in ('vanish', 'webHidden', 'specVanish')),
                based.get(tag(WORD, 'val')) if based is not None else None)

    def hidden(props, style_name):
        if any(word_flag(child(props, WORD, flag)) for flag in ('vanish', 'webHidden', 'specVanish')):
            return True
        style = child(props, WORD, style_name)
        name = style.get(tag(WORD, 'val')) if style is not None else None
        seen = set()
        while name in styles and name not in seen and len(seen) < 64:
            seen.add(name)
            invisible, name = styles[name]
            if invisible:
                return True
        return False

    def paragraph(node):
        props = child(node, WORD, 'pPr')
        if hidden(defaults, 'rStyle') or hidden(props, 'pStyle') or hidden(child(props, WORD, 'rPr'), 'rStyle'):
            return '', False
        pieces, page_break = [], word_flag(child(props, WORD, 'pageBreakBefore'))
        containers = (tag(WORD, 'hyperlink'), tag(WORD, 'ins'))
        for run in (run for item in node for run in (item if item.tag in containers else [item])):
            if run.tag != tag(WORD, 'r') or hidden(child(run, WORD, 'rPr'), 'rStyle'):
                continue
            for value in run:
                if value.tag == tag(WORD, 't'):
                    pieces.append(value.text or '')
                elif value.tag == tag(WORD, 'tab'):
                    pieces.append(' ')
                elif value.tag == tag(WORD, 'br'):
                    pieces.append('\n')
                    page_break |= value.get(tag(WORD, 'type')) == 'page'
        return ''.join(pieces).strip(), page_break

    blocks = preview.page('Section 1')
    for node in body:
        if node.tag == tag(WORD, 'p'):
            text, breaks = paragraph(node)
            props = child(node, WORD, 'pPr')
            style = child(props, WORD, 'pStyle')
            name = style.get(tag(WORD, 'val'), '') if style is not None else ''
            if word_flag(child(props, WORD, 'pageBreakBefore')) and blocks:
                blocks = preview.page(f'Section {len(preview.pages) + 1}')
                if blocks is None:
                    break
            if text:
                preview.block(blocks, 'heading' if name.lower().startswith(('heading', 'title')) or
                              child(props, WORD, 'outlineLvl') is not None else 'text', text)
            if (breaks and not word_flag(child(props, WORD, 'pageBreakBefore')) or
                    child(props, WORD, 'sectPr') is not None) and blocks:
                blocks = preview.page(f'Section {len(preview.pages) + 1}')
                if blocks is None:
                    break
        elif node.tag == tag(WORD, 'tbl'):
            preview.table(blocks, (('\n'.join(paragraph(p)[0] for p in cell.findall(tag(WORD, 'p')))
                                    for cell in row.findall(tag(WORD, 'tc')))
                                   for row in node.findall(tag(WORD, 'tr'))))


def bounded_index(value, maximum):
    return int(value) if value and value.isascii() and value.isdecimal() and len(value) <= 7 and 0 < int(value) <= maximum else None


def column_index(label):
    result = 0
    for letter in label:
        result = result * 26 + ord(letter) - 64
    return result


def column_label(number):
    letters = ''
    while number:
        number, rest = divmod(number - 1, 26)
        letters = chr(65 + rest) + letters
    return letters


def sheet_preview(source, preview):
    root = part(source, 'xl/workbook.xml', (SHEET, 'workbook'))
    sheets = child(root, SHEET, 'sheets')
    if sheets is None:
        raise ValueError('Missing workbook sheets.')
    targets = relationships(source, 'xl/workbook.xml', 'worksheet', r'xl/worksheets/[\w.-]+\.xml')
    shared = []
    shared_path = 'xl/sharedStrings.xml'
    if shared_path in source.namelist():
        shared = list(part(source, shared_path, (SHEET, 'sst')))
    invisible_styles = set()
    if 'xl/styles.xml' in source.namelist():
        styles = part(source, 'xl/styles.xml', (SHEET, 'styleSheet'))
        formats = child(styles, SHEET, 'numFmts')
        hidden_formats = {fmt.get('numFmtId') for fmt in formats if fmt.get('formatCode', '').strip() == ';;;'} if formats is not None else set()
        cell_styles = child(styles, SHEET, 'cellXfs')
        if cell_styles is not None:
            invisible_styles = {str(i) for i, style in enumerate(cell_styles) if style.get('numFmtId') in hidden_formats}

    @lru_cache(maxsize=64)
    def plain(node):
        if node is None:
            return ''
        direct = child(node, SHEET, 't')
        if direct is not None:
            return (direct.text or '')[:CELL_LIMIT + 1]
        parts, remaining = [], CELL_LIMIT + 1
        for run in node.iterfind(tag(SHEET, 'r')):
            value = child(run, SHEET, 't')
            if value is not None and value.text:
                parts.append(value.text[:remaining])
                remaining -= len(parts[-1])
                if not remaining:
                    break
        return ''.join(parts)

    for sheet in sheets:
        if sheet.tag != tag(SHEET, 'sheet') or sheet.get('state', 'visible') != 'visible':
            continue
        path = targets.get(sheet.get(tag(REL, 'id')))
        if not path:
            preview.value['partial'] = True
            continue
        blocks = preview.page(sheet.get('name', 'Sheet'))
        if blocks is None:
            break
        try:
            content = part(source, path, (SHEET, 'worksheet'))
        except (KeyError, ValueError, ET.ParseError):
            preview.value['partial'] = True
            preview.block(blocks, 'text', 'This sheet could not be previewed.')
            continue
        cols = child(content, SHEET, 'cols')
        visibility = [0] * 16386
        for col in cols if cols is not None else ():
            if col.tag == tag(SHEET, 'col') and on(col.get('hidden')):
                lower = bounded_index(col.get('min'), 16384)
                upper = bounded_index(col.get('max'), 16384)
                if lower and upper and lower <= upper:
                    visibility[lower] += 1
                    visibility[upper + 1] -= 1
        hidden = list(accumulate(visibility))
        data = child(content, SHEET, 'sheetData')
        cells, seen = [], set()
        for row in data if data is not None else ():
            if row.tag != tag(SHEET, 'row') or on(row.get('hidden')):
                continue
            number = bounded_index(row.get('r'), 1048576)
            if number is None:
                continue
            if len(cells) >= ROW_LIMIT:
                preview.value['partial'] = True
                break
            visible = {}
            for cell in row:
                ref = re.fullmatch(r'([A-Z]{1,3})([1-9][0-9]{0,6})', cell.get('r', ''))
                if cell.tag != tag(SHEET, 'c') or not ref or int(ref[2]) != number:
                    continue
                column = column_index(ref[1])
                if column > 16384 or hidden[column] or cell.get('s', '0') in invisible_styles:
                    continue
                value = child(cell, SHEET, 'v')
                text = (value.text or '') if value is not None else ''
                if child(cell, SHEET, 'f') is not None:
                    text = 'Formula'
                elif cell.get('t') == 's':
                    index = bounded_index(text, len(shared) - 1) if text != '0' else (0 if shared else None)
                    text = plain(shared[index]) if index is not None else ''
                elif cell.get('t') == 'inlineStr':
                    text = plain(child(cell, SHEET, 'is'))
                elif cell.get('t') == 'b' and text in {'0', '1'}:
                    text = 'TRUE' if text == '1' else 'FALSE'
                if text:
                    visible[column] = text[:CELL_LIMIT + 1]
            if visible:
                cells.append((number, visible))
                seen.update(visible)
        columns = list(preview.limit(sorted(seen), COL_LIMIT))
        if columns:
            preview.table(blocks, ([str(number), *(values.get(i, '') for i in columns)] for number, values in cells),
                          ['Row', *(column_label(i) for i in columns)])


def slide_preview(source, preview):
    root = part(source, 'ppt/presentation.xml', (SLIDE, 'presentation'))
    slides = child(root, SLIDE, 'sldIdLst')
    if slides is None or not len(slides):
        return
    targets = relationships(source, 'ppt/presentation.xml', 'slide', r'ppt/slides/[\w.-]+\.xml')
    for index, slide in enumerate(slides, 1):
        path = targets.get(slide.get(tag(REL, 'id')))
        if not path:
            preview.value['partial'] = True
            continue
        try:
            content = part(source, path, (SLIDE, 'sld'))
        except (KeyError, ValueError, ET.ParseError):
            preview.value['partial'] = True
            continue
        if content.get('show') in {'0', 'false', 'off'}:
            continue
        blocks = preview.page(f'Slide {index}')
        if blocks is None:
            break
        common = child(content, SLIDE, 'cSld')
        tree = child(common, SLIDE, 'spTree')

        def shapes(container, depth=0):
            if depth > 8:
                preview.value['partial'] = True
                return
            for shape in container if container is not None else ():
                props = next((n for n in shape if n.tag in {tag(SLIDE, k) for k in ('nvSpPr','nvGrpSpPr','nvGraphicFramePr')}), None)
                flags = child(props, SLIDE, 'cNvPr')
                if flags is not None and on(flags.get('hidden')):
                    continue
                if shape.tag == tag(SLIDE, 'grpSp'):
                    yield from shapes(shape, depth + 1)
                elif shape.tag in {tag(SLIDE, 'sp'), tag(SLIDE, 'graphicFrame')}:
                    yield shape, props

        for shape, props in shapes(tree):
            place = child(child(props, SLIDE, 'nvPr'), SLIDE, 'ph')
            role = 'heading' if place is not None and place.get('type') in {'title', 'ctrTitle'} else 'text'
            body = child(shape, SLIDE, 'txBody')
            if body is not None:
                for p in body.findall(tag(DRAW, 'p')):
                    text = ''.join(t.text or '' for t in p.iter(tag(DRAW, 't'))).strip()
                    if text:
                        preview.block(blocks, role, text)
            for table in shape.iter(tag(DRAW, 'tbl')):
                preview.table(blocks, ((' '.join(t.text or '' for t in cell.iter(tag(DRAW, 't')))
                                        for cell in row.findall(tag(DRAW, 'tc')))
                                       for row in table.findall(tag(DRAW, 'tr'))))


def build(source, format):
    preview = Preview(format)
    {'word': word_preview, 'sheet': sheet_preview, 'slides': slide_preview}[format](source, preview)
    return preview.value


def validate(value, name):
    """Reject fabricated fields and oversized preview copies returned with a chat."""
    def text(item, limit):
        return isinstance(item, str) and len(item) <= limit and not re.search(r'[\ud800-\udfff]', item)

    if (not isinstance(value, dict) or set(value) != {'kind', 'pages', 'partial'} or
            not kind(name) or value['kind'] != kind(name) or type(value['partial']) is not bool or
            not isinstance(value['pages'], list) or len(value['pages']) > PAGE_LIMIT):
        return None
    remaining, items = TEXT_BUDGET, ITEM_BUDGET
    for page in value['pages']:
        if (not isinstance(page, dict) or set(page) != {'title', 'blocks'} or not text(page['title'], 120) or
                not isinstance(page['blocks'], list) or len(page['blocks']) > BLOCK_LIMIT):
            return None
        remaining -= len(page['title'])
        for block in page['blocks']:
            if not isinstance(block, dict):
                return None
            role = block.get('role')
            if role in ('text', 'heading') and set(block) == {'role', 'text'} and text(block['text'], 1600):
                remaining -= len(block['text'])
                items -= 1
            elif role == 'table' and set(block) in ({'role', 'rows'}, {'role', 'rows', 'columns'}):
                columns = block.get('columns', [])
                if not isinstance(columns, list) or len(columns) > COL_LIMIT + 1 or any(not text(c, 24) for c in columns):
                    return None
                remaining -= sum(map(len, columns))
                rows = block['rows']
                if not isinstance(rows, list) or len(rows) > ROW_LIMIT:
                    return None
                for row in rows:
                    if (not isinstance(row, list) or len(row) > COL_LIMIT + bool(columns) or
                            (columns and len(row) != len(columns)) or any(not text(cell, CELL_LIMIT) for cell in row)):
                        return None
                    remaining -= sum(map(len, row))
                    items -= len(row)
            else:
                return None
            if remaining < 0 or items < 0:
                return None
    return value if remaining >= 0 else None
