from __future__ import annotations

import hashlib
import json
import logging
import re
import time
from dataclasses import dataclass

import httpx
from pydantic import BaseModel, Field

from app.config import settings
from app.schemas.metacritic import ReviewItem

logger = logging.getLogger(__name__)


class ReviewsSummaryResult(BaseModel):
    critic_pros: list[str] = Field(default_factory=list)
    critic_cons: list[str] = Field(default_factory=list)
    critic_summary: str | None = None
    user_pros: list[str] = Field(default_factory=list)
    user_cons: list[str] = Field(default_factory=list)
    user_summary: str | None = None
    provider: str = "none"


def compute_reviews_hash(
    critic_reviews: list[ReviewItem],
    user_reviews: list[ReviewItem],
) -> str:
    """Deterministic SHA-256 hash of review quotes to avoid redundant LLM calls."""
    payload = {
        "critic": [r.quote.strip()[:300] for r in critic_reviews[:20]],
        "user": [r.quote.strip()[:300] for r in user_reviews[:20]],
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _extract_json_object(text: str) -> dict:
    cleaned = text.strip()
    # Strip reasoning tags from models like Qwen / DeepSeek
    cleaned = re.sub(r"<think>.*?</think>", "", cleaned, flags=re.S | re.I).strip()
    # Strip markdown code fences if present
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.I)
    cleaned = re.sub(r"\s*```$", "", cleaned).strip()

    # Extract balanced top-level JSON object
    start = cleaned.find("{")
    if start == -1:
        raise ValueError("No JSON object found in LLM output")

    depth = 0
    in_str = False
    escape = False
    end = -1
    for i in range(start, len(cleaned)):
        ch = cleaned[i]
        if escape:
            escape = False
            continue
        if ch == "\\" and in_str:
            escape = True
            continue
        if ch == '"':
            in_str = not in_str
            continue
        if not in_str:
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    end = i
                    break

    candidate = cleaned[start : end + 1] if end != -1 else cleaned[start:]
    try:
        return json.loads(candidate)
    except json.JSONDecodeError:
        # Repair common free-model quirks: trailing commas before } or ]
        repaired = re.sub(r",\s*([}\]])", r"\1", candidate)
        return json.loads(repaired)


@dataclass
class _ProviderState:
    min_interval: float
    last_call_ts: float = 0.0
    cooldown_until: float = 0.0

    def is_on_cooldown(self) -> bool:
        return time.monotonic() < self.cooldown_until

    def wait_rate_limit(self) -> None:
        now = time.monotonic()
        elapsed = now - self.last_call_ts
        if self.last_call_ts > 0 and elapsed < self.min_interval:
            time.sleep(self.min_interval - elapsed)
        self.last_call_ts = time.monotonic()

    def trip_cooldown(self, seconds: float = 60.0) -> None:
        self.cooldown_until = time.monotonic() + seconds


class LLMRouter:
    """Multi-provider free LLM router: Gemini -> Groq -> OpenRouter (:free)."""

    def __init__(self) -> None:
        self._states = {
            "gemini": _ProviderState(min_interval=4.2),      # ~14 RPM safe under free tier
            "groq": _ProviderState(min_interval=3.0),        # safe for 8K TPM
            "openrouter": _ProviderState(min_interval=3.5),  # ~17 RPM safe under :free tier
        }

    def _call_gemini(self, prompt: str, *, json_mode: bool = False) -> str:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=settings.gemini_api_key)
        config_kwargs = {"temperature": 0.3}
        if json_mode:
            config_kwargs["response_mime_type"] = "application/json"

        resp = client.models.generate_content(
            model=settings.gemini_model,
            contents=prompt,
            config=types.GenerateContentConfig(**config_kwargs),
        )
        text = getattr(resp, "text", None)
        if not text:
            raise RuntimeError("Gemini returned empty response")
        return text

    def _call_groq(self, prompt: str, *, json_mode: bool = False) -> str:
        from groq import Groq

        client = Groq(api_key=settings.groq_api_key)
        kwargs: dict = {
            "model": settings.groq_model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.3,
        }
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}

        resp = client.chat.completions.create(**kwargs)
        text = resp.choices[0].message.content
        if not text:
            raise RuntimeError("Groq returned empty response")
        return text

    def _call_openrouter(self, prompt: str, *, json_mode: bool = False) -> str:
        headers = {
            "Authorization": f"Bearer {settings.openrouter_api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://metacritic-ai.local",
            "X-Title": "Metacritic AI",
        }
        payload: dict = {
            "model": settings.openrouter_model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.3,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        with httpx.Client(timeout=45.0) as client:
            resp = client.post(
                "https://openrouter.ai/api/v1/chat/completions",
                headers=headers,
                json=payload,
            )
            if resp.status_code == 429:
                raise RuntimeError("429 Too Many Requests from OpenRouter")
            resp.raise_for_status()
            data = resp.json()
            text = data["choices"][0]["message"]["content"]
            if not text:
                raise RuntimeError("OpenRouter returned empty response")
            return text

    def _available_providers(self) -> list[tuple[str, callable]]:
        providers: list[tuple[str, callable]] = []
        if settings.gemini_api_key:
            providers.append(("gemini", self._call_gemini))
        if settings.groq_api_key:
            providers.append(("groq", self._call_groq))
        if settings.openrouter_api_key:
            providers.append(("openrouter", self._call_openrouter))
        return providers

    def generate(self, prompt: str, *, json_mode: bool = False, max_retries_per_provider: int = 2) -> tuple[str, str]:
        providers = self._available_providers()
        if not providers:
            raise RuntimeError("No LLM API keys configured (GEMINI_API_KEY / GROQ_API_KEY / OPENROUTER_API_KEY)")

        errors: list[str] = []
        for name, fn in providers:
            state = self._states[name]
            if state.is_on_cooldown():
                logger.info("Skipping LLM provider %s (on rate-limit cooldown)", name)
                continue

            for attempt in range(1, max_retries_per_provider + 1):
                try:
                    state.wait_rate_limit()
                    text = fn(prompt, json_mode=json_mode)
                    return text, name
                except Exception as exc:
                    err_str = str(exc)
                    is_rate_limit = "429" in err_str or "rate" in err_str.lower() or "quota" in err_str.lower()
                    logger.warning(
                        "LLM provider %s failed (attempt %d/%d): %s",
                        name,
                        attempt,
                        max_retries_per_provider,
                        err_str[:200],
                    )
                    errors.append(f"{name}: {err_str[:120]}")
                    if is_rate_limit:
                        state.trip_cooldown(seconds=60.0)
                        break  # Immediately fail over to next provider
                    if attempt < max_retries_per_provider:
                        time.sleep(2.0 * attempt)

        raise RuntimeError("All LLM providers failed: " + " | ".join(errors))

    def generate_json(self, prompt: str, *, max_retries_per_provider: int = 2) -> tuple[dict, str]:
        """Call providers with retry + failover on BOTH network/rate-limit AND malformed JSON errors."""
        providers = self._available_providers()
        if not providers:
            raise RuntimeError("No LLM API keys configured (GEMINI_API_KEY / GROQ_API_KEY / OPENROUTER_API_KEY)")

        errors: list[str] = []
        for name, fn in providers:
            state = self._states[name]
            if state.is_on_cooldown():
                logger.info("Skipping LLM provider %s (on rate-limit cooldown)", name)
                continue

            for attempt in range(1, max_retries_per_provider + 1):
                try:
                    state.wait_rate_limit()
                    raw_text = fn(prompt, json_mode=True)
                    parsed = _extract_json_object(raw_text)
                    if not isinstance(parsed, dict):
                        raise ValueError("Parsed JSON root is not an object")
                    return parsed, name
                except Exception as exc:
                    err_str = str(exc)
                    is_rate_limit = "429" in err_str or "rate" in err_str.lower() or "quota" in err_str.lower()
                    logger.warning(
                        "LLM JSON provider %s failed (attempt %d/%d): %s",
                        name,
                        attempt,
                        max_retries_per_provider,
                        err_str[:200],
                    )
                    errors.append(f"{name}: {err_str[:120]}")
                    if is_rate_limit:
                        state.trip_cooldown(seconds=60.0)
                        break
                    if attempt < max_retries_per_provider:
                        time.sleep(1.5 * attempt)

        raise RuntimeError("All LLM providers failed to return valid JSON: " + " | ".join(errors))

    def summarize_reviews(
        self,
        game_title: str,
        critic_reviews: list[ReviewItem],
        user_reviews: list[ReviewItem],
    ) -> ReviewsSummaryResult:
        """Generate BOTH critic and user pros/cons/summaries in a single JSON LLM call."""
        if not critic_reviews and not user_reviews:
            return ReviewsSummaryResult(provider="skipped_no_reviews")

        critic_block = "\n".join(
            f"- [{r.score if r.score is not None else '?'}] {r.quote[:320]}"
            for r in critic_reviews[:15]
        ) or "Нет отзывов."

        user_block = "\n".join(
            f"- [{r.score if r.score is not None else '?'}] {r.quote[:320]}"
            for r in user_reviews[:15]
        ) or "Нет отзывов."

        prompt = (
            f"Ты игровой аналитик. Проанализируй отзывы на игру «{game_title}» с Metacritic.\n"
            f"Сделай ОТДЕЛЬНОЕ короткое резюме по отзывам критиков и ОТДЕЛЬНОЕ по отзывам игроков на русском языке.\n"
            f"Верни СТРОГО валидный JSON без пояснений вида:\n"
            f'{{\n'
            f'  "critic_pros": ["плюс 1", "плюс 2"],\n'
            f'  "critic_cons": ["минус 1", "минус 2"],\n'
            f'  "critic_summary": "1-2 коротких предложения общего вывода критиков или null если отзывов нет",\n'
            f'  "user_pros": ["плюс 1", "плюс 2"],\n'
            f'  "user_cons": ["минус 1", "минус 2"],\n'
            f'  "user_summary": "1-2 коротких предложения общего вывода игроков или null если отзывов нет"\n'
            f'}}\n'
            f"Ограничь списки до 3-5 коротких пунктов каждый. Если отзывов в секции нет, верни пустые списки [] и null.\n\n"
            f"=== ОТЗЫВЫ КРИТИКОВ ===\n{critic_block}\n\n"
            f"=== ОТЗЫВЫ ИГРОКОВ ===\n{user_block}"
        )

        parsed, provider = self.generate_json(prompt)
        return ReviewsSummaryResult(
            critic_pros=[str(x).strip() for x in (parsed.get("critic_pros") or []) if str(x).strip()][:5],
            critic_cons=[str(x).strip() for x in (parsed.get("critic_cons") or []) if str(x).strip()][:5],
            critic_summary=(str(parsed["critic_summary"]).strip() if parsed.get("critic_summary") else None),
            user_pros=[str(x).strip() for x in (parsed.get("user_pros") or []) if str(x).strip()][:5],
            user_cons=[str(x).strip() for x in (parsed.get("user_cons") or []) if str(x).strip()][:5],
            user_summary=(str(parsed["user_summary"]).strip() if parsed.get("user_summary") else None),
            provider=provider,
        )

    def summarize_letsplay(
        self,
        game_title: str,
        video_title: str,
        channel_name: str | None,
        transcript_text: str,
    ) -> tuple[str, str]:
        """Summarize a YouTube let's play transcript into a concise Russian conclusion."""
        excerpt = transcript_text.strip()[:7000]
        prompt = (
            f"Ниже расшифровка популярного летсплея на YouTube по игре «{game_title}».\n"
            f"Видео: «{video_title}» (канал: {channel_name or 'неизвестен'}).\n"
            f"Напиши короткое заключение на русском языке (3-5 предложений): какое общее впечатление сложилось у блоггера, "
            f"что он хвалит в геймплее/атмосфере, на что жалуется и кому рекомендует игру.\n\n"
            f"=== РАСШИФРОВКА ===\n{excerpt}"
        )
        text, provider = self.generate(prompt, json_mode=False)
        return text.strip(), provider


llm_router = LLMRouter()
