"""Groq LLM client: injects recalled Hindsight memories and returns structured JSON."""
import json, os
from dotenv import load_dotenv
load_dotenv()

MODELS = ["openai/gpt-oss-120b", "qwen/qwen3-32b"]

SYSTEM = """You are LegacyLens, an expert COBOL analyst for banks and insurers.
Return ONLY a JSON object with these keys:
"explanation": plain-English explanation of the program (string, 4-8 sentences),
"applied_rules": list of strings, each a remembered rule you used (empty if none),
"steps": list of short step strings describing the program flow in order,
"mermaid": "a valid Mermaid flowchart (starts with 'flowchart TD'). ALWAYS wrap EVERY node label in double quotes like A[\"Start\"] --> B{\"Credit Score >= 750?\"} --> C[\"Apply Discount\"]. Never use unquoted special characters or parentheses.",
"python_code": Python source defining def calculate(inputs): taking a dict of Decimal values and returning a dict of Decimal results.
   Rules: NO imports; Decimal, ROUND_HALF_UP and ROUND_DOWN are already available; use Decimal arithmetic only.
"inputs": dict mapping each input name used in calculate() to its default numeric value taken from the COBOL VALUE clauses,
"tests": list of 2 objects {"inputs": {...}, "expected": {...}} with expected outputs computed carefully.
If REMEMBERED RULES are given, treat them as ground truth from senior engineers and use them in the explanation."""


def analyze(cobol, memories):
    from groq import Groq
    client = Groq(api_key=os.getenv("GROQ_API_KEY"))
    mem = "\n".join(f"- {m}" for m in memories) if memories else "(none)"
    user = f"REMEMBERED RULES:\n{mem}\n\nCOBOL PROGRAM:\n{cobol}"
    last = None
    for model in MODELS:
        for _ in range(2):
            try:
                r = client.chat.completions.create(model=model, temperature=0.1,
                    response_format={"type": "json_object"},
                    messages=[{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}])
                data = json.loads(r.choices[0].message.content)
                for k, d in [("explanation", ""), ("applied_rules", []), ("steps", []), ("mermaid", ""),
                             ("python_code", ""), ("inputs", {}), ("tests", [])]:
                    data.setdefault(k, d)
                data["model"] = model
                return data
            except Exception as e:
                last = e
    raise RuntimeError(f"All Groq models failed: {last}")
