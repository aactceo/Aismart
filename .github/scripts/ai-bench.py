#!/usr/bin/env python3
"""Measures local models the way Nour uses them: cold load, time to the first word,
words per second, and a sample answer in Arabic and English. Writes a Markdown table."""
import json, sys, time, urllib.request

URL = "http://127.0.0.1:11434"
PROMPTS = {
    "ar": "اكتب ثلاث نصائح قصيرة لتنظيم الوقت في العمل.",
    "en": "Write three short tips for managing time at work.",
}


def stream(model, prompt, think):
    body = {"model": model, "messages": [{"role": "user", "content": prompt}], "stream": True,
            "keep_alive": "10m", "options": {"num_ctx": 4096, "num_predict": 200}}
    if think is not None:
        body["think"] = think
    req = urllib.request.Request(URL + "/api/chat", json.dumps(body).encode(), {"Content-Type": "application/json"})
    t0 = time.monotonic(); first = None; text = ""; final = {}
    with urllib.request.urlopen(req, timeout=900) as r:
        for line in r:
            d = json.loads(line)
            piece = d.get("message", {}).get("content", "")
            if piece and first is None:
                first = time.monotonic() - t0
            text += piece
            if d.get("done"):
                final = d
    tps = final.get("eval_count", 0) / max(final.get("eval_duration", 1) / 1e9, 1e-9)
    return {"first_s": round(first or 0, 2), "total_s": round(time.monotonic() - t0, 2), "tok_s": round(tps, 1),
            "load_s": round(final.get("load_duration", 0) / 1e9, 2), "text": text.strip()}


def main(models):
    rows, samples = [], []
    for m in models:
        think = False if m.startswith("qwen3") else None
        unload = urllib.request.Request(URL + "/api/generate", json.dumps({"model": m, "keep_alive": 0}).encode(),
                                        {"Content-Type": "application/json"})
        urllib.request.urlopen(unload, timeout=120).read()
        cold = stream(m, PROMPTS["ar"], think)          # includes loading the model
        warm = {k: stream(m, p, think) for k, p in PROMPTS.items()}
        rows.append(f"| {m} | {cold['load_s']} | {cold['first_s']} | {warm['ar']['first_s']} | {warm['ar']['tok_s']} | {warm['en']['tok_s']} |")
        samples.append(f"### {m}\n\n**ar:**\n\n{warm['ar']['text']}\n\n**en:**\n\n{warm['en']['text']}\n")
        print(m, json.dumps({"cold": cold, "warm": warm}, ensure_ascii=False)[:2000], flush=True)
    out = ["| model | load (s) | first word, cold (s) | first word, warm (s) | tokens/s ar | tokens/s en |",
           "|---|---|---|---|---|---|", *rows, "", *samples]
    print("\n".join(out))
    return "\n".join(out)


if __name__ == "__main__":
    md = main(sys.argv[1:])
    with open("ai-bench.md", "w") as fh:
        fh.write(md)
