"""LLM providers for the question normaliser, plus setup helpers (status, model download, connection test).

The LLM has exactly one job in this system: when the deterministic planner does not recognise the
wording of a question, rewrite it into a supported question form (see oss_llm.py). It never sees a
document and never supplies a fact, so any provider can be plugged in without changing what an
answer may claim.

Providers
  off        deterministic only (default; works everywhere, no setup)
  local      Qwen2.5-1.5B-Instruct GGUF in-process via llama.cpp on CPU. Free, offline after a ~1 GB
             one-time download. Needs `pip install llama-cpp-python` on the machine running the server.
  ollama     a local Ollama server (OpenAI-compatible endpoint), e.g. `ollama pull qwen2.5:7b`
  openai     any OpenAI-compatible API with a key: OpenAI, Groq, OpenRouter, Google Gemini, Together,
             Mistral, LM Studio, vLLM ... (base URL + key + model)
  anthropic  Claude via the Anthropic SDK (API key)

Where settings come from
  * the browser: the Settings panel sends {provider, base_url, model, api_key} with each question.
    The server uses it for that request only and never stores or logs it;
  * the server's environment (or a .env file in the repo root): AEGIS_LLM_PROVIDER, AEGIS_LLM_MODEL,
    AEGIS_LLM_BASE_URL, AEGIS_LLM_API_KEY (or ANTHROPIC_API_KEY / OPENAI_API_KEY). The browser can
    select this with provider "server" without ever seeing the key;
  * AEGIS_LLM_LOCK=1 makes the server ignore browser-supplied providers (for public deployments:
    stops visitors pointing the server at arbitrary URLs).
"""
from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .config import ROOT

HF_CACHE = ROOT / ".hf_cache"
os.environ.setdefault("HF_HOME", str(HF_CACHE))   # before any huggingface_hub import

try:   # optional .env support for server-side defaults
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env", override=False)
except Exception:   # python-dotenv not installed: environment variables still work
    pass

LOCAL_REPO = os.environ.get("AEGIS_LOCAL_MODEL_REPO", "Qwen/Qwen2.5-1.5B-Instruct-GGUF")   # Apache-2.0
LOCAL_FILE = os.environ.get("AEGIS_LOCAL_MODEL_FILE", "qwen2.5-1.5b-instruct-q4_k_m.gguf")
OLLAMA_URL = os.environ.get("AEGIS_OLLAMA_URL", "http://127.0.0.1:11434")
DEFAULT_CLAUDE = "claude-opus-5-5"
PROVIDERS = ("off", "local", "ollama", "openai", "anthropic")
# models that accept the server-side refusal fallback (see README, "LLM layer")
_FALLBACK_MODELS = ("claude-fable-5", "claude-mythos-5", "claude-opus-5", "claude-sonnet-5-5")


class LLMError(Exception):
    """A provider problem explained in words a user can act on."""


@dataclass(frozen=True)
class LLMConfig:
    provider: str = "off"
    model: str = ""
    base_url: str = ""
    api_key: str = ""

    def public(self) -> dict:   # safe to return to a browser
        return {"provider": self.provider, "model": self.model, "base_url": self.base_url,
                "has_key": bool(self.api_key)}


def server_config() -> LLMConfig:
    p = os.environ.get("AEGIS_LLM_PROVIDER", "").strip().lower()
    if not p:   # legacy variable from earlier versions
        p = {"llamacpp": "local", "openai": "openai"}.get(os.environ.get("AEGIS_LLM_BACKEND", "").strip().lower(), "off")
    if p not in PROVIDERS:
        p = "off"
    key = os.environ.get("AEGIS_LLM_API_KEY") or (os.environ.get("ANTHROPIC_API_KEY") if p == "anthropic"
                                                  else os.environ.get("OPENAI_API_KEY") if p == "openai" else "") or ""
    return LLMConfig(p, os.environ.get("AEGIS_LLM_MODEL", ""), os.environ.get("AEGIS_LLM_BASE_URL", ""), key)


def locked() -> bool:
    return os.environ.get("AEGIS_LLM_LOCK", "").strip() in ("1", "true", "yes")


def resolve_config(body: dict | None) -> LLMConfig:
    """Turn the browser's settings into a config. provider 'server' = use the server's own settings."""
    body = body or {}
    p = str(body.get("provider") or "off").lower()
    if p == "server" or (locked() and p != "off"):
        return server_config()
    if p not in PROVIDERS:
        raise LLMError(f"Unknown provider '{p}'. Use one of: {', '.join(PROVIDERS)}.")
    return LLMConfig(p, str(body.get("model") or "").strip(), str(body.get("base_url") or "").strip().rstrip("/"),
                     str(body.get("api_key") or "").strip())


# =============================================================================== backends
class LlamaCppBackend:
    def __init__(self, repo=LOCAL_REPO, filename=LOCAL_FILE):
        try:
            from llama_cpp import Llama
        except ImportError as e:
            raise LLMError("The local model needs llama-cpp-python on the machine running the server. Install it with: "
                           "pip install llama-cpp-python --extra-index-url "
                           "https://abetlen.github.io/llama-cpp-python/whl/cpu") from e
        self.llm = Llama.from_pretrained(repo_id=repo, filename=filename, cache_dir=str(HF_CACHE / "hub"),
                                         n_ctx=4096, n_threads=max(2, (os.cpu_count() or 4) - 1), verbose=False)
        self.name = f"local · {filename.replace('.gguf', '')}"

    def chat(self, system, user, max_new_tokens=96):
        r = self.llm.create_chat_completion(messages=[{"role": "system", "content": system},
                                                      {"role": "user", "content": user}],
                                            temperature=0.0, max_tokens=max_new_tokens)
        return r["choices"][0]["message"]["content"] or ""


@lru_cache(maxsize=1)
def _local_backend():
    return LlamaCppBackend()


class OpenAICompatBackend:
    def __init__(self, base_url, api_key, model, label):
        try:
            from openai import OpenAI
        except ImportError as e:
            raise LLMError("This provider needs the openai package: pip install openai") from e
        if not model:
            raise LLMError("Choose a model name for this provider (Settings → Model).")
        self.client = OpenAI(base_url=base_url, api_key=api_key or "not-needed", timeout=40, max_retries=1)
        self.model = model
        self.name = f"{label} · {model}"

    def chat(self, system, user, max_new_tokens=96):
        try:
            r = self.client.chat.completions.create(model=self.model, temperature=0, max_tokens=max_new_tokens,
                                                    messages=[{"role": "system", "content": system},
                                                              {"role": "user", "content": user}])
        except Exception as e:
            raise LLMError(_explain(e)) from e
        return r.choices[0].message.content or ""


class AnthropicBackend:
    def __init__(self, api_key, model):
        try:
            import anthropic
        except ImportError as e:
            raise LLMError("Claude needs the anthropic package: pip install anthropic") from e
        # no key given: the SDK falls back to ANTHROPIC_API_KEY or an `ant auth login` profile
        self.client = anthropic.Anthropic(api_key=api_key) if api_key else anthropic.Anthropic()
        self.model = model or DEFAULT_CLAUDE
        self.name = f"Claude · {self.model}"

    def chat(self, system, user, max_new_tokens=96):
        msgs = [{"role": "user", "content": user}]
        try:
            if self.model.startswith(_FALLBACK_MODELS):
                r = self.client.beta.messages.create(
                    model=self.model, max_tokens=4000, system=system, messages=msgs,
                    output_config={"effort": "low"},   # a short rewrite; thinking depth isn't needed
                    betas=["server-side-fallback-2026-07-01"], fallbacks="default")
            else:
                r = self.client.messages.create(model=self.model, max_tokens=4000, system=system, messages=msgs)
        except Exception as e:
            raise LLMError(_explain(e)) from e
        if r.stop_reason == "refusal":
            return ""
        return "".join(b.text for b in r.content if b.type == "text")


def _explain(e: Exception) -> str:
    s = str(e)
    low = s.lower()
    status = getattr(e, "status_code", None)
    if status == 401 or "invalid api key" in low or "incorrect api key" in low or "authentication" in low:
        return "The provider rejected the API key. Check that it is correct and active."
    if status == 404 or "model_not_found" in low or "does not exist" in low:
        return "The provider doesn't recognise that model name. Use 'Load models' to pick one it offers."
    if status == 429 or "rate limit" in low or "quota" in low:
        return "The provider's rate limit or quota was reached. Wait a moment, or check your plan."
    if "connect" in low or "timed out" in low or "timeout" in low:
        return "Couldn't reach the provider at that address. Check the base URL and your connection."
    return s[:300]


def make_backend(cfg: LLMConfig):
    p = cfg.provider
    if p == "off":
        raise LLMError("AI assistance is off.")
    if p == "local":
        if cfg.model and cfg.model != LOCAL_FILE:
            return LlamaCppBackend(filename=cfg.model)
        return _local_backend()
    if p == "ollama":
        base = (cfg.base_url or OLLAMA_URL).rstrip("/")
        return OpenAICompatBackend(base if base.endswith("/v1") else base + "/v1", "ollama", cfg.model or "qwen2.5:7b",
                                   "Ollama")
    if p == "openai":
        if not cfg.base_url:
            raise LLMError("Enter the provider's base URL (for example https://api.openai.com/v1).")
        host = cfg.base_url.split("//")[-1].split("/")[0]
        return OpenAICompatBackend(cfg.base_url, cfg.api_key, cfg.model, host)
    if p == "anthropic":
        return AnthropicBackend(cfg.api_key, cfg.model)
    raise LLMError(f"Unknown provider '{p}'.")


# =============================================================================== setup helpers
def _llama_installed() -> bool:
    import importlib.util
    return importlib.util.find_spec("llama_cpp") is not None


def local_model_path() -> str | None:
    try:
        from huggingface_hub import try_to_load_from_cache
        p = try_to_load_from_cache(LOCAL_REPO, LOCAL_FILE, cache_dir=str(HF_CACHE / "hub"))
        return p if isinstance(p, str) and Path(p).exists() else None
    except Exception:
        return None


def ollama_status() -> dict:
    import json
    import urllib.request
    try:
        with urllib.request.urlopen(OLLAMA_URL + "/api/tags", timeout=0.6) as r:
            models = [m["name"] for m in json.loads(r.read()).get("models", [])]
        return {"running": True, "url": OLLAMA_URL, "models": models}
    except Exception:
        return {"running": False, "url": OLLAMA_URL, "models": []}


def status() -> dict:
    path = local_model_path()
    srv = server_config()
    return {
        "locked": locked(),
        "server_default": srv.public(),
        "local": {"installed": _llama_installed(), "downloaded": bool(path),
                  "size_mb": round(Path(path).stat().st_size / 2 ** 20) if path else None,
                  "repo": LOCAL_REPO, "file": LOCAL_FILE, "cache_dir": str(HF_CACHE),
                  "loaded": _local_backend.cache_info().currsize > 0,
                  "install_cmd": "pip install llama-cpp-python --extra-index-url "
                                 "https://abetlen.github.io/llama-cpp-python/whl/cpu",
                  "download": dict(_DL)},
        "ollama": ollama_status(),
        "packages": {"openai": _has("openai"), "anthropic": _has("anthropic")},
    }


def _has(mod):
    import importlib.util
    return importlib.util.find_spec(mod) is not None


# ---- local model download with progress (one at a time)
_DL: dict = {"state": "idle", "done_mb": 0, "total_mb": None, "error": None}
_DL_LOCK = threading.Lock()


def start_local_download() -> dict:
    with _DL_LOCK:
        if _DL["state"] == "downloading":
            return dict(_DL)
        if local_model_path():
            _DL.update(state="done", error=None)
            return dict(_DL)
        _DL.update(state="downloading", done_mb=0, total_mb=None, error=None)
    threading.Thread(target=_download, daemon=True).start()
    threading.Thread(target=_watch, daemon=True).start()
    return dict(_DL)


def _download():
    try:
        from huggingface_hub import get_hf_file_metadata, hf_hub_download, hf_hub_url
        try:
            _DL["total_mb"] = round(get_hf_file_metadata(hf_hub_url(LOCAL_REPO, LOCAL_FILE)).size / 2 ** 20)
        except Exception:
            pass
        hf_hub_download(LOCAL_REPO, LOCAL_FILE, cache_dir=str(HF_CACHE / "hub"))
        _DL.update(state="done", done_mb=_DL["total_mb"] or _DL["done_mb"])
    except Exception as e:
        _DL.update(state="error", error=_explain(e))


def _watch():
    blobs = HF_CACHE / "hub" / ("models--" + LOCAL_REPO.replace("/", "--")) / "blobs"
    while _DL["state"] == "downloading":
        try:
            size = sum(f.stat().st_size for f in blobs.glob("*.incomplete"))
            if size:
                _DL["done_mb"] = round(size / 2 ** 20)
        except Exception:
            pass
        time.sleep(0.5)


def list_models(cfg: LLMConfig) -> list[str]:
    if cfg.provider == "ollama":
        return ollama_status()["models"]
    if cfg.provider == "local":
        return [LOCAL_FILE]
    if cfg.provider == "anthropic":
        try:
            import anthropic
            c = anthropic.Anthropic(api_key=cfg.api_key) if cfg.api_key else anthropic.Anthropic()
            return [m.id for m in c.models.list(limit=50)]
        except Exception as e:
            raise LLMError(_explain(e)) from e
    if cfg.provider == "openai":
        if not cfg.base_url:
            raise LLMError("Enter the provider's base URL first.")
        try:
            from openai import OpenAI
            c = OpenAI(base_url=cfg.base_url, api_key=cfg.api_key or "not-needed", timeout=20, max_retries=0)
            return sorted(m.id for m in c.models.list())
        except Exception as e:
            raise LLMError(_explain(e)) from e
    return []


TEST_QUESTION = "how many bar does the pump run at these days"


def test(cfg: LLMConfig, kb) -> dict:
    """Round-trip one paraphrase through the provider and the planner, as a real question would."""
    from .oss_llm import QuestionNormalizer
    t = time.perf_counter()
    backend = make_backend(cfg)
    rw = QuestionNormalizer(kb, backend).rewrite(TEST_QUESTION)
    return {"ok": True, "backend": backend.name, "question": TEST_QUESTION, "rewrite": rw["rewrite"],
            "seconds": round(time.perf_counter() - t, 2)}
