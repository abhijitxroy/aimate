import asyncio
import base64
import io
import json
import tempfile
import unittest
import zipfile
from unittest.mock import patch
import httpx
from PIL import Image
from fastapi.testclient import TestClient
from app.documents import ingest,save,read
from app.private_chat import PrivateChat
from app.store import Store
from app.attachment_limits import document_bytes
from app.attachments import decode_file
from test_app import create_app


def item(name,data):
    return {"name":name,"data":base64.b64encode(data).decode()}


def zipped(entries,compression=zipfile.ZIP_STORED):
    stream=io.BytesIO()
    with zipfile.ZipFile(stream,"w",compression=compression) as file:
        for name,value in entries: file.writestr(name,value)
    return stream.getvalue()


class DocumentTests(unittest.TestCase):
    def test_failed_second_insert_rolls_back_request_batch_and_allows_retry(self):
        async def answer(*args, **kwargs):
            yield {"event": "done"}

        with tempfile.TemporaryDirectory() as directory:
            store = Store(directory)
            try:
                cid = store.new_conversation()
                existing = {"name": "existing.txt", "size": 4, "text": "old!", "kind": "text", "notice": ""}
                save(store, cid, [existing])
                documents = [existing, {**existing, "name": "first.txt"}, {**existing, "name": "second.txt"}]
                payload = {"conversation": cid, "question": "Summarize the notes", "documents": documents,
                           "attachments": [{"name": item["name"], "size": item["size"]} for item in documents]}
                store.execute("""CREATE TRIGGER fixture_second_insert BEFORE INSERT ON documents
                    WHEN NEW.name='second.txt' BEGIN SELECT RAISE(ABORT,'fixture write failure'); END""")
                with (TestClient(create_app(store, demo=False), raise_server_exceptions=False) as client,
                      patch("app.main.run_turn", answer)):
                    login = client.post("/api/login", json={"password": store.password})
                    client.headers["X-CSRF-Token"] = login.json()["csrf"]
                    self.assertEqual(client.post("/api/chat", json=payload).status_code, 500)
                    self.assertEqual(store.rows("SELECT name FROM documents"), [{"name": "existing.txt"}])
                    store.execute("DROP TRIGGER fixture_second_insert")
                    for _ in range(2):
                        self.assertIn('"event": "done"', client.post("/api/chat", json=payload).text)
                    self.assertEqual([row["name"] for row in store.rows("SELECT name FROM documents ORDER BY name")],
                                     ["existing.txt", "first.txt", "second.txt"])
            finally:
                store.db.close()

    def test_malformed_conversation_identifiers_are_rejected_before_attachment_writes(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(directory)
            try:
                attachment = {"name": "notes.txt", "size": 5}
                payload = {"question": "Summarize the notes", "attachments": [attachment],
                           "documents": [{**attachment, "text": "notes", "kind": "text", "notice": ""}]}
                with TestClient(create_app(store, demo=False)) as client:
                    login = client.post("/api/login", json={"password": store.password})
                    client.headers["X-CSRF-Token"] = login.json()["csrf"]
                    for value in ([], {}, None, False, 17, "", "wrong", "f" * 31, "private-"):
                        with self.subTest(value=value):
                            response = client.post("/api/chat", json={**payload, "conversation": value})
                            self.assertEqual(response.status_code, 400)
                            self.assertEqual(response.json()["detail"], "Invalid conversation identifier.")
                for table in ("documents", "conversations", "turns"):
                    self.assertFalse(store.rows(f"SELECT 1 FROM {table}"))
            finally:
                store.db.close()

    def test_rejected_concurrent_chats_do_not_save_attachments(self):
        async def exercise(store):
            active = 0
            ready, release = asyncio.Event(), asyncio.Event()

            async def answer(*args, **kwargs):
                nonlocal active
                active += 1
                if active == 3:
                    ready.set()
                await release.wait()
                yield {"event": "done"}

            transport = httpx.ASGITransport(app=create_app(store, demo=False))
            async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
                login = await client.post("/api/login", json={"password": store.password})
                client.headers["X-CSRF-Token"] = login.json()["csrf"]
                chats = [store.new_conversation() for _ in range(4)]
                attachment = {"name": "notes.txt", "size": 5}
                payload = {"question": "Summarize the notes", "attachments": [attachment],
                           "documents": [{**attachment, "text": "notes", "kind": "text", "notice": ""}]}

                async def request(cid, body):
                    return await client.post("/api/chat", json={"conversation": cid, **body})

                with patch("app.main.run_turn", answer):
                    running = [asyncio.create_task(request(cid, {"question": "Existing reply"})) for cid in chats[:3]]
                    try:
                        await asyncio.wait_for(ready.wait(), timeout=5)
                        self.assertEqual((await request(chats[0], payload)).status_code, 409)
                        self.assertEqual((await request(chats[3], payload)).status_code, 429)
                        self.assertEqual(store.rows("SELECT id FROM documents"), [])
                    finally:
                        release.set()
                        await asyncio.gather(*running)
                    response = await request(chats[3], payload)
                    self.assertIn('"event": "done"', response.text)
                    self.assertEqual(store.rows("SELECT conversation,name FROM documents"),
                                     [{"conversation": chats[3], "name": "notes.txt"}])
                    invalid = {**payload, "documents": [{**payload["documents"][0], "kind": "invalid"}]}
                    self.assertEqual((await request(chats[3], invalid)).status_code, 400)
                    self.assertIn('"event": "done"', (await request(chats[3], payload)).text)

        with tempfile.TemporaryDirectory() as directory:
            store = Store(directory)
            try:
                asyncio.run(exercise(store))
            finally:
                store.db.close()

    def test_chunked_chat_body_is_bounded_without_content_length(self):
        async def exercise(store):
            transport = httpx.ASGITransport(app=create_app(store, demo=False))
            async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
                login = await client.post("/api/login", json={"password": store.password})
                client.headers["X-CSRF-Token"] = login.json()["csrf"]
                cid = store.new_conversation()

                async def chunks():
                    yield b'{"conversation":"' + cid.encode() + b'","question":"'
                    yield b"a" * 180
                    yield b"b" * 180
                    return

                with patch("app.main.CHAT_BODY_LIMIT", 300):
                    response = await client.post("/api/chat", content=chunks(),
                                                 headers={"Content-Type": "application/json"})
                self.assertNotIn("Content-Length", response.request.headers)
                self.assertEqual(response.status_code, 413)
                self.assertEqual(store.rows("SELECT id FROM documents"), [])

        with tempfile.TemporaryDirectory() as directory:
            store = Store(directory)
            try:
                asyncio.run(exercise(store))
            finally:
                store.db.close()

    def test_larger_document_http_upload_encrypted_storage_and_legacy_limit(self):
        raw=zipped([("word/document.xml",'<document><t>Large upload evidence</t></document>'),
                    ("word/media/one.bin",b"x"*(3*1024*1024)),
                    ("word/media/two.bin",b"x"*(3*1024*1024))])
        with tempfile.TemporaryDirectory() as directory:
            store=Store(directory)
            with TestClient(create_app(store)) as client:
                csrf=client.post("/api/login",json={"password":store.password}).json()["csrf"]
                headers={"X-CSRF-Token":csrf}
                self.assertEqual(client.get("/api/state").json()["attachment_limits"]["document_bytes"],20*1024*1024)
                response=client.post("/api/attachments/document",headers=headers,json=item("large.docx",raw))
                self.assertEqual(response.status_code,200,response.text)
                document=response.json()
                cid=store.new_conversation()
                manifest=save(store,cid,[document])
                self.assertIn("Large upload evidence",read(store,cid,{"id":manifest[0]["id"]})["text"])
                with patch.dict("os.environ",{"AIMATE_LARGE_UPLOADS_ENABLED":"0"}):
                    self.assertEqual(document_bytes(),4*1024*1024)
                    self.assertEqual(client.get("/api/state").json()["attachment_limits"]["document_bytes"],4*1024*1024)
                    self.assertEqual(client.post("/api/attachments/document",headers=headers,json=item("large.docx",raw)).status_code,413)
            store.db.close()
        with self.assertRaisesRegex(ValueError,"20 MB"):
            decode_file(item("too-large.txt",b"x"*(20*1024*1024+1)),document_bytes())

    def test_zip_validates_paths_bombs_and_binary_entries_before_reading(self):
        text=ingest(item("demo.zip",zipped([("src/app.py","print('hello')"),("binary.dat",b"\xff\0")])))
        self.assertIn("print('hello')",text["text"])
        self.assertIn("Binary entry",text["text"])
        for entries in [[("../secret.txt","x")],[("C:/file","x")],[("a","x"),("A","x")]]:
            with self.assertRaisesRegex(ValueError,"unsafe"): ingest(item("bad.zip",zipped(entries)))
        with self.assertRaisesRegex(ValueError,"compression-ratio"):
            ingest(item("bomb.zip",zipped([("huge","x"*100000)],zipfile.ZIP_DEFLATED)))
        with self.assertRaisesRegex(ValueError,"500"):
            ingest(item("many.zip",zipped([(str(n),"x") for n in range(501)])))

    def test_office_xml_and_scanned_pdf_rasterization(self):
        office=ingest(item("note.docx",zipped([("word/document.xml",
            '<w:document xmlns:w="urn:word"><w:p><w:t>Office note</w:t></w:p></w:document>')])))
        self.assertEqual(office["text"],"File: word/document.xml\nOffice note")
        sheet=ingest(item("sheet.xlsx",zipped([
            ("xl/sharedStrings.xml",'<sst><si><t>Meaningful</t></si></sst>'),
            ("xl/worksheets/sheet1.xml",'<worksheet><row><c r="A1" t="s"><v>0</v></c><c r="B1"><v>42</v></c></row></worksheet>')])))
        self.assertIn("A1=Meaningful | B1=42",sheet["text"])
        with self.assertRaisesRegex(ValueError,"entities"):
            ingest(item("bad.docx",zipped([("word/document.xml",'<!DOCTYPE x [<!ENTITY x "bad">]><x/>')])))
        image=Image.new("RGB",(320,200),"white")
        raw=io.BytesIO();image.save(raw,"PDF")
        scan=ingest(item("scan.pdf",raw.getvalue()))
        self.assertEqual(len(scan["images"]),1)
        self.assertIn("vision",scan["notice"])
        with self.assertRaises(ValueError): ingest(item("bad.pdf",b"not a pdf"))

    def test_large_text_encrypted_paging_search_reopen_and_private_isolation(self):
        with tempfile.TemporaryDirectory() as directory:
            store=Store(directory)
            cid=store.new_conversation()
            doc=ingest(item("log.txt",("start\n"+"evidence\n"*10000+"needle-last").encode()))
            manifest=save(store,cid,[{k:doc[k] for k in ("name","text","size","kind","notice")}])
            ident=manifest[0]["id"]
            self.assertNotIn("needle-last",str(store.rows("SELECT encrypted FROM documents")))
            first=read(store,cid,{"id":ident})
            self.assertFalse(first["complete"])
            found=read(store,cid,{"id":ident,"search":"needle-last"})
            self.assertIn("needle-last",found["text"])
            with self.assertRaises(ValueError): read(store,store.new_conversation(),{"id":ident})
            private=PrivateChat(store,"private")
            secret=save(private,"private",[{"name":"secret.txt","text":"private-only","size":12,"kind":"text","notice":""}])
            self.assertEqual(read(private,"private",{"id":secret[0]["id"]})["text"],"private-only")
            self.assertEqual(store.rows("SELECT count(*) AS n FROM documents")[0]["n"],1)
            store.db.close()
            store=Store(directory)
            self.assertIn("needle-last",read(store,cid,{"id":ident,"search":"needle-last"})["text"])
            store.db.close()

    def test_document_http_validation_and_unsupported_binary_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            store=Store(directory)
            with TestClient(create_app(store)) as client:
                csrf=client.post("/api/login",json={"password":store.password}).json()["csrf"]
                headers={"X-CSRF-Token":csrf}
                self.assertEqual(client.post("/api/attachments/document",headers=headers,json=item("bad.zip",b"bad")).status_code,400)
                response=client.post("/api/attachments/document",headers=headers,json=item("file.bin",b"\xff\0"))
                self.assertEqual(response.status_code,200)
                self.assertIn("Metadata only",response.json()["notice"])
                too_big={"name":"big","data":"a"*(28*1024*1024)}
                rejected=client.post("/api/attachments/document",headers=headers,json=too_big)
                self.assertEqual(rejected.status_code,413)
                self.assertIn("20 MB",rejected.json()["detail"])
            store.db.close()
