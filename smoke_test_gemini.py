"""Check the organizer's example model and the Alumnx default with fictional text."""

import logging

from google.genai import errors, types

from gemini_client import DEFAULT_GENERATION_MODEL, KEY_ENV_VAR, create_gemini_client


ORGANIZER_SMOKE_MODEL = "gemini-3.5-flash-lite"
SMOKE_PROMPT = "For a fictional connectivity check, reply with the single word OK."
ERROR_CATEGORIES = {
    400: "request rejected",
    401: "authentication failed",
    402: "billing or payment required",
    403: "access denied",
    404: "model or endpoint unavailable",
    408: "request timed out",
    413: "request too large",
}


def error_category(error: errors.APIError) -> str:
    """Return a fixed label. Provider details may contain sensitive text."""
    details = f"{error.message} {error.details}".lower()
    budget_signals = ("budget", "insufficient credits", "credit balance", "spending limit")
    if any(signal in details for signal in budget_signals):
        return "budget or credits exhausted"
    if error.code == 429:
        rate_signals = ("rate limit", "too many requests", "per minute", "per_minute")
        if any(signal in details for signal in rate_signals):
            return "rate limited"
        return "quota exceeded (rate or budget unspecified)"
    if error.code is not None and 500 <= error.code < 600:
        return "proxy or provider unavailable"
    return ERROR_CATEGORIES.get(error.code, "provider rejected the request")


def main() -> int:
    # Keep SDK and transport logs out of this command's output.
    logging.disable(logging.CRITICAL)

    try:
        client = create_gemini_client()
    except Exception:
        print("Gemini smoke test failed: local SDK configuration error.")
        return 1

    if client is None:
        print(f"Gemini smoke test skipped: {KEY_ENV_VAR} is not configured.")
        return 0

    failed = False
    try:
        for model in (ORGANIZER_SMOKE_MODEL, DEFAULT_GENERATION_MODEL):
            try:
                response = client.models.generate_content(
                    model=model,
                    contents=SMOKE_PROMPT,
                    config=types.GenerateContentConfig(max_output_tokens=32),
                )
                if (response.text or "").strip():
                    print(f"{model}: OK")
                    continue
                category = "no text returned"
            except errors.APIError as error:
                category = error_category(error)
            except Exception:
                category = "connection or SDK error"

            print(f"{model}: failed ({category})")
            failed = True
    finally:
        try:
            client.close()
        except Exception:
            print("Gemini smoke test failed: client cleanup error.")
            failed = True

    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
