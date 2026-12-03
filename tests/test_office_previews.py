import base64
import io
import json
import tempfile
import unittest
import zipfile
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.documents import ingest
from app.office_previews import validate
from app.store import Store
from office_fixtures import excel, powerpoint, word
from test_app import create_app
from test_documents import zipped


def upload(name, data):
    return {'name': name, 'data': base64.b64encode(data).decode()}


class OfficePreviewTests(unittest.TestCase):
    def test_visible_structure_and_bounds(self):
        for name, fixture, labels in (
            ('plan.docx', word, ['Section 1', 'Section 2']),
            ('cells.xlsx', excel, ['Overview', 'Details']),
            ('slides.pptx', powerpoint, ['Slide 1', 'Slide 3']),
        ):
            with self.subTest(name=name):
                result = ingest(upload(name, fixture()))
                preview = result['office_preview']
                self.assertEqual([page['title'] for page in preview['pages']], labels)
                self.assertFalse(preview['partial'])
                self.assertIsNotNone(validate(preview, name))
                public = json.dumps(preview)
                self.assertNotIn('PRIVATE', public)
                self.assertNotIn('preview.invalid', public)
                self.assertNotIn('1234567', public)
                self.assertIn('table', public)
        result = ingest(upload('cells.xlsx', excel()))['office_preview']
        self.assertEqual(result['pages'][0]['blocks'][0]['columns'], ['Row', 'A', 'C', 'D'])
        self.assertEqual(result['pages'][0]['blocks'][0]['rows'][0], ['1', 'Item', '42', 'Formula'])
        self.assertIn('Deployment checklist', json.dumps(ingest(upload('deck.pptx', powerpoint()))['office_preview']))

    def test_empty_and_large_valid_documents(self):
        empty = zipped([('word/document.xml',
                         '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                         '<w:body/></w:document>')])
        preview = ingest(upload('empty.docx', empty))['office_preview']
        self.assertFalse(any(page['blocks'] for page in preview['pages']))
        with zipfile.ZipFile(io.BytesIO(excel())) as workbook:
            entries = [(name, workbook.read(name)) for name in workbook.namelist()]
        rows = ''.join(f'<row r="{i}"><c r="A{i}" t="inlineStr"><is><t>Row {i}</t></is></c></row>'
                       for i in range(1, 81))
        sheet = f'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>{rows}</sheetData></worksheet>'
        entries = [(name, sheet if name == 'xl/worksheets/sheet1.xml' else data) for name, data in entries]
        preview = ingest(upload('large.xlsx', zipped(entries)))['office_preview']
        self.assertTrue(preview['partial'])
        self.assertIsNotNone(validate(preview, 'large.xlsx'))
        self.assertLess(len(json.dumps(preview)), 70_000)

    def test_invalid_unsupported_and_failed_preview(self):
        self.assertNotIn('office_preview', ingest(upload('legacy.doc', b'\xfflegacy\x00')))
        with self.assertRaisesRegex(ValueError, 'encrypted or uses a legacy format'):
            ingest(upload('locked.xlsx', bytes.fromhex('d0cf11e0a1b11ae1') + b'locked'))
        with self.assertRaisesRegex(ValueError, 'not a supported ZIP'):
            ingest(upload('bad.pptx', b'nope'))
        with self.assertRaisesRegex(ValueError, 'entities'):
            ingest(upload('unsafe.docx', zipped([('word/document.xml', '<!DOCTYPE root><root/>'.encode('utf-16'))])))
        with patch('app.office_previews.build', side_effect=RuntimeError('synthetic failure')):
            result = ingest(upload('plan.docx', word()))
        self.assertNotIn('office_preview', result)
        self.assertIn('Release summary', result['text'])
        with patch.dict('os.environ', {'AIMATE_OFFICE_PREVIEWS_ENABLED': '0'}):
            self.assertNotIn('office_preview', ingest(upload('plan.docx', word())))
        with patch.dict('os.environ', {'AIMATE_LARGE_UPLOADS_ENABLED': '0'}):
            with self.assertRaisesRegex(ValueError, '4 MB'):
                ingest(upload('oversized.xlsx', b'x' * (4 * 1024 * 1024 + 1)))

    def test_missing_sheet_retains_other_pages_without_following_external_target(self):
        with zipfile.ZipFile(io.BytesIO(excel())) as workbook:
            entries = [(name, workbook.read(name)) for name in workbook.namelist()]
        updated = []
        for name, data in entries:
            if name == 'xl/_rels/workbook.xml.rels':
                data = data.replace(b'Target="/xl/worksheets/sheet1.xml"',
                                    b'TargetMode="External" Target="https://preview.invalid/workbook"')
            updated.append((name, data))
        preview = ingest(upload('partial.xlsx', zipped(updated)))['office_preview']
        self.assertTrue(preview['partial'])
        self.assertEqual([page['title'] for page in preview['pages']], ['Details'])
        self.assertNotIn('preview.invalid', json.dumps(preview))

    def test_preview_requires_attachments_and_invalid_preview_falls_back(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(directory)
            try:
                cid = store.new_conversation()
                with TestClient(create_app(store, demo=True)) as client:
                    data = upload('plan.docx', word())
                    self.assertIn(client.post('/api/attachments/document', json=data).status_code, (401, 403))
                    csrf = client.post('/api/login', json={'password': store.password}).json()['csrf']
                    headers = {'X-CSRF-Token': csrf}
                    document = client.post('/api/attachments/document', json=data, headers=headers).json()
                    office = document.pop('office_preview')
                    office['pages'][0]['blocks'][0]['script'] = 'bad field'
                    msg = {'conversation': cid, 'question': 'Read this', 'documents': [document],
                           'attachments': [{'name': document['name'], 'size': document['size'], 'office_preview': office}]}
                    result = client.post('/api/chat', json=msg, headers=headers)
                    self.assertEqual(result.status_code, 200)
                    self.assertIn('"event": "done"', result.text)
                    saved = client.get(f'/api/conversations/{cid}').json()['turns'][0]
                    self.assertNotIn('office_preview', saved['usage']['attachments'][0])
                    del office['pages'][0]['blocks'][0]['script']
                    msg['question'] = 'Read this verified preview'
                    result = client.post('/api/chat', json=msg, headers=headers)
                    self.assertIn('"event": "done"', result.text)
                    saved = client.get(f'/api/conversations/{cid}').json()['turns'][-1]
                    self.assertEqual(saved['usage']['attachments'][0]['office_preview'], office)
                    self.assertNotIn('office_preview', json.dumps(saved['messages']))
            finally:
                store.db.close()
