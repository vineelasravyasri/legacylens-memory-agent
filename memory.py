"""Hindsight memory layer: retain / recall / reflect, with a local JSON backup for offline demos."""
import json, os, time
from pathlib import Path
from dotenv import load_dotenv
load_dotenv()

BANK_ID = "core-banking-cobol"
LOG = Path(__file__).parent / "cache" / "local_memory_log.json"
_client = None
last_error = ""


def _hs():
    global _client
    if _client is None:
        from hindsight_client import Hindsight
        _client = Hindsight(base_url=os.getenv("HINDSIGHT_BASE_URL", "https://api.hindsight.vectorize.io"),
                            api_key=os.getenv("HINDSIGHT_API_KEY"), timeout=60)
        try:
            _client.create_bank(bank_id=BANK_ID, name="Core Banking COBOL",
                                mission="Remember domain rules, variable meanings and corrections for a bank's legacy COBOL programs.")
        except Exception:
            pass  # bank may already exist
    return _client


def _read():
    try:
        return json.loads(LOG.read_text())
    except Exception:
        return []


def local_rules():
    return _read()


def retain_knowledge(text):
    """Save a rule taught by an engineer. Always logged locally; sent to Hindsight when available."""
    global last_error
    LOG.parent.mkdir(exist_ok=True)
    rules = _read()
    rules.append({"text": text, "time": time.strftime("%Y-%m-%d %H:%M:%S")})
    LOG.write_text(json.dumps(rules, indent=2))
    if not os.getenv("HINDSIGHT_API_KEY"):
        last_error = "No HINDSIGHT_API_KEY: saved to local log only."
        return False
    try:
        _hs().retain(bank_id=BANK_ID, content=text, context="Senior engineer correction about COBOL domain rules")
        last_error = ""
        return True
    except Exception as e:
        last_error = f"Hindsight retain failed ({e}); saved locally."
        return False


def recall_knowledge(query):
    """Return a list of remembered rules relevant to the COBOL code (Hindsight first, local log as fallback)."""
    global last_error
    if os.getenv("HINDSIGHT_API_KEY"):
        try:
            res = _hs().recall(bank_id=BANK_ID, query=query[:1500], max_tokens=1500)
            facts = [r.text for r in res.results if r.text]
            if facts:
                last_error = ""
                return facts
        except Exception as e:
            last_error = f"Hindsight recall failed ({e}); using local log."
    words = {w for w in query.upper().replace("\n", " ").split() if len(w) > 3}
    return [r["text"] for r in _read() if any(w in r["text"].upper() for w in words)]


def reflect_on_codebase():
    """Ask Hindsight to synthesise what it has learned (falls back to a plain list)."""
    if os.getenv("HINDSIGHT_API_KEY"):
        try:
            res = _hs().reflect(bank_id=BANK_ID, query="Summarise everything you know about this bank's COBOL variables, rates and business rules.")
            if res.text:
                return res.text
        except Exception as e:
            return f"Hindsight reflect failed ({e}).\n\n" + "\n".join(f"- {r['text']}" for r in _read())
    rules = _read()
    return "\n".join(f"- {r['text']}" for r in rules) or "Nothing learned yet."
