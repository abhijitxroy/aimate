"""Validate provider counters without inventing missing values."""
from types import SimpleNamespace


def counter(value):
    return type(value) is int and value >= 0


def fields(value, mapping):
    if not isinstance(value, dict):
        return {}
    return {target: value[source] for target, source in mapping.items() if source in value}


def counter_issue(value, key):
    if key not in value:
        return "missing"
    return "null" if value[key] is None else "invalid"


def cache_issue(value, key):
    if key not in value:
        return "missing"
    details = value[key]
    if isinstance(details, dict):
        return counter_issue(details, "cached_tokens")
    return "null" if details is None else "invalid"


def gemini(value):
    # Gemini prompt count includes cached input. Candidate and thinking counts
    # are separate. An omitted thinking count is only resolved if total
    # tokens independently confirm the reported prompt and candidate sum.
    result = fields(value, {"input_tokens": "promptTokenCount", "output_tokens": "candidatesTokenCount"})
    if not isinstance(value, dict):
        return result
    prompt, output = result.get("input_tokens"), result.get("output_tokens")
    cached, thoughts = value.get("cachedContentTokenCount"), value.get("thoughtsTokenCount")
    if counter(prompt) and counter(cached) and cached <= prompt:
        result.update(input_tokens=prompt - cached, cache_read_input_tokens=cached)
    elif prompt != 0 or "cachedContentTokenCount" in value:
        result["_cache_incomplete"] = counter_issue(value, "cachedContentTokenCount")
        if counter(cached) and not counter(prompt):
            result["cache_read_input_tokens"] = cached
            result["_cache_incomplete"] = "unverified"
    if counter(output) and counter(thoughts):
        result["output_tokens"] = output + thoughts
    elif not ("thoughtsTokenCount" not in value and counter(prompt) and counter(output)
              and counter(value.get("totalTokenCount")) and value["totalTokenCount"] == prompt + output):
        result["_output_incomplete"] = counter_issue(value, "thoughtsTokenCount")
        if counter(thoughts):
            result["_output_incomplete"] = "unverified"
    return result


def openai_chat(value):
    result = fields(value, {"input_tokens": "prompt_tokens", "output_tokens": "completion_tokens",
                            "input_tokens_details": "prompt_tokens_details"})
    if "input_tokens" in result:
        prompt = result["input_tokens"]
        details = result.pop("input_tokens_details", None)
        cached = details.get("cached_tokens") if isinstance(details, dict) else None
        if counter(prompt) and counter(cached) and cached <= prompt:
            result.update(input_tokens=prompt - cached, cache_read_input_tokens=cached)
        elif prompt != 0 or "prompt_tokens_details" in value:
            result["_cache_incomplete"] = cache_issue(value, "prompt_tokens_details")
            if counter(cached) and not counter(prompt):
                result["cache_read_input_tokens"] = cached
                result["_cache_incomplete"] = "unverified"
    return result


def message_usage(value):
    return SimpleNamespace(**value) if value else None


def raw(value):
    if isinstance(value, dict):
        return value
    if hasattr(value, "model_dump"):
        return value.model_dump(exclude_unset=True)
    return vars(value) if hasattr(value, "__dict__") else {}
