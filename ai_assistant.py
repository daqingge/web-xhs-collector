import json
import os
import re
import urllib.error
import urllib.request
from typing import Any, Dict, List


class AIAssistant:
    def __init__(self) -> None:
        provider = os.getenv("AI_PROVIDER", "").strip().lower()
        self.provider = provider or ("spark" if os.getenv("SPARK_API_PASSWORD", "").strip() else "openai")
        self.timeout = int(os.getenv("OPENAI_TIMEOUT_SECONDS", "45"))

    @property
    def enabled(self) -> bool:
        return bool(self._get_api_key())

    @property
    def model(self) -> str:
        if self.provider == "spark":
            return os.getenv("SPARK_MODEL", "4.0Ultra").strip() or "4.0Ultra"
        return os.getenv("OPENAI_MODEL", "gpt-4.1-mini").strip() or "gpt-4.1-mini"

    @property
    def base_url(self) -> str:
        if self.provider == "spark":
            return os.getenv("SPARK_BASE_URL", "https://spark-api-open.xf-yun.com/v1/chat/completions").strip()
        return os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1/responses").strip()

    def _get_api_key(self) -> str:
        if self.provider == "spark":
            return os.getenv("SPARK_API_PASSWORD", "").strip()
        return os.getenv("OPENAI_API_KEY", "").strip()

    def _responses_call(self, system_prompt: str, user_prompt: str) -> str:
        api_key = self._get_api_key()
        if not api_key:
            raise RuntimeError(f"{self.provider} api key not set")

        payload = {
            "model": self.model,
            "input": [
                {"role": "system", "content": [{"type": "input_text", "text": system_prompt}]},
                {"role": "user", "content": [{"type": "input_text", "text": user_prompt}]},
            ],
            "max_output_tokens": 900,
            "temperature": 0.2,
        }

        req = urllib.request.Request(
            self.base_url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
            },
            method="POST",
        )

        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                body = resp.read().decode("utf-8")
                data = json.loads(body)
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="ignore")
            raise RuntimeError(f"AI HTTP {exc.code}: {detail}") from exc

        text = data.get("output_text")
        if text:
            return text

        output = data.get("output", [])
        for item in output:
            for content in item.get("content", []):
                if content.get("type") in ("output_text", "text") and content.get("text"):
                    return content["text"]

        raise RuntimeError("AI response missing output text")

    def _chat_completions_call(self, system_prompt: str, user_prompt: str, expect_json: bool) -> str:
        api_key = self._get_api_key()
        if not api_key:
            raise RuntimeError(f"{self.provider} api key not set")

        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.2,
            "max_tokens": 900,
        }
        if expect_json:
            payload["response_format"] = {"type": "json_object"}

        req = urllib.request.Request(
            self.base_url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
            },
            method="POST",
        )

        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                body = resp.read().decode("utf-8")
                data = json.loads(body)
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="ignore")
            raise RuntimeError(f"AI HTTP {exc.code}: {detail}") from exc

        if isinstance(data, dict) and data.get("error"):
            err = data.get("error", {})
            raise RuntimeError(f"AI API error: {err.get('message', 'unknown_error')}")

        choices = data.get("choices", [])
        if not choices:
            raise RuntimeError("AI response missing choices")

        message = choices[0].get("message", {})
        content = message.get("content")
        if not content:
            raise RuntimeError("AI response missing message content")
        return str(content)

    def _call_text(self, system_prompt: str, user_prompt: str, expect_json: bool = False) -> str:
        if self.provider == "spark":
            return self._chat_completions_call(system_prompt=system_prompt, user_prompt=user_prompt, expect_json=expect_json)
        return self._responses_call(system_prompt=system_prompt, user_prompt=user_prompt)

    def _parse_json_from_text(self, text: str) -> Dict[str, Any]:
        try:
            data = json.loads(text)
            if isinstance(data, dict):
                return data
        except json.JSONDecodeError:
            pass

        fenced = re.search(r"```(?:json)?\s*(\{[\s\S]*?\})\s*```", text, flags=re.IGNORECASE)
        if fenced:
            try:
                data = json.loads(fenced.group(1))
                if isinstance(data, dict):
                    return data
            except json.JSONDecodeError:
                pass

        start = text.find("{")
        end = text.rfind("}")
        if start >= 0 and end > start:
            candidate = text[start : end + 1]
            try:
                data = json.loads(candidate)
                if isinstance(data, dict):
                    return data
            except json.JSONDecodeError:
                pass

        raise RuntimeError("AI response is not valid JSON object")

    def build_report_enhancement(
        self,
        keyword: str,
        base_report: Dict[str, Any],
        posts: List[Dict[str, Any]],
        comments: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        # Keep context bounded for speed/cost.
        post_samples = [
            {
                "title": p.get("title", ""),
                "author": p.get("author", ""),
                "comment_count": p.get("comment_count", 0),
            }
            for p in posts[:12]
        ]
        comment_samples = [c.get("content", "")[:120] for c in comments[:120] if c.get("content")]

        system_prompt = (
            "你是中文社媒评论分析师。输出必须是JSON，且只能输出JSON对象。"
            "请基于给定统计与样本，给出高质量洞察，不要编造数据。"
        )
        user_prompt = json.dumps(
            {
                "task": "增强小红书评论分析报告",
                "keyword": keyword,
                "base_report": base_report,
                "post_samples": post_samples,
                "comment_samples": comment_samples,
                "output_schema": {
                    "ai_summary": "string",
                    "ai_insights": ["string"],
                    "ai_recommendations": ["string"],
                    "consumer_needs": ["string"],
                },
            },
            ensure_ascii=False,
        )

        text = self._call_text(system_prompt=system_prompt, user_prompt=user_prompt, expect_json=True)
        data = self._parse_json_from_text(text)
        return {
            "ai_summary": str(data.get("ai_summary", "")).strip(),
            "ai_insights": [str(x).strip() for x in data.get("ai_insights", []) if str(x).strip()][:8],
            "ai_recommendations": [str(x).strip() for x in data.get("ai_recommendations", []) if str(x).strip()][:8],
            "consumer_needs": [str(x).strip() for x in data.get("consumer_needs", []) if str(x).strip()][:8],
        }

    def answer_question_with_ai(self, question: str, context: Dict[str, Any]) -> str:
        system_prompt = (
            "你是中文数据分析助手。请基于提供的结构化数据和评论样本回答问题。"
            "要求：1) 先给结论；2) 给2-5条证据；3) 不确定就明确说。"
        )
        user_prompt = json.dumps(
            {
                "question": question,
                "context": context,
                "output_format": "plain_text",
            },
            ensure_ascii=False,
        )
        return self._call_text(system_prompt=system_prompt, user_prompt=user_prompt, expect_json=False).strip()
