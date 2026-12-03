"""Generate a separate, read-only answer using a saved turn as its input."""
import errno
import json
import os
import re
import time

from fastapi import HTTPException

from app.documents import MANIFEST_PREFIX, attachment_ids
from app.history_budget import readable_messages


def enabled():
    return os.environ.get("AIMATE_REPLY_REGENERATION_ENABLED") != "0"


class Regeneration:
    def __init__(self, store, cid, request):
        if (not isinstance(request, dict) or request.keys() != {"turn_id", "id"}
                or type(request["turn_id"]) is not int or request["turn_id"] < 1
                or not isinstance(request["id"], str) or not re.fullmatch(r"[0-9a-f]{32}", request["id"])):
            raise ValueError("Choose a saved reply and a valid regeneration request ID.")
        self.store, self.cid, self.turn, self.ident = store, cid, request["turn_id"], request["id"]
        rows = store.rows("SELECT t.messages,u.metadata,p.encrypted FROM turns t "
                          "LEFT JOIN turn_usage u ON u.turn=t.id LEFT JOIN attachment_previews p ON p.turn=t.id "
                          "WHERE t.conversation=? AND t.id=?", (cid, self.turn))
        if not rows:
            raise HTTPException(404, "Reply not found in this chat.")
        row = rows[0]
        messages = json.loads(row["messages"])
        metadata = json.loads(row["metadata"]) if row["metadata"] else {}
        self.original_messages = row["messages"]
        self.lock_file = None
        if metadata.get("mode") == "final-review" or metadata.get("final_review"):
            raise HTTPException(409, "Use Final Review to run the reviewer panel again.")
        visible = readable_messages(messages)
        if not any(message["role"] == "assistant" for message in visible):
            raise HTTPException(409, "This turn has no saved reply to regenerate.")
        self.question = next((m["content"] for m in visible if m["role"] == "user"), "")
        if not self.question:
            raise HTTPException(409, "The original question is unavailable.")
        self.documents = attachment_ids(messages)
        available = {r["id"] for r in store.rows("SELECT id FROM documents WHERE conversation=?", (cid,))}
        if not self.documents <= available:
            raise HTTPException(409, "An original attachment is unavailable.")
        previews = json.loads(store.cipher.decrypt(row["encrypted"].encode())) if row["encrypted"] else []
        user = next(m["content"] for m in messages if m["role"] == "user")
        self.images = [b for b in user if b.get("type") == "image"] if isinstance(user, list) else []
        if not self.images:
            self.images = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                            "data": card["edit_data"]}} for card in previews if card.get("edit_data")]
        image_count = sum(file.get("kind") == "image" for file in metadata.get("attachments", []))
        if len(self.images) < image_count:
            raise HTTPException(409, "An original image is unavailable.")
        self.candidate = None

    def update(self, state, *, claim=False):
        # Read/modify the latest metadata under a write lock so feedback or
        # another process cannot lose an attempt or dispatch the same ID twice.
        with self.store.lock, self.store.db as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT u.metadata,t.messages FROM turns t LEFT JOIN turn_usage u ON u.turn=t.id "
                             "WHERE t.conversation=? AND t.id=?", (self.cid, self.turn)).fetchone()
            if row is None or row[1] != self.original_messages:
                if claim:
                    raise HTTPException(409, "The original reply changed. Refresh this chat.")
                return False
            metadata = json.loads(row[0]) if row[0] else {}
            attempts = metadata.setdefault("regenerations", {})
            if claim and self.ident in attempts:
                raise HTTPException(409, "This regeneration was already submitted. Open the saved reply to see its status.")
            if not claim and self.ident not in attempts:
                return False
            attempts[self.ident] = {**attempts.get(self.ident, {}), **state}
            db.execute("INSERT OR REPLACE INTO turn_usage VALUES (?,?)", (self.turn, json.dumps(metadata)))
            return True

    def claim(self):
        directory = self.store.directory / "reply-regeneration-locks"
        directory.mkdir(exist_ok=True)
        self.lock_file = (directory / self.cid).open("a+b")
        self.lock_file.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(self.lock_file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno not in {errno.EACCES, errno.EAGAIN, errno.EDEADLK}:
                raise
            raise HTTPException(409, "A reply is already regenerating in this chat.") from None
        self.update({"status": "interrupted", "created": time.time()}, claim=True)

    def close(self):
        if self.lock_file is not None:
            self.lock_file.close()

    def config(self):
        return {**self.store.config(), "allow_writes": False, "_regeneration": sorted(self.documents)}

    def history(self, cid):
        return readable_messages(self.store.history(cid, before=self.turn))

    def save_turn(self, cid, messages, metadata=None):
        text = "\n\n".join(m["content"] for m in readable_messages(messages) if m["role"] == "assistant")
        self.candidate = {"text": text, "usage": metadata or {}}

    def finish(self):
        if (not self.candidate or not self.candidate["text"].strip()
                or self.candidate["usage"].get("completion")):
            self.update({"status": "failed"})
            return False
        return self.update({"status": "saved", **self.candidate})

    def __getattr__(self, name):
        return getattr(self.store, name)
