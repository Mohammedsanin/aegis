# AI setup (optional)

Aegis answers every supported question **without any AI**. An AI model has exactly one optional job: when the
wording of a question isn't recognised, it rewrites the question into a form the system supports. The answer then
shows **Read as "…"** so the reader can check the interpretation. The model never sees a document and never supplies
a fact, so whichever model you choose, an answer can only contain what the documents say.

## "If I share the GitHub link, will the LLM work?"

A GitHub link shares the **source code**, not a running app. What each person gets:

| | After `git clone` | Why |
|---|---|---|
| The app, all answers, exports | ✅ works after `pip install -r requirements.txt` and `python -m aegis serve` | the built frontend (`frontend/dist`) is in the repo, so Node isn't needed |
| Local model (Qwen2.5-1.5B) | ❌ not included; needs a one-time setup (below) | the 1 GB model file is too large for git and is ignored (`.hf_cache/`) |
| Ollama | only if that person runs Ollama on their machine | |
| Cloud API / Claude | ✅ if that person enters **their own** API key in Settings | keys are never in the repo |

GitHub itself does not run Python, so a GitHub page (or GitHub Pages) cannot host the app. To give people a link
that works without installing anything, deploy the server somewhere (any machine or cloud VM that can run
`python -m aegis serve --host 0.0.0.0`). In that case:

- the **local model runs on the server**, not on the visitor's computer, so the server's owner sets it up once;
- each **visitor can bring their own API key** in Settings → AI assistance, and it is used only for their requests;
- set `AEGIS_LLM_LOCK=1` on a public server to stop visitors from pointing it at arbitrary URLs. They can then use
  only "Off" or the server's own configured provider.

## Choose a provider (Settings → AI assistance)

Open the **AI assistance** card at the bottom of the sidebar, or go to `#/ask?settings=ai`.

| Provider | Cost | Privacy | Setup |
|---|---|---|---|
| **Off** (default) | free | nothing leaves the server | none |
| **Local model** | free | nothing leaves the server | install llama.cpp + download 1 GB (guided in the app) |
| **Ollama** | free | local | install Ollama, `ollama pull qwen2.5:7b` |
| **Cloud API** | depends on the provider; Groq, Gemini, Mistral and OpenRouter have free tiers | the question and a list of component names go to the provider | paste a key |
| **Claude** | paid | the same as Cloud API | paste an Anthropic key |

Every provider has a **Test connection** button. It sends one sample paraphrase through the provider and the
planner, exactly as a real question would be processed, and shows the rewrite and the time it took.

### Local model, step by step

The settings panel shows these steps with live status:

1. **Install the runtime** where the server runs, then restart the server:
   ```
   pip install llama-cpp-python --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu
   ```
   The extra index gives a prebuilt CPU wheel, so no compiler is needed. On CPUs without AVX-512, newer wheels can
   crash with "illegal instruction". If that happens, pin `llama-cpp-python==0.3.19`.
2. **Download the model**: click *Download model* (with a progress bar), or run
   `python -m aegis llm-setup --download`.
   It is saved under `.hf_cache/` in the repo.
3. **Test connection.** The first question after a server restart takes about 10 s while the model loads. After
   that, a rewrite takes 1–3 s on a laptop CPU.

### Cloud API

Pick a preset (OpenAI, Groq, OpenRouter, Google Gemini, Together AI, Mistral) or **Other** for any
OpenAI-compatible endpoint (LM Studio, vLLM, a llama.cpp server). Paste a key and click **Load models** to choose
from the models the provider actually offers; model names change too often to hard-code.

### Where the key goes

- It is stored **in your browser only**: in `localStorage` with "Remember on this device", otherwise in
  `sessionStorage`, which is cleared when the tab closes.
- It is sent to the Aegis server **in the body of a POST request**, together with a question. It never appears in a
  URL, so it isn't written to server logs or browser history. The server uses it for that one request and doesn't
  store it.
- The provider receives only the question and the system prompt, which lists the supported question forms and the
  component names. It never receives the documents.

## Server-wide defaults (for whoever runs the server)

Copy `.env.example` to `.env` (it is git-ignored) or set environment variables:

```
AEGIS_LLM_PROVIDER=openai            # off | local | ollama | openai | anthropic
AEGIS_LLM_BASE_URL=https://api.groq.com/openai/v1
AEGIS_LLM_MODEL=llama-3.3-70b-versatile
AEGIS_LLM_API_KEY=...                # or OPENAI_API_KEY / ANTHROPIC_API_KEY
AEGIS_LLM_LOCK=1                     # optional: ignore browser-supplied providers
```

The Settings panel then offers **Server default**. Browsers can use that provider without ever seeing the key. The
CLI (`python -m aegis ask "…" --oss`) and the evaluation (`python -m eval.run_eval --oss`) use the same setting, and
fall back to the local model when it is off.

## When something goes wrong

A provider failure never costs you the answer: you get the document-only result plus a message saying what went
wrong. The common messages are: the key was rejected, the model name is unknown, the rate limit or quota was
reached, the provider couldn't be reached, or llama.cpp isn't installed.
