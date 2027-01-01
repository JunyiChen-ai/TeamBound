"""Small OpenAI-compatible Chat Completions client. No implicit credentials."""

import json
import os
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


class _NoRedirect(HTTPRedirectHandler):
    # A redirected credential must never be sent to another host.
    def redirect_request(self, *args, **kwargs):
        return None


class Chat:
    """Callable (system, user) -> text configured by MODEL_* or JUDGE_*."""

    def __init__(self, role):
        if role not in ("MODEL", "JUDGE"):
            raise ValueError("Unknown endpoint role")
        self.role = role
        self.name = os.getenv(role + "_NAME", "").strip()
        base = os.getenv(role + "_BASE_URL", "").strip().rstrip("/")
        if not self.name or not base:
            raise ValueError(f"Set {role}_NAME and {role}_BASE_URL (including the API prefix)")
        url = urlsplit(base)
        if (not url.hostname or url.username is not None or url.query or url.fragment
                or url.scheme not in ("https", "http")):
            raise ValueError(f"Invalid {role}_BASE_URL. Use a base URL without credentials or query")
        if url.scheme == "http" and url.hostname not in ("localhost", "127.0.0.1", "::1"):
            raise ValueError(f"Use HTTPS for non-local {role}_BASE_URL")
        self.url = base + "/chat/completions"
        self.headers = {"Content-Type": "application/json"}
        key = os.getenv(role + "_API_KEY")
        if key:
            self.headers["Authorization"] = "Bearer " + key
        options = json.loads(os.getenv(role + "_OPTIONS", "{}"))
        if not isinstance(options, dict) or options.keys() & {"model", "messages", "stream", "n"}:
            raise ValueError(f"{role}_OPTIONS must be a JSON object without model/messages/stream/n")
        self.options = options
        self.opener = build_opener(_NoRedirect())
        self.calls = 0

    def __call__(self, system, user):
        self.calls += 1
        body = dict(self.options, model=self.name, messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ])
        req = Request(self.url, data=json.dumps(body).encode(), headers=self.headers)
        for attempt in range(3):
            try:
                with self.opener.open(req, timeout=180) as response:
                    raw = response.read()
                break
            except HTTPError as exc:
                exc.close()
                if exc.code not in (429, 500, 502, 503, 504) or attempt == 2:
                    raise RuntimeError(f"{self.role} returned HTTP {exc.code}. Check endpoint, "
                                       "credentials, model name and options.") from None
            except (URLError, TimeoutError, ConnectionError):
                if attempt == 2:
                    raise RuntimeError(f"{self.role} connection failed or timed out") from None
            time.sleep(2 ** attempt)
        try:
            choice = json.loads(raw)["choices"][0]
            content = choice["message"]["content"]
            reason = choice.get("finish_reason")
        except (ValueError, KeyError, TypeError, IndexError, AttributeError):
            raise RuntimeError(f"{self.role} returned an invalid Chat Completions response") from None
        if reason == "length":
            raise RuntimeError(f"{self.role} truncated output. Increase the output budget in {self.role}_OPTIONS")
        if not isinstance(content, str) or not content.strip() or reason not in ("stop", None):
            raise RuntimeError(f"{self.role} did not return a completed text response")
        return content
