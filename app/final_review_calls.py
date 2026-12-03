"""Tool-free, metered calls; a CLI/tool brand is never executed as a reviewer."""
import copy
import asyncio

from app.chat_limits import cap_output
from app.connectors import scrub
from app.usage_fields import raw
from app.usage_meter import Call


MAX_INPUT_BYTES = 108_000
MAX_OUTPUT_BYTES = 100_000


async def call(store, profile, prompt, system, client_factory, chatgpt, access_check,
               *, max_tokens=8192, origin="Final PR review", before_dispatch=None, on_dispatch=None, on_usage=None):
    config = copy.deepcopy(store.config())
    config["ai"] = copy.deepcopy(profile["ai"])
    config["allow_writes"] = False
    access_check()
    from app.vault import redactions
    config["_vault_secrets"] = redactions(store)
    prompt = scrub(prompt, config)
    if len(prompt.encode()) + len(system.encode()) > MAX_INPUT_BYTES:
        raise ValueError("Final Review provider input exceeds the bounded call limit.")
    config["_final_review_call"] = True
    max_tokens = cap_output(config, max_tokens)
    provider = config["ai"]["provider"]
    model = config["ai"]["model"]
    if provider == "chatgpt":
        from app.chatgpt import response_events
        if not chatgpt:
            raise ValueError("ChatGPT is unavailable for this workspace.")
        response, received = None, 0
        payload = {"model": model, "input": [{"role": "user", "content": prompt}],
                   "instructions": system, "store": False, "stream": True}
        access_check()
        with Call(store, config, model, origin, before_dispatch=before_dispatch) as meter:
            receipt = on_dispatch() if on_dispatch else None
            async with asyncio.timeout(180):
                async for event in response_events(chatgpt, payload, config["ai"]["account"]):
                    access_check()
                    if event["type"] == "response.output_text.delta":
                        received += len(event.get("delta", "").encode())
                        if received > MAX_OUTPUT_BYTES:
                            raise ValueError("Final Review response exceeded its local output limit.")
                    if event["type"] == "response.completed":
                        response = event["response"]
            if not response or response.get("status", "completed") != "completed":
                raise ValueError("The reviewer did not complete its response.")
            meter.complete(response)
            usage = raw(response.get("usage"))
            if on_usage:
                on_usage(receipt, model, usage, provider)
        text = "".join(part.get("text", "") for item in response.get("output", [])
                       if item.get("type") == "message" for part in item.get("content", [])
                       if part.get("type") == "output_text")
    else:
        client = client_factory(config)
        if asyncio.iscoroutine(client):
            client = await client
        try:
            args = {"model": model, "max_tokens": max_tokens, "system": system,
                    "messages": [{"role": "user", "content": prompt}]}
            if provider == "bedrock-openai":
                args["messages"].insert(0, {"role": "system", "content": system})
            access_check()
            with Call(store, config, model, origin, before_dispatch=before_dispatch) as meter:
                receipt = on_dispatch() if on_dispatch else None
                try:
                    async with asyncio.timeout(180):
                        response = await client.messages.create(**args)
                except ValueError as exc:
                    # The Bedrock adapter can attach counters to an error;
                    # the meter commits them as the error leaves the context.
                    if provider == "bedrock-openai" and on_usage and isinstance(getattr(exc, "usage", None), dict):
                        on_usage(receipt, model, exc.usage, provider)
                    raise
                meter.complete(response)
                usage = raw(getattr(response, "usage", None))
                if on_usage:
                    on_usage(receipt, model, usage, provider)
                access_check()
                if getattr(response, "stop_reason", None) in {"max_tokens", "tool_use", "refusal"}:
                    raise ValueError("The reviewer did not finish a tool-free report. Coverage remains incomplete.")
                text = "".join(block.text for block in response.content if block.type == "text")
        finally:
            await client.close()
    access_check()
    if not text.strip() or len(text.encode()) > MAX_OUTPUT_BYTES:
        raise ValueError("The reviewer returned no usable bounded report.")
    return scrub(text, config), usage
