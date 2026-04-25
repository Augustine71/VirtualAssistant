from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Optional

#
# Ensure Transformers cache writes stay local-first.
# (If the default home cache isn't writable, Transformers may warn or fail.)
#
os.environ.setdefault("HF_HOME", "./.cache/huggingface")
os.environ.setdefault("TRANSFORMERS_CACHE", os.path.join(os.environ["HF_HOME"], "transformers"))

from transformers import AutoModelForCausalLM, AutoTokenizer

from .prompts import system_prompt_for_language


@dataclass
class LLMResult:
    reply_text: str


class LLMService:
    def __init__(self, model_id: str, max_new_tokens: int):
        self._mock = os.getenv("MOCK_MODELS", "").lower() in {"1", "true", "yes"}
        self._model_id = model_id
        self._max_new_tokens = max_new_tokens

        if not self._mock:
            self._tokenizer = AutoTokenizer.from_pretrained(model_id)
            self._model = AutoModelForCausalLM.from_pretrained(
                model_id,
                device_map="cpu",
            )

            # Some tokenizers (esp. chat models) don't define pad_token.
            if self._tokenizer.pad_token_id is None:
                self._tokenizer.pad_token_id = self._tokenizer.eos_token_id
        else:
            self._tokenizer = None
            self._model = None

    def generate_reply(self, transcript: str, language: Optional[str] = None) -> LLMResult:
        if self._mock:
            # Deterministic short reply for tests/dev without downloads.
            return LLMResult(
                reply_text="Thanks for telling me. I heard you say: " + transcript[:80] + "."
            )

        system_prompt = system_prompt_for_language(language)

        # Build a chat-style prompt when supported.
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": transcript},
        ]

        if hasattr(self._tokenizer, "apply_chat_template"):
            prompt = self._tokenizer.apply_chat_template(
                messages,
                tokenize=False,
                add_generation_prompt=True,
            )
        else:
            # Generic fallback.
            prompt = (
                system_prompt
                + "\n\nUser said:\n"
                + transcript
                + "\n\nAssistant:"
            )

        inputs = self._tokenizer(prompt, return_tensors="pt")
        input_len = int(inputs["input_ids"].shape[1])

        outputs = self._model.generate(
            **inputs,
            max_new_tokens=self._max_new_tokens,
            do_sample=False,
            num_beams=1,
            pad_token_id=self._tokenizer.eos_token_id,
        )

        # Decode ONLY new tokens — full-sequence decode leaks the system prompt into
        # the reply (Qwen uses <|im_start|>assistant, not "Assistant:").
        new_token_ids = outputs[0][input_len:]
        reply = self._tokenizer.decode(new_token_ids, skip_special_tokens=True).strip()

        # Fallback if a model ever returns only the prompt (shouldn't happen).
        if not reply:
            full = self._tokenizer.decode(outputs[0], skip_special_tokens=True)
            for marker in ("<|im_start|>assistant", "Assistant:", "assistant\n"):
                if marker in full:
                    reply = full.split(marker, 1)[-1].strip()
                    break
            else:
                reply = full.strip()

        # Keep replies short and elderly-friendly.
        reply = reply.strip()
        if len(reply) > 240:
            reply = reply[:240].rsplit(" ", 1)[0].strip() + "."

        return LLMResult(reply_text=reply)

