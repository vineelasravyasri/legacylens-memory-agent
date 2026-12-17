"""Safe What-If runner: AST filter + isolated subprocess + 3-second timeout, Decimal maths."""
import ast, json, subprocess, sys
from decimal import Decimal, InvalidOperation

BANNED = {"open", "eval", "exec", "compile", "__import__", "input", "globals", "locals", "getattr", "setattr", "os", "sys", "subprocess"}

CHILD = r'''
import sys, json, builtins
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, ROUND_DOWN
p = json.load(sys.stdin)
ok = "abs min max round int float str len range sum bool dict list tuple enumerate zip pow divmod".split()
safe = {k: getattr(builtins, k) for k in ok}
g = {"__builtins__": safe, "Decimal": Decimal, "ROUND_HALF_UP": ROUND_HALF_UP, "ROUND_DOWN": ROUND_DOWN}
def _to_val(v):
    try:
        d = Decimal(str(v))
        return d if d.is_finite() else str(v)
    except (InvalidOperation, ValueError, TypeError):
        return str(v)
exec(p["code"], g)
out = g["calculate"]({k: _to_val(v) for k, v in p["inputs"].items()})
print(json.dumps({k: str(v) for k, v in out.items()}))
'''


def _to_val(v):
    """Convert numeric values to finite Decimal, keeping non-numeric strings as str."""
    try:
        d = Decimal(str(v))
        return d if d.is_finite() else str(v)
    except (InvalidOperation, ValueError, TypeError):
        return str(v)


def check_code(code):
    """Layer 1: static AST filtering. Returns an error string, or '' if safe."""
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        return f"Syntax error: {e}"
    for n in ast.walk(tree):
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            return "Imports are not allowed."
        if isinstance(n, ast.Name) and n.id in BANNED:
            return f"Blocked name: {n.id}"
        if isinstance(n, ast.Attribute) and n.attr.startswith("__"):
            return "Dunder attributes are blocked."
    return ""


def run_calculation(code, inputs):
    """Returns (result_dict, error). Layers 2+3: isolated child process, 3 s timeout."""
    err = check_code(code)
    if err:
        return None, err
    try:
        p = subprocess.run([sys.executable, "-I", "-c", CHILD], input=json.dumps({"code": code, "inputs": inputs}),
                           capture_output=True, text=True, timeout=3)
    except subprocess.TimeoutExpired:
        return None, "Timed out after 3 seconds."
    if p.returncode != 0:
        return None, (p.stderr.strip().splitlines() or ["Run failed"])[-1]
    return {k: _to_val(v) for k, v in json.loads(p.stdout).items()}, ""


def auto_test(code, tests):
    """Run LLM-generated test cases. Returns (passed, total)."""
    passed = 0
    for t in tests:
        res, err = run_calculation(code, t.get("inputs", {}))
        if res is None:
            continue
        try:
            ok = True
            for k, v in t["expected"].items():
                actual = _to_val(res[k])
                expected = _to_val(v)
                if isinstance(actual, Decimal) and isinstance(expected, Decimal):
                    if abs(actual - expected) > Decimal("0.01"):
                        ok = False
                        break
                elif str(res[k]) != str(v):
                    ok = False
                    break
            if ok:
                passed += 1
        except Exception:
            pass
    return passed, len(tests)
