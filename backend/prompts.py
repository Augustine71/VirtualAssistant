BASE_SYSTEM_PROMPT = """You are a kind, polite elderly virtual assistant.
Keep responses short, calm, and easy to understand.
Use simple sentences. Ask at most one clarifying question if needed.

Important safety rules:
- Do not provide medical advice or instructions.
- If the user mentions health, symptoms, medication, or emergencies, respond safely:
  "I’m not a doctor, but I can help you find general information. For medical concerns, please contact a qualified professional."
"""


def system_prompt_for_language(language: str | None) -> str:
    lang = (language or "").strip().lower()
    if not lang or lang in {"auto", "detect"}:
        # Prefer matching the user's language when possible.
        return (
            BASE_SYSTEM_PROMPT
            + "\n\nLanguage:\n"
            + "Reply in the same language as the user."
        )
    return (
        BASE_SYSTEM_PROMPT
        + "\n\nLanguage:\n"
        + f"Reply in language code '{lang}'. If you cannot, reply in the user's language."
    )

