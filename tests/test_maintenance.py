import asyncio
import httpx
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import closing
from unittest.mock import patch
from fastapi.testclient import TestClient
from starlette.requests import Request
from app.documents import save
from app.database import driver
from app.maintenance import preview,apply
from test_app import Store,create_app


class MaintenanceTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.store=Store(self.temp.name)
    def tearDown(self):
        if hasattr(self, "workspaces"):
            self.workspaces.close()
        self.store.db.close();self.temp.cleanup()
    def document(self,cid,name):
        return save(self.store,cid,[{"name":name,"text":"owned attachment evidence","size":25,"kind":"text","notice":""}])[0]["id"]

    def test_only_unreferenced_orphans_expired_cache_and_old_rotated_log_are_removed(self):
        live=self.store.new_conversation()
        protected=self.document(live,"live.txt")
        orphan=self.document("deleted-chat","orphan.txt")
        referenced=self.document("old-chat","referenced.txt")
        revision=self.document("edited-chat","revision.txt")
        self.store.save_turn(live,[{"role":"user","content":"Saved reference "+referenced}])
        self.store.execute("INSERT INTO conversation_revisions(conversation,encrypted,created) VALUES (?,?,?)",
            ("edited-chat",self.store.cipher.encrypt(b"snapshot").decode(),time.time()))
        for ident,expires in (("expired",time.time()-1),("fresh",time.time()+300)):
            self.store.execute("INSERT INTO evidence_cache VALUES (?,?,?,?)",
                (ident,self.store.cipher.encrypt(b"{}").decode(),time.time(),expires))
        log=self.store.directory/"requests.jsonl.1";log.write_text("old diagnostic")
        os.utime(log,(time.time()-8*86400,time.time()-8*86400))
        backup=self.store.directory/"before-encryption.backup";backup.write_bytes(b"synthetic protected backup")
        plan=preview(self.store)
        self.assertEqual([r["id"] for r in plan["documents"]],[orphan])
        self.assertEqual(apply(self.store,plan["fingerprint"]),{"documents":1,"expired_cache":1,"logs":1,"skipped_logs":0})
        remaining={r["id"] for r in self.store.rows("SELECT id FROM documents")}
        self.assertEqual(remaining,{protected,referenced,revision})
        self.assertTrue(backup.exists());self.assertFalse(log.exists())
        self.assertEqual(self.store.rows("SELECT id FROM evidence_cache")[0]["id"],"fresh")
        self.assertEqual(len(self.store.history(live)),1)

    def test_changed_dependencies_reject_cleanup_before_any_delete(self):
        self.document("restored-chat","keep.txt")
        plan=preview(self.store)
        self.store.execute("INSERT INTO conversations VALUES (?,?,?)",("restored-chat","Restored",time.time()))
        with self.assertRaisesRegex(ValueError,"dependencies changed"):apply(self.store,plan["fingerprint"])
        self.assertEqual(self.store.rows("SELECT count(*) AS n FROM documents")[0]["n"],1)

    def test_cleanup_recheck_and_delete_exclude_concurrent_database_writes(self):
        orphan = self.document("restored-chat", "orphan.txt")
        plan = preview(self.store)
        attempted = []
        with closing(Store(self.temp.name).db) as other:
            other.execute("PRAGMA busy_timeout=0")

            def recheck(store):
                current = preview(store)
                try:
                    with other:
                        other.execute("INSERT INTO conversations VALUES (?,?,?)",
                                      ("restored-chat", "Restored", time.time()))
                except driver.OperationalError as exc:
                    self.assertIn("locked", str(exc))
                    attempted.append("locked")
                else:
                    attempted.append("restored")
                return current

            with patch("app.maintenance.preview", side_effect=recheck):
                apply(self.store, plan["fingerprint"])
            restored = other.execute("SELECT id FROM conversations WHERE id='restored-chat'").fetchone()
            document = other.execute("SELECT id FROM documents WHERE id=?", (orphan,)).fetchone()
            self.assertFalse(restored and not document, "A restored chat lost its attachment")
        self.assertEqual(attempted, ["locked"])

    def test_process_interruption_rolls_back_cleanup_and_rechecks_new_references(self):
        cid = self.store.new_conversation()
        attached = self.document("old-chat", "referenced.txt")
        orphan = self.document("other-chat", "temporarily-orphaned.txt")
        self.store.save_turn(cid, [{"role": "user", "content": f"Saved attachment {attached}"}])
        plan = preview(self.store)
        self.assertEqual([entry["id"] for entry in plan["documents"]], [orphan])
        script = """
import os, sys
from app.maintenance import apply
from app.store import Store
store = Store(sys.argv[1])
store.db.create_function("interrupt_cleanup", 0, lambda: os._exit(73))
store.db.execute("CREATE TEMP TRIGGER interrupt AFTER DELETE ON documents BEGIN SELECT interrupt_cleanup(); END")
apply(store, sys.argv[2])
"""
        result = subprocess.run([sys.executable, "-c", script, self.temp.name, plan["fingerprint"]],
            cwd=Path(__file__).resolve().parents[1], capture_output=True, timeout=25)
        self.assertEqual(result.returncode, 73, result.stderr)
        self.store.db.close()
        self.store = Store(self.temp.name)
        self.assertEqual({row["id"] for row in self.store.rows("SELECT id FROM documents")}, {orphan, attached})
        self.store.save_turn(cid, [{"role": "user", "content": f"Restored attachment {orphan}"}])
        with self.assertRaisesRegex(ValueError, "dependencies changed"):
            apply(self.store, plan["fingerprint"])
        fresh = preview(self.store)
        self.assertEqual(fresh["documents"], [])
        self.assertEqual(apply(self.store, fresh["fingerprint"])["documents"], 0)
        self.assertEqual({row["id"] for row in self.store.rows("SELECT id FROM documents")}, {orphan, attached})

    def test_http_review_expiry_and_viewer_access(self):
        with TestClient(create_app(self.store)) as client:
            csrf=client.post("/api/login",json={"password":self.store.password}).json()["csrf"]
            headers={"X-CSRF-Token":csrf}
            self.assertEqual(client.post("/api/maintenance/cleanup",headers=headers,json={"fingerprint":"not-reviewed"}).status_code,400)
            plan=client.get("/api/maintenance").json()
            self.assertEqual(client.post("/api/maintenance/cleanup",headers=headers,json={"fingerprint":plan["fingerprint"]}).status_code,200)
            self.assertEqual(client.post("/api/maintenance/cleanup",headers=headers,json={"fingerprint":plan["fingerprint"]}).status_code,400)
            grant=client.post("/api/access/grants",headers=headers,json={"name":"Read only","role":"viewer"}).json()
            client.post("/api/access/login",json={"role":"viewer","code":grant["code"]})
            self.assertEqual(client.get("/api/maintenance").status_code,403)

    def test_cleanup_revocation_after_request_body_preserves_reviewed_records(self):
        asyncio.run(self.cleanup_race(revoke=True))

    def test_two_confirmations_can_only_consume_reviewed_cleanup_once(self):
        asyncio.run(self.cleanup_race(revoke=False))

    async def cleanup_race(self, *, revoke):
        app = create_app(self.store)
        self.workspaces = app.state.workspaces
        transport = httpx.ASGITransport(app=app)
        async with (httpx.AsyncClient(transport=transport, base_url="http://testserver") as owner,
                    httpx.AsyncClient(transport=transport, base_url="http://testserver") as developer):
            owner_login = await owner.post("/api/login", json={"password": self.store.password})
            owner_headers = {"X-CSRF-Token": owner_login.json()["csrf"]}
            issued = await owner.post("/api/access/grants", headers=owner_headers,
                                      json={"name": "Fixture developer", "role": "developer"})
            grant = issued.json()
            login = await developer.post("/api/access/login", json={"role": "developer", "code": grant["code"]})
            headers = {"X-CSRF-Token": login.json()["csrf"]}
            personal, _ = app.state.workspaces.select(grant["id"])
            personal.execute("INSERT INTO evidence_cache VALUES (?,?,?,?)",
                             ("expired", personal.cipher.encrypt(b"{}").decode(), time.time() - 2, time.time() - 1))
            plan = (await developer.get("/api/maintenance")).json()
            original_json = Request.json
            reached, resume = asyncio.Event(), asyncio.Event()
            arrivals = 0
            expected = 1 if revoke else 2

            async def gated_json(request):
                nonlocal arrivals
                body = await original_json(request)
                if request.url.path == "/api/maintenance/cleanup":
                    arrivals += 1
                    if arrivals == expected:
                        reached.set()
                    await asyncio.wait_for(resume.wait(), 5)
                return body

            with patch.object(Request, "json", gated_json):
                confirmations = [asyncio.create_task(developer.post("/api/maintenance/cleanup", headers=headers,
                                 json={"fingerprint": plan["fingerprint"]})) for _ in range(expected)]
                try:
                    await asyncio.wait_for(reached.wait(), 5)
                    if revoke:
                        result = await owner.delete(f"/api/access/grants/{grant['id']}", headers=owner_headers)
                        self.assertEqual(result.status_code, 200)
                finally:
                    resume.set()
                    results = await asyncio.wait_for(asyncio.gather(*confirmations), 5)
            records = personal.rows("SELECT id FROM evidence_cache WHERE id='expired'")
            if revoke:
                self.assertEqual(results[0].status_code, 403)
                self.assertTrue(records)
            else:
                self.assertEqual(sorted(result.status_code for result in results), [200, 400])
                finished = next(result for result in results if result.status_code == 200)
                self.assertEqual(finished.json()["removed"]["expired_cache"], 1)
                self.assertFalse(records)
