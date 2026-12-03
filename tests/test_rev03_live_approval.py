"""Fixture-only coverage of the live-validation boundary. No real adapters are called."""
import asyncio
import base64
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, redirect_stderr, redirect_stdout
from copy import deepcopy
from datetime import datetime, timezone
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
from threading import Barrier
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from tools.rev03_live_validation import approval, lab


CLOCK = datetime(2026, 12, 3, tzinfo=timezone.utc)
SHEET = b"# Fixture\n\nExecution: APPROVED\nApproval revision: 1\n"
HEAD, BASE, TARGET = "a" * 40, "b" * 40, "c" * 40


def complete_month():
    return {"month": "2026-12", "budget": {"mode": "stop", "monthly_usd": 1}, "budget_status": "reached",
            "estimated_usd": 1.25, "cost_coverage": "complete", "unpriced_requests": 0, "missing_usage_calls": 0}


def route(name):
    model = {"A": "us.anthropic.fixture", "B": "gemini-fixture", "C": "fixture-responses",
             "G": "us.openai.fixture"}[name]
    label = f"fixture-{name}"
    profile = {"id": label, "name": label, "scope": "non-intel", "ai": {"provider": approval.ROUTES[name],
                                                                          "model": model}}
    if name == "A":
        profile["ai"].update(region="us-east-2", api_key="synthetic-credential")
    owner = "Fixture owner"
    attempts = {"A": 8, "B": 3, "C": 2, "G": 1}[name]
    result = dict(provider=approval.ROUTES[name], model=model, account_alias=label, owner=owner, profile_id=label,
                  endpoint="https://bedrock-runtime.us-east-2.amazonaws.com" if name == "A" else "https://example.com",
                  region="us-east-2", binding_sha256=approval.digest([label, "non-intel", profile["ai"], None, label, owner]),
                  attempts=attempts, allocation_usd_micros=100_000 if name != "C" else 0, max_input_bytes=108_000,
                  max_output_tokens=8192 if name != "C" else None, operator_controls="Fixture envelope",
                  quota=dict(source="Fixture quota", observed_at="2026-12-02T00:00:00Z",
                             resets_at="2026-12-04T00:00:00Z", valid_until="2026-12-03T20:00:00Z",
                             remaining_attempts=attempts, unit="bounded-attempts", certain=True))
    result["pricing"] = None if name == "C" else dict(source="Fixture rates", observed_at="2026-12-02T00:00:00Z",
                  valid_until="2026-12-03T20:00:00Z", rates_usd_micros_per_million=dict.fromkeys(approval.COUNTERS, 1000),
                  token_bounds=dict.fromkeys(approval.COUNTERS, 108_000), minimum_exposure_usd_micros=500,
                  extra_exposure_usd_micros=100)
    return result, profile


def scope(scenario):
    pull = 1 if scenario == "S" else 2
    path = "src/fixture.py"
    return dict(repo="team/repo", pull=pull, url=f"https://github.com/team/repo/pull/{pull}",
                github_api="https://api.github.com", classification="public-non-sensitive", processing_scope="pinned-pr-only",
                max_files=2, max_raw_bytes=300, max_source_bytes=200, max_packet_bytes=2000,
                allow=["src/*"], exclude=["*.env"], chat_id=scenario, snapshot_sha256="d" * 64,
                destinations=["A", "C" if scenario == "S" else "B"],
                manifest=dict(head=HEAD, base=BASE, target_base=TARGET, changed_files=1,
                              manifest=[{"page": 1, "files": [{"path": path, "status": "added",
                                                             "sources": [{"path": path, "ref": HEAD}]}]}]),
                sources=[dict(path=path, commit=HEAD, blob_sha="e" * 40, raw_sha256="f" * 64, bytes=126)])


def signed_data():
    return dict(authorized=True, schema=1, revision=1, approval_document_sha256=sha256(SHEET).hexdigest(),
                approver="Fixture signer", approved_at="2026-12-02T00:00:00Z", expires_at="2026-12-03T20:00:00Z",
                checkout_commit=HEAD, workspace={"name": "fixture", "key_sha256": "a" * 64},
                pilot=dict(attempts=13, scenario_attempts={"E": 0, "P": 3, "S": 3, "M": 0, "L": 7},
                           usd_ceiling_micros=200_000, usage_policy="retain-full-reservation", evidence_retention="Fixture log"),
                sources={key: scope(key) for key in ("S", "L")},
                providers={key: route(key)[0] for key in "ABC"}, diagnostic=None)


class SignedFixture:
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.signer = Ed25519PrivateKey.generate()
        (self.root / "authority.pub").write_bytes(self.signer.public_key().public_bytes_raw())
        (self.root / "APPROVAL.md").write_bytes(SHEET)
        self.data = signed_data()

    def sign(self):
        raw = approval.encode(self.data) + b"\n"
        (self.root / "approval.json").write_bytes(raw)
        (self.root / "approval.sig").write_bytes(self.signer.sign(raw))


class ManifestTests(SignedFixture, unittest.TestCase):
    def test_checked_in_approval_is_canonical_and_unauthorized(self):
        doc = Path(__file__).resolve().parents[1] / "docs" / "rev03-live-validation"
        raw = (doc / "approval.json").read_bytes()
        data = json.loads(raw)
        self.assertEqual(raw, approval.encode(data) + b"\n")
        self.assertIs(data["authorized"], False)
        self.assertEqual(data["approval_document_sha256"], sha256((doc / "APPROVAL.md").read_bytes()).hexdigest())

    def test_missing_unapproved_and_modified_file(self):
        with self.assertRaises(approval.Blocked):
            approval.load(self.root, CLOCK)
        self.data["authorized"] = False
        self.sign()
        with self.assertRaisesRegex(approval.Blocked, "UNAPPROVED"):
            approval.load(self.root, CLOCK)
        self.data["authorized"] = True
        self.sign()
        self.assertEqual(approval.load(self.root, CLOCK)[0], self.data)
        raw = (self.root / "approval.json").read_bytes()
        (self.root / "approval.json").write_bytes(raw.replace(b'"revision":1', b'"revision":2'))
        with self.assertRaises(approval.Blocked):
            approval.load(self.root, CLOCK)
        self.data["revision"] = 2
        self.sign()
        with self.assertRaises(approval.Blocked):
            approval.load(self.root, CLOCK)
        self.data["revision"] = 1
        self.sign()
        (self.root / "APPROVAL.md").write_bytes(SHEET + b"Edited")
        with self.assertRaises(approval.Blocked):
            approval.load(self.root, CLOCK)

    def test_signed_quota_missing_uncertain_or_expired_blocks(self):
        quota = self.data["providers"]["C"]["quota"]
        for key, value in (("certain", False), ("source", "unknown"), ("remaining_attempts", 1),
                           ("valid_until", "2026-12-02T23:59:00Z"), ("resets_at", "2026-12-02T23:59:00Z")):
            with self.subTest(key=key), patch.dict(quota, {key: value}):
                self.sign()
                with self.assertRaises(approval.Blocked):
                    approval.load(self.root, CLOCK)

    def test_conflicting_human_approval_markers_fail_even_if_signed(self):
        sheet = SHEET + b"Execution: UNAPPROVED\n"
        (self.root / "APPROVAL.md").write_bytes(sheet)
        self.data["approval_document_sha256"] = sha256(sheet).hexdigest()
        self.sign()
        with self.assertRaises(approval.Blocked):
            approval.load(self.root, CLOCK)

    def test_exclusions_out_of_scope_and_source_limits_block(self):
        target = self.data["sources"]["S"]
        for change in ({"allow": ["other/*"]}, {"exclude": ["SRC/FIXTURE.PY"]}, {"max_source_bytes": 100},
                       {"max_raw_bytes": 125, "max_source_bytes": 125}, {"max_files": 0}):
            with self.subTest(change=change), patch.dict(target, change):
                self.sign()
                with self.assertRaises(approval.Blocked):
                    approval.load(self.root, CLOCK)

    def test_flags_cannot_authorize(self):
        with redirect_stderr(io.StringIO()), patch.object(lab, "protected_root", return_value=self.root):
            for flags in (["S", "--live-approved"], ["S", "--max-calls", "57"], ["P", "A", "--lab", "other"]):
                with self.assertRaises(SystemExit):
                    lab.main(flags)
            with self.assertRaises(approval.Blocked):
                lab.main(["P", "A"])


@unittest.skipUnless(os.name == "nt", "Windows DPAPI ledger")
class LedgerTests(SignedFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.sign()
        self.ledger = approval.Ledger(self.root, lambda: CLOCK)
        self.ledger.enroll()
        self.ledger.mark("E:S")
        self.ledger.mark("E:L")

    def complete(self, slot):
        self.ledger.reserve(slot)
        self.ledger.finish(slot, {"input_tokens": 4, "output_tokens": 2}, "returned")
        if slot.startswith(("S:", "L:")):
            self.ledger.confirm_checkpoint(slot)

    def complete_small(self):
        for slot in approval.SLOTS:
            if slot.startswith(("P:", "S:")):
                self.complete(slot)
        self.ledger.mark("S:complete")

    def test_full_pilot_and_resume(self):
        for slot in approval.SLOTS:
            if slot == "S:review:A":
                self.ledger.admit("S", None)
            if slot == "L:review:1:A":
                self.ledger.mark("S:complete")
                self.ledger.record_monthly_budget(complete_month())
            if slot == "L:synthesis":
                self.ledger.mark("L:paused")
                self.ledger = approval.Ledger(self.root, lambda: CLOCK)
                self.ledger.admit("L-resume", None)
                self.assertEqual(len(self.ledger.inspect()["attempts"]), 12)
            self.complete(slot)
        self.assertEqual(len(self.ledger.inspect()["attempts"]), 13)
        for slot in ("L:synthesis", "S:other", "G"):
            with self.assertRaises(approval.Blocked):
                self.ledger.reserve(slot)

    def test_monthly_gate_rejects_incomplete_or_invalid_data_and_revokes_older_receipt(self):
        self.complete_small()
        valid = complete_month()
        self.assertEqual(self.ledger.record_monthly_budget(valid), valid)
        self.ledger.admit("L-pause", None)
        bad = {
            "disabled": {**valid, "budget_status": "disabled"},
            "warn": {**valid, "budget": {"mode": "warn", "monthly_usd": 1}},
            "no budget": {k: v for k, v in valid.items() if k != "budget"},
            "threshold missing": {**valid, "budget": {"mode": "stop"}},
            "threshold zero": {**valid, "budget": {"mode": "stop", "monthly_usd": 0}},
            "threshold infinity": {**valid, "budget": {"mode": "stop", "monthly_usd": float("inf")}},
            "threshold higher": {**valid, "budget": {"mode": "stop", "monthly_usd": 2}},
            "subtotal missing": {k: v for k, v in valid.items() if k != "estimated_usd"},
            "subtotal zero": {**valid, "estimated_usd": 0},
            "subtotal nan": {**valid, "estimated_usd": float("nan")},
            "coverage": {**valid, "cost_coverage": "partial"},
            "unpriced": {**valid, "unpriced_requests": 1},
            "missing calls": {**valid, "missing_usage_calls": 1},
            "missing counter": {k: v for k, v in valid.items() if k != "missing_usage_calls"},
            "wrong month": {**valid, "month": "2026-11"},
        }
        for name, measured in bad.items():
            with self.subTest(name=name):
                self.ledger.record_monthly_budget(valid)
                with self.assertRaises(approval.Blocked):
                    self.ledger.record_monthly_budget(measured)
                self.assertIsNone(self.ledger.inspect()["monthly_budget_receipt"])
                for action in ("L-pause", "L-resume"):
                    with self.assertRaises(approval.Blocked):
                        self.ledger.admit(action, None)
                self.assertEqual(len(self.ledger.inspect()["attempts"]), 6)
        self.ledger.record_monthly_budget(valid)
        self.ledger.admit("L-pause", None)

    def test_verified_monthly_receipt_survives_separate_process_and_legacy_marker_is_ignored(self):
        self.complete_small()
        for marker in ("M:observed", "M:verified", "monthly_budget_receipt"):
            with self.assertRaisesRegex(approval.Blocked, "Unrecognized"):
                self.ledger.mark(marker)
        with self.ledger.transaction() as (db, key, state):
            state["milestones"].append("M:observed")
            self.ledger._save(db, key, state)
        with self.assertRaisesRegex(approval.Blocked, "current-month M receipt"):
            self.ledger.admit("L-pause", None)
        self.ledger.record_monthly_budget(complete_month())
        script = """
from datetime import datetime, timezone
from pathlib import Path
import sys
from tools.rev03_live_validation.approval import Ledger
ledger = Ledger(Path(sys.argv[1]), lambda: datetime(2026, 12, 3, tzinfo=timezone.utc))
ledger.admit('L-pause', None)
assert ledger.inspect()['monthly_budget_receipt']['estimated_usd'] == 1.25
assert len(ledger.inspect()['attempts']) == 6
"""
        result = subprocess.run([sys.executable, "-c", script, str(self.root)], timeout=20, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        for slot in list(approval.SLOTS)[6:-1]:
            self.complete(slot)
        self.ledger.mark("L:paused")
        with self.assertRaises(approval.Blocked):
            self.ledger.record_monthly_budget({**complete_month(), "cost_coverage": "partial"})
        with self.assertRaisesRegex(approval.Blocked, "current-month M receipt"):
            self.ledger.admit("L-resume", None)
        with self.assertRaisesRegex(approval.Blocked, "current-month M receipt"):
            self.ledger.reserve("L:synthesis")
        self.assertEqual(len(self.ledger.inspect()["attempts"]), 12)

    def test_large_order_requires_validated_checkpoints_before_dispatch(self):
        self.complete_small()
        self.ledger.record_monthly_budget(complete_month())
        inferred = []

        def dispatch(slot):
            self.ledger.reserve(slot)
            inferred.append(slot)
            self.ledger.finish(slot, {}, "returned")

        for prior, blocked in (
            ("L:review:1:A", "L:lead:1"), ("L:review:1:B", "L:lead:1"),
            ("L:lead:1", "L:review:2:A"), ("L:review:2:A", "L:lead:2"),
            ("L:review:2:B", "L:lead:2"), ("L:lead:2", "L:synthesis"),
        ):
            dispatch(prior)
            with self.assertRaisesRegex(approval.Blocked, "preceding stage"):
                dispatch(blocked)
            self.assertNotIn(blocked, inferred)
            self.assertNotIn(blocked, self.ledger.inspect()["attempts"])
            if prior == "L:lead:1":
                with self.assertRaisesRegex(approval.Blocked, "preceding stage"):
                    dispatch("L:review:2:B")
            self.ledger.confirm_checkpoint(prior)
        self.ledger.mark("L:paused")
        dispatch("L:synthesis")
        self.assertEqual(len(inferred), 7)
        self.assertEqual(len(self.ledger.inspect()["attempts"]), 13)

    def test_concurrent_claim_and_second_process_see_the_same_reservation(self):
        gate = Barrier(2)

        def worker(_):
            instance = approval.Ledger(self.root, lambda: CLOCK)
            gate.wait(10)
            try:
                instance.reserve("P:A")
                return True
            except approval.Blocked:
                return False

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(list(pool.map(worker, range(2))), [True, False])
        script = """
from datetime import datetime, timezone
from pathlib import Path
import sys
from tools.rev03_live_validation.approval import Blocked, Ledger
ledger = Ledger(Path(sys.argv[1]), lambda: datetime(2026, 12, 3, tzinfo=timezone.utc))
try:
    ledger.reserve('P:A')
except Blocked:
    assert ledger.inspect()['attempts']['P:A']['status'] == 'unknown'
    sys.exit(73)
raise AssertionError('second process dispatched a reserved slot')
"""
        completed = subprocess.run([sys.executable, "-c", script, str(self.root)], timeout=20, capture_output=True)
        self.assertEqual(completed.returncode, 73, completed.stderr)

    def test_missing_and_corrupt_ledgers_fail_closed(self):
        with closing(sqlite3.connect(self.ledger.database)) as db, db:
            db.execute("UPDATE pilot SET mac=?", ("changed",))
        with self.assertRaisesRegex(approval.Blocked, "integrity"):
            self.ledger.reserve("P:A")
        self.ledger.database.unlink()
        with self.assertRaises(approval.Blocked):
            self.ledger.inspect()
        with self.assertRaises(FileExistsError):
            self.ledger.enroll()

    def test_inflight_partial_failed_cancelled_spend_and_separate_diagnostic(self):
        self.data["providers"]["A"]["allocation_usd_micros"] = 1100
        diagnostic, _ = route("G")
        self.data["diagnostic"] = dict(authorized=True, approval_reference="Separate fixture approval",
                                      usd_ceiling_micros=100_000, route=diagnostic)
        self.sign()
        self.root = self.root / "second"
        self.root.mkdir()
        self.sign()
        (self.root / "authority.pub").write_bytes(self.signer.public_key().public_bytes_raw())
        (self.root / "APPROVAL.md").write_bytes(SHEET)
        ledger = approval.Ledger(self.root, lambda: CLOCK)
        ledger.enroll()
        ledger.mark("E:S")
        ledger.mark("E:L")
        for slot in ("P:A", "P:B", "P:C"):
            ledger.reserve(slot)
            ledger.finish(slot, {"input_tokens": 4}, "returned")
        ledger.reserve("S:review:A")
        ledger.reserve("S:review:C")
        self.assertEqual(ledger.inspect()["attempts"]["S:review:A"]["status"], "unknown")
        ledger.finish("S:review:A", {}, "returned")
        ledger.finish("S:review:C", {}, "returned")
        ledger.confirm_checkpoint("S:review:A")
        ledger.confirm_checkpoint("S:review:C")
        with self.assertRaisesRegex(approval.Blocked, "USD"):
            ledger.reserve("S:lead")
        ledger.reserve("G")
        ledger.finish("G", {"input_tokens": 4}, "failed")
        attempts = ledger.inspect()["attempts"]
        self.assertEqual(attempts["G"]["status"], "failed")
        self.assertEqual(attempts["G"]["coverage"], "partial")
        self.assertIsNone(attempts["G"]["known_estimate_usd_micros"])
        self.assertEqual(attempts["S:review:A"]["reserved_usd_micros"], 532)
        self.assertEqual(attempts["S:review:A"]["coverage"], "unknown")


class DispatchTests(unittest.IsolatedAsyncioTestCase):
    async def test_effective_client_endpoint_mismatch_before_reservation(self):
        expected, profile = route("A")
        receipts = []
        ledger = SimpleNamespace(data={"providers": {"A": expected}}, reserve=receipts.append)
        store = SimpleNamespace(config=lambda: {})

        async def close():
            receipts.append("closed")

        def factory(config):
            return SimpleNamespace(base_url="https://unexpected.example", close=close)

        async def core(store, profile, prompt, system, client, chatgpt, check, *, before_dispatch, **kwargs):
            await client({})
            before_dispatch(None)
            self.fail("Reached dispatch with a mismatched endpoint")

        with self.assertRaisesRegex(approval.Blocked, "resolved endpoint"):
            await lab.metered(ledger, "P:A", expected, core, store, profile, "p", "s", factory, None, lambda: None)
        self.assertEqual(receipts, ["closed"])

    async def test_profile_mismatch_before_provider_and_cancellation_keeps_reservation(self):
        expected, profile = route("A")
        ledger = SimpleNamespace(data={"providers": {"A": expected}}, reserve=lambda x: None, finish=lambda *a: None)
        store = SimpleNamespace(config=lambda: {})
        outbound, finished = [], []

        async def provider(*args, before_dispatch, on_usage, **kwargs):
            before_dispatch(None)
            outbound.append(True)
            raise asyncio.CancelledError

        def finish(*args):
            finished.append(args)

        ledger.finish = finish
        kwargs = ("payload", "system", None, None, lambda: None)
        for key, value in (("id", "bad-profile"), ("name", "other-account"), ("scope", "organization")):
            with patch.dict(profile, {key: value}), self.assertRaises(approval.Blocked):
                await lab.metered(ledger, "P:A", expected, provider, store, profile, *kwargs)
        for key, value in (("model", "wrong-model"), ("region", "us-east-1"), ("api_key", "other-synthetic-key")):
            with patch.dict(profile["ai"], {key: value}), self.assertRaises(approval.Blocked):
                await lab.metered(ledger, "P:A", expected, provider, store, profile, *kwargs)
        self.assertFalse(outbound)
        with self.assertRaises(asyncio.CancelledError):
            await lab.metered(ledger, "P:A", expected, provider, store, profile, *kwargs)
        self.assertEqual(outbound, [True])
        self.assertEqual(finished, [("P:A", {}, "cancelled")])

    def test_changed_pins_manifest_blob_and_packet_limits(self):
        try:
            from app.final_review_batches import encode  # noqa: F401
        except ImportError:
            self.skipTest("requires the isolated PR #14 combination")
        approved = scope("S")
        packet = {**deepcopy(approved["manifest"]), "repo": approved["repo"], "pull": approved["pull"],
                  "sources": deepcopy(approved["sources"]), "coverage": {"complete_pr_read": True}}
        packet["hash"] = approved["snapshot_sha256"] = sha256(json.dumps(packet, sort_keys=True).encode()).hexdigest()
        lab.verify_packet(approved, packet, [], "S")
        for key in ("head", "base", "target_base", "hash", "manifest", "sources"):
            with self.subTest(key=key), patch.dict(packet, {key: [] if isinstance(packet[key], list) else "changed"}):
                with self.assertRaises(approval.Blocked):
                    lab.verify_packet(approved, packet, [], "S")
        packet["sources"][0]["blob_sha"] = "f" * 40
        with self.assertRaises(approval.Blocked):
            lab.verify_packet(approved, packet, [], "S")
        packet["sources"] = approved["sources"]
        packet["unexpected"] = "modified"
        with self.assertRaises(approval.Blocked):
            lab.verify_packet(approved, packet, [], "S")
        del packet["unexpected"]
        with patch.dict(approved, {"max_packet_bytes": 20}), self.assertRaises(approval.Blocked):
            lab.verify_packet(approved, packet, [], "S")

@unittest.skipUnless(os.name == "nt", "Windows DPAPI ledger")
class CombinedPilotTests(SignedFixture, unittest.IsolatedAsyncioTestCase):
    async def test_real_engine_reopens_and_recovers_six_without_dispatch_or_quota_use(self):
        try:
            from app.final_review_batches import encode
        except ImportError:
            self.skipTest("requires the isolated PR #14 and PR #15 combination")
        from app import final_review
        from app.connectors import Services
        from app.final_review_panel import save_preference, put_profile
        from app.final_review_sources import blob_sha
        from app.store import Store
        from app.usage import monthly, save_budget, save_rate
        import httpx

        storage = self.root / "workspace"
        sample = SimpleNamespace(store=Store(storage), head=HEAD, github_allowed=True)
        self.addCleanup(lambda: sample.store.db.close())
        sample.store.save_config({"github": {"url": "https://api.github.com", "repos": ["team/repo"]}, "allow_writes": False})

        def github(config):
            def fetch(request):
                path = request.url.path
                if path.endswith("/files"):
                    return httpx.Response(200, json=sample.manifest)
                if "/pulls/" in path:
                    return httpx.Response(200, json={"head": {"sha": sample.head}, "base": {"sha": BASE},
                                                     "changed_files": len(sample.manifest)})
                if "/compare/" in path:
                    return httpx.Response(200, json={"merge_base_commit": {"sha": BASE}})
                if "/git/commits/" in path:
                    return httpx.Response(200, json={"sha": path.rsplit("/", 1)[-1]}) if sample.github_allowed else httpx.Response(403)
                raw = sample.versions[path.rsplit("/", 1)[-1], request.url.params["ref"]].encode()
                return httpx.Response(200, json={"type": "file", "sha": blob_sha(raw), "encoding": "base64",
                                                "content": base64.b64encode(raw).decode()})

            return Services(config, httpx.MockTransport(fetch))

        large = [{"filename": f"{key}.py", "status": "modified"} for key in "abc"]
        versions = {(row["filename"], commit): ("# " + "x" * 84 + "\r\n") * 112 + "marker = 1\r\n"
                    for row in large for commit in (HEAD, BASE)}
        config = sample.store.config()
        calls, large_stages, oauth_checks = [], [], []
        cr = {"project_id": "fixture-project", "client_email": "fixture@example.com"}
        report = json.dumps({"summary": "Bounded fixture report.", "findings": [], "gaps": ["Runtime was outside scope."]})

        def factory(config):
            async def create(**args):
                calls.append(args["model"])
                prompt = args["messages"][0]["content"]
                if prompt.startswith("{"):
                    data = json.loads(prompt)
                    evidence = data.get("evidence", {})
                    if "batch" in evidence:
                        self.assertEqual(evidence["batch_count"], 2)
                        large_stages.append(("lead" if "independent_reports" in data else "review", evidence["batch"]["id"]))
                    elif "reconciliations" in data:
                        large_stages.append(("synthesis", None))
                return SimpleNamespace(model=args["model"], stop_reason="end_turn",
                                       usage={"input_tokens": 4, "output_tokens": 2},
                                       content=[SimpleNamespace(type="text", text="OK" if args["max_tokens"] == 256 else report)])

            async def close():
                pass

            return SimpleNamespace(messages=SimpleNamespace(create=create), close=close,
                                   base_url=self.data["providers"]["A"]["endpoint"],
                                   url=lambda model: self.data["providers"]["B"]["endpoint"])

        async def responses(self, payload, account):
            calls.append(payload["model"])
            yield {"type": "response.completed", "response": {"status": "completed", "output": [{"type": "message",
                    "content": [{"type": "output_text", "text": report}]}], "usage": {"input_tokens": 4, "output_tokens": 2}}}

        async def token(expected):
            oauth_checks.append(expected)
            return "synthetic-oauth-response"

        chat = SimpleNamespace(status=lambda: {"active": "oauth-fixture", "plan_enabled": True}, access_token=token)
        chat.response_events = lambda payload, account: responses(chat, payload, account)
        for key in "ABC":
            active, profile = route(key)
            account = None
            if key == "B":
                profile["ai"].update(gcp_location="us-central1", gcp_project="fixture-project",
                                     gcp_credentials=json.dumps(cr))
                active.update(region="us-central1", endpoint="https://us-central1-aiplatform.googleapis.com/v1/projects/"
                              "fixture-project/locations/us-central1/publishers/google/models/gemini-fixture:generateContent")
                account = [cr["project_id"], cr["client_email"]]
            if key == "C":
                profile["ai"]["account"] = "oauth-fixture"
                active.update(region="global", endpoint="https://api.openai.com/v1/responses")
                account = "oauth-fixture"
            active["binding_sha256"] = approval.digest([profile["id"], profile["scope"], profile["ai"], account,
                                                        active["account_alias"], active["owner"]])
            self.data["providers"][key] = active
            put_profile(sample.store, profile["id"], {k: v for k, v in profile.items() if k != "id"})

        # Sample fixture source acquisition is deliberately mocked even before approval.
        cases = {"S": ([{"filename": "a.py", "status": "added"}], {("a.py", HEAD): "marker_a = 1\n"}),
                 "L": (large, versions)}
        for scenario, (manifest, source) in cases.items():
            sample.manifest, sample.versions = manifest, source
            services = github(config)
            _, frozen = await final_review.read_manifest(services, "team/repo", self.data["sources"][scenario]["pull"], lambda: None)
            batches = []
            packet = await final_review.collect(services, "team/repo", self.data["sources"][scenario]["pull"], config,
                                                lambda: None, batches_out=batches)
            await services.aclose()
            self.assertEqual(len(batches), 0 if scenario == "S" else 2)
            self.assertLess(len(encode(packet)), 500_000)
            self.data["sources"][scenario].update(manifest=frozen, sources=approval.source_map(packet["sources"]),
                chat_id=sample.store.new_conversation(), snapshot_sha256=packet["hash"], allow=["*.py"],
                max_files=10, max_raw_bytes=200_000, max_source_bytes=100_000, max_packet_bytes=500_000)
        self.sign()
        ledger = approval.Ledger(self.root, lambda: CLOCK)
        ledger.enroll()

        def build(current):
            guarded = lab.Lab(current, sample.store, chat)
            guarded.client, guarded.services = factory, github
            return guarded

        with patch("app.gemini_vertex.credentials", return_value=cr):
            guarded = build(ledger)
            for scenario, case in cases.items():
                sample.manifest, sample.versions = case
                await guarded.evidence(scenario)
            self.assertFalse(calls)
            for name in "ABC":
                await guarded.access(name)
            save_preference(sample.store, {"reviewers": ["fixture-A", "fixture-C"], "lead": "fixture-A"})
            sample.manifest, sample.versions = cases["S"]
            after_checks = len(calls)
            sample.head = "9" * 40
            with self.assertRaisesRegex(approval.Blocked, "outside|differ"):
                await guarded.run_review("S", False)
            self.assertEqual(len(calls), after_checks)
            sample.head = HEAD
            await guarded.run_review("S", False)
            self.assertEqual(len(calls), 6)
            # Actual monthly aggregation reports reached on a known subtotal
            # despite ChatGPT entries and missing price coverage in this workspace.
            save_rate(sample.store, {"model": "us.anthropic.fixture", "input": 10_000, "output": 10_000,
                                     "cache_read": 0, "cache_write": 0})
            save_budget(sample.store, {"monthly_usd": 0.01, "mode": "stop"})
            for table in ("usage_calls", "usage_events"):
                sample.store.execute(f"UPDATE {table} SET created=?", (CLOCK.timestamp(),))
            measured = monthly(sample.store, "2026-12")
            self.assertEqual((measured["budget_status"], measured["cost_coverage"]), ("reached", "partial"))
            with patch("app.usage.monthly", return_value=measured), redirect_stdout(io.StringIO()) as output:
                self.assertFalse(lab.observe_monthly_budget(ledger, sample.store))
            self.assertEqual(json.loads(output.getvalue())["status"], "NOT VERIFIED")
            with self.assertRaisesRegex(approval.Blocked, "current-month M receipt"):
                await guarded.run_review("L", True)
            self.assertEqual(len(calls), 6)
            with patch("app.usage.monthly", return_value=complete_month()), redirect_stdout(io.StringIO()) as output:
                self.assertTrue(lab.observe_monthly_budget(ledger, sample.store))
            self.assertEqual(json.loads(output.getvalue())["receipt"], complete_month())
            save_budget(sample.store, {"monthly_usd": 0, "mode": "warn"})
            save_preference(sample.store, {"reviewers": ["fixture-A", "fixture-B"], "lead": "fixture-A"})
            sample.manifest, sample.versions = cases["L"]
            with self.assertRaises(lab.Pause):
                await guarded.run_review("L", True)
            self.assertEqual(len(calls), 12)
            self.assertEqual(large_stages, [("review", 1), ("review", 1), ("lead", 1),
                                            ("review", 2), ("review", 2), ("lead", 2)])
            ledger.mark("L:paused")
            sample.store.db.close()
            sample.store = Store(storage)
            ledger = approval.Ledger(self.root, lambda: CLOCK)
            guarded = build(ledger)
            before = len(calls)
            sample.github_allowed = False
            with self.assertRaises(ValueError):
                await guarded.run_review("L", False)
            self.assertEqual(len(calls), before)
            sample.github_allowed = True
            await guarded.run_review("L", False)
            self.assertEqual(len(calls), 13)
            self.assertEqual(large_stages[-1], ("synthesis", None))
            self.assertEqual(calls.count("us.anthropic.fixture"), 8)
            self.assertEqual(calls.count("gemini-fixture"), 3)
            self.assertEqual(calls.count("fixture-responses"), 2)
            self.assertEqual(len(ledger.inspect()["attempts"]), 13)
            self.assertEqual(len(sample.store.rows("SELECT id FROM usage_calls")), 13)
            self.assertFalse(oauth_checks)  # OAuth transport was mocked, never contacted.
