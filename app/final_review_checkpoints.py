"""Durable, validated model responses for an unfinished Final Review."""
import errno
import json
import os
import time

from cryptography.fernet import InvalidToken

from app.final_review_sources import RETENTION, fingerprint

# Bump when changing the provider request contract or the report format.
FORMAT = 2
MAX_RESPONSE = 100_000
MAX_SAVED_BYTES = 16_000_000
DISPATCH_LIMIT = 57


def install(store):
    store.db.execute("""CREATE TABLE IF NOT EXISTS final_review_calls (
        conversation TEXT NOT NULL, review TEXT NOT NULL, call TEXT NOT NULL,
        encrypted TEXT NOT NULL, updated REAL NOT NULL,
        PRIMARY KEY (conversation, review, call))""")
    store.db.execute("CREATE INDEX IF NOT EXISTS final_review_call_expiry ON final_review_calls(updated)")
    store.db.execute(f"""CREATE TABLE IF NOT EXISTS final_review_dispatch (
        conversation TEXT NOT NULL, review TEXT NOT NULL,
        reservations INTEGER NOT NULL CHECK(reservations BETWEEN 1 AND {DISPATCH_LIMIT}),
        PRIMARY KEY (conversation, review))""")


class DispatchLimit(ValueError):
    """The next provider invocation would exceed the review allowance."""


class DispatchBudget:
    def __init__(self, checkpoint, packet, panel, lead_id, github, instructions, output_limit):
        self.checkpoint = checkpoint
        profiles = sorted((profile["id"], fingerprint([profile["scope"], profile["ai"]])) for profile in panel)
        self.identity = (checkpoint.cid, fingerprint([
            FORMAT, packet["repo"].casefold(), packet["pull"], packet["hash"], profiles,
            lead_id, github, instructions, output_limit,
        ]))

    def reserve(self, db):
        """Use the caller's immediate transaction. Keep this count after report cleanup."""
        row = db.execute("""INSERT INTO final_review_dispatch VALUES (?, ?, 1)
            ON CONFLICT(conversation, review) DO UPDATE SET reservations=reservations+1
            WHERE reservations<? RETURNING reservations""", (*self.identity, DISPATCH_LIMIT)).fetchone()
        if row is None:
            raise DispatchLimit(f"Cumulative Final Review dispatch limit reached ({DISPATCH_LIMIT} calls).")

    def count(self):
        rows = self.checkpoint.store.rows("""SELECT reservations FROM final_review_dispatch
            WHERE conversation=? AND review=?""", self.identity)
        return rows[0]["reservations"] if rows else 0


class ReviewCheckpoint:
    @classmethod
    def start(cls, store, cid, repo, pull, question, config, check):
        if config.get("_private") or os.environ.get("AIMATE_FINAL_REVIEW_CALL_RESUME_ENABLED") == "0":
            return None
        return cls(store, cid, repo, pull, question, config, check)

    def __init__(self, store, cid, repo, pull, question, config, check):
        self.store = store
        self.cid = cid
        self.check = check
        directory = store.directory / "final-review-locks"
        directory.mkdir(exist_ok=True)
        self.lock = (directory / fingerprint(cid)).open("a+b")
        try:
            # A single-byte lock also works on an empty file on Windows. Keep the
            # inode in place so all local workers contend on the same lock.
            self.lock.seek(0)
            try:
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(self.lock.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(self.lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                if exc.errno not in {errno.EACCES, errno.EAGAIN, errno.EDEADLK}:
                    raise
                raise ValueError("A Final Review is already running in this chat.") from exc
            self.revision = self.conversation_revision()
            self.review = fingerprint([cid, self.revision, repo, pull, question,
                                       store.connection_fingerprint(config, "github")])
            store.execute("DELETE FROM final_review_calls WHERE updated<=?", (time.time() - RETENTION,))
        except BaseException:
            self.close()
            raise

    def close(self):
        self.lock.close()

    def conversation_revision(self):
        rows = self.store.rows("""SELECT (SELECT max(id) FROM conversation_revisions
            WHERE conversation=conversations.id) AS revision FROM conversations WHERE id=?""", (self.cid,))
        if not rows:
            raise ValueError("Conversation not found")
        return rows[0]["revision"]

    def check_revision(self):
        if self.conversation_revision() != self.revision:
            raise ValueError("The chat changed during Final Review. Start the review again.")

    @staticmethod
    def key(role, profile, prompt, system, output_limit=None):
        ai = profile["ai"]
        if (ai.get("provider") == "bedrock" and ai.get("bedrock_auth") == "iam"
                and not (ai.get("aws_access_key") and ai.get("aws_secret_key"))):
            # The SDK credential chain can change accounts without a profile edit.
            return None
        return fingerprint([FORMAT, role, profile["id"], profile["scope"], ai, prompt, system, output_limit])

    def load(self, key):
        self.check_revision()
        rows = self.store.rows("""SELECT encrypted FROM final_review_calls
            WHERE conversation=? AND review=? AND call=? AND updated>?""",
            (self.cid, self.review, key, time.time() - RETENTION))
        if rows:
            try:
                binding, text = json.loads(self.store.cipher.decrypt(rows[0]["encrypted"].encode()))
                if binding == [self.cid, self.review, key] and isinstance(text, str) and 0 < len(text) <= MAX_RESPONSE:
                    return text
            except (InvalidToken, AttributeError, TypeError, ValueError):
                pass
        return None

    def save(self, key, text):
        encrypted = self.store.cipher.encrypt(json.dumps(
            [[self.cid, self.review, key], text], ensure_ascii=False).encode()).decode()
        with self.store.lock, self.store.db:
            self.store.db.execute("BEGIN IMMEDIATE")
            self.check()
            self.check_revision()
            self.store.db.execute("INSERT OR REPLACE INTO final_review_calls VALUES (?,?,?,?,?)",
                                  (self.cid, self.review, key, encrypted, time.time()))
            rows = self.store.db.execute("""SELECT review,call,length(encrypted) FROM final_review_calls
                WHERE conversation=? ORDER BY updated DESC, review, call""", (self.cid,)).fetchall()
            used = 0
            for review, call, size in rows:
                used += size
                if used > MAX_SAVED_BYTES:
                    self.store.db.execute("DELETE FROM final_review_calls WHERE conversation=? AND review=? AND call=?",
                                          (self.cid, review, call))

    def finish(self, complete):
        """Part of the transaction that saves the chat turn."""
        self.check()
        self.check_revision()
        if complete:
            self.store.db.execute("DELETE FROM final_review_calls WHERE conversation=? AND review=?",
                                  (self.cid, self.review))
