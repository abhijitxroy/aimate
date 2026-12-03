"""Owner-controlled limits within the service's existing hard safety ceilings."""
import os

from fastapi import Depends, HTTPException, Request

KEY = "_chat_limits"
BOUNDS = {
    "parallel": (1, 3), "history_turns": (0, 10), "question_chars": (1, 30_000),
    "body_bytes": (1_024, 12_000_000), "attachments": (0, 6), "images": (0, 4),
    "output_tokens": (512, 32_768),
}
DEFAULTS = {key: ceiling for key, (_, ceiling) in BOUNDS.items()}


def cap_output(config, provider_budget):
    return min(effective(config)["output_tokens"], provider_budget)


def enabled():
    return os.environ.get("AIMATE_CHAT_LIMIT_SETTINGS_ENABLED") != "0"


def normalize(values):
    if not isinstance(values, dict) or values.keys() != BOUNDS.keys():
        raise ValueError("Provide all chat limits shown in Admin settings.")
    for key, (minimum, maximum) in BOUNDS.items():
        value = values[key]
        if type(value) is not int or not minimum <= value <= maximum:
            raise ValueError(f"{key.replace('_', ' ').capitalize()} must be a whole number from {minimum:,} to {maximum:,}.")
    if values["images"] > values["attachments"]:
        raise ValueError("The image limit cannot exceed the attachment limit.")
    return dict(values)


def effective(config):
    if enabled() and not config.get("_public_showcase") and KEY in config:
        try:
            return normalize(config[KEY])
        except ValueError:
            pass
    return dict(DEFAULTS)


def register(app, owner_store, auth, lock, authorize, available):
    @app.put("/api/admin/chat-limits")
    async def save(request: Request, session=Depends(auth)):
        if not available or not enabled():
            raise HTTPException(404, "Chat limit settings are unavailable.")
        if session.get("grant") or session.get("role") != "admin":
            raise HTTPException(403, "Only the workspace owner can change chat limits.")
        check = authorize(session)
        limits = normalize(await request.json())
        async with lock:
            try:
                check()
            except ValueError as exc:
                raise HTTPException(403, str(exc)) from None
            config = owner_store.config()
            if config.get(KEY) != limits:
                owner_store.save_config({**config, KEY: limits}, rotate_version=False)
        return limits
