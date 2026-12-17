"""Command line interface.

  python -m aegis build                       ingest dataset -> build/kb.json
  python -m aegis ask "question" [--json]     deterministic agent (default)
  python -m aegis ask "question" --llm        Claude tool-use agent over the same KB tools (needs credentials)
  python -m aegis entity PS-04A               everything the KB knows about an entity
  python -m aegis conflicts                   all conflict records
  python -m aegis serve [--port 8000] [--host 127.0.0.1]   web UI + JSON API
  python -m aegis llm-setup [--download]      optional AI: show what is installed; download the local model
  python -m aegis eval                        run the evaluation harness
"""
from __future__ import annotations

import argparse
import json
import sys


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="aegis")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("build")
    a = sub.add_parser("ask")
    a.add_argument("question")
    a.add_argument("--json", action="store_true")
    a.add_argument("--llm", action="store_true", help="Claude tool-use agent (needs credentials)")
    a.add_argument("--oss", action="store_true", help="open-source local LLM fallback (Qwen2.5 GGUF via llama.cpp, or Ollama)")
    e = sub.add_parser("entity")
    e.add_argument("surface")
    sub.add_parser("conflicts")
    s = sub.add_parser("serve")
    s.add_argument("--port", type=int, default=8000)
    s.add_argument("--host", default="127.0.0.1", help="0.0.0.0 to serve other machines")
    ls = sub.add_parser("llm-setup")
    ls.add_argument("--download", action="store_true", help="download the local model (~1 GB)")
    sub.add_parser("eval")
    args = ap.parse_args(argv)

    if args.cmd == "build":
        from .kb import build
        build()
    elif args.cmd == "ask":
        if args.llm:
            from .llm_agent import ask_llm
            out = ask_llm(args.question)
            print(json.dumps(out, indent=1, default=str) if args.json else out["answer"])
            return
        from .agent import Agent, render_text
        if args.oss:
            from .oss_llm import ask_with_oss_llm
            out = ask_with_oss_llm(Agent(), args.question)
            if out.get("llm", {}).get("used"):
                print(f"[open-source LLM: {out['llm'].get('backend')} -> \"{out['llm'].get('rewrite')}\" "
                      f"accepted={out['llm'].get('accepted')} ({out['llm'].get('seconds')} s)]\n")
        else:
            out = Agent().ask(args.question)
        print(json.dumps(out, indent=1, default=str) if args.json else render_text(out))
    elif args.cmd == "entity":
        from .kb import KB
        kb = KB()
        r = kb.resolve(args.surface)
        print(json.dumps(r, indent=1, default=str))
        for m in r["matches"]:
            eid = m["entity"]
            ent = kb.entities[eid]
            print(f"\n== {eid} ({ent.etype}) {ent.name}  part_of={ent.__dict__.get('part_of')}")
            for al in ent.aliases:
                print(f"   alias '{al.surface}' rule={al.rule} conf={al.confidence} ev={al.evidence[:3]} {al.note}")
            for d in ent.distinct_from:
                print(f"   DISTINCT FROM {d['entity']}: {d['reason']}")
            for c in kb.get_claims(eid):
                print(f"   {c.claim_id} {c.predicate} = {json.dumps(c.value, default=str)[:90]} "
                      f"[{c.scope.label()}; {c.kind}/{c.status}; {c.doc_id}]")
            print(f"   mentioned in: {kb.docs_mentioning(eid)}")
    elif args.cmd == "conflicts":
        from .kb import KB
        for x in KB().conflicts:
            print(f"{x.conflict_id} [{x.kind}] {x.subject}.{x.predicate}\n   {x.explanation}\n   -> {x.resolution}\n")
    elif args.cmd == "serve":
        from .server import serve
        serve(args.port, args.host)
    elif args.cmd == "llm-setup":
        _llm_setup(args.download)
    elif args.cmd == "eval":
        import runpy
        runpy.run_module("eval.run_eval", run_name="__main__")


def _llm_setup(download: bool):
    from . import llm_providers as P
    st = P.status()
    L, O = st["local"], st["ollama"]
    ok = lambda b: "yes" if b else "no"
    print("Optional AI - see docs/AI_SETUP.md. Without it, every supported question is still answered.\n")
    print(f"Server default provider : {st['server_default']['provider']} (AEGIS_LLM_PROVIDER)")
    print(f"Local: llama.cpp installed: {ok(L['installed'])}")
    if not L["installed"]:
        print(f"       install with: {L['install_cmd']}")
    print(f"Local: model downloaded   : {ok(L['downloaded'])}" + (f" ({L['size_mb']} MB)" if L["downloaded"] else ""))
    print(f"Ollama running            : {ok(O['running'])}" + (f" - models: {', '.join(O['models'])}" if O["models"] else ""))
    print(f"Cloud packages            : openai {ok(st['packages']['openai'])}, anthropic {ok(st['packages']['anthropic'])}")
    if download and not L["downloaded"]:
        print(f"\nDownloading {L['repo']}/{L['file']} to {L['cache_dir']} ...")
        P._download()
        print("Done." if P.local_model_path() else f"Failed: {P._DL['error']}")
    elif not L["downloaded"]:
        print("\nRun `python -m aegis llm-setup --download` to fetch the local model, or use Settings in the web UI.")


if __name__ == "__main__":
    main()
