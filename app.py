import math
import re
import streamlit as st
from pathlib import Path
from decimal import Decimal, InvalidOperation
import memory, llm, runner

st.set_page_config(page_title="LegacyLens Memory Agent", page_icon="🔍", layout="wide")
SAMPLES = Path(__file__).parent / "samples"


def _is_numeric(v):
    """Return True if v is an int/float or a finite float-parseable string."""
    if isinstance(v, bool):
        return False
    if isinstance(v, (int, float)):
        return math.isfinite(v)
    try:
        return math.isfinite(float(v))
    except (ValueError, TypeError):
        return False


def _dot_escape(text):
    """Escape a label string for Graphviz DOT double-quoted literals."""
    s = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)
    return s.replace("\\", "\\\\").replace('"', '\\"').replace("\r", "").replace("\n", "\\n")


def _parse_mermaid_node(token):
    """Extract (node_id, label_or_none, is_decision) from a Mermaid node token."""
    m = re.match(r"^([A-Za-z0-9_.-]+)\s*(.*)$", token.strip(), re.DOTALL)
    if not m:
        return None, None, False
    nid, rest = m.group(1), m.group(2).strip()
    if not rest:
        return nid, None, False
    is_decision = False
    inner = rest
    if rest.startswith("{{") and rest.endswith("}}"):
        is_decision = True
        inner = rest[2:-2].strip()
    elif rest.startswith("{") and rest.endswith("}"):
        is_decision = True
        inner = rest[1:-1].strip()
    elif (rest.startswith("([") and rest.endswith("])")) or (rest.startswith("((") and rest.endswith("))")) or (rest.startswith("[[") and rest.endswith("]]")):
        inner = rest[2:-2].strip()
    elif (rest.startswith("[") and rest.endswith("]")) or (rest.startswith("(") and rest.endswith(")")):
        inner = rest[1:-1].strip()
    if len(inner) >= 2 and inner[0] == '"' and inner[-1] == '"':
        inner = inner[1:-1]
    return nid, inner, is_decision


def _extract_edge_info(arrow_tok):
    """Return (label, is_dashed) for a Mermaid arrow token."""
    is_dashed = "-.->" in arrow_tok
    label = ""
    pipe_m = re.search(r"\|([^|]*)\|", arrow_tok)
    if pipe_m:
        label = pipe_m.group(1).strip()
    elif arrow_tok.startswith("--") and arrow_tok.endswith("-->"):
        label = arrow_tok[2:-3].strip()
    if len(label) >= 2 and label[0] == '"' and label[-1] == '"':
        label = label[1:-1]
    return label, is_dashed


def _tokenize_mermaid_line(line):
    """Tokenize a single Mermaid flowchart line into NODE and ARROW tokens."""
    tokens = []
    i, n = 0, len(line)
    while i < n:
        if line[i].isspace() or line[i] == ";":
            i += 1
            continue
        arrow_m = re.match(r"(?:(?:-->|-.->|==>|---)(?:\s*\|[^|]*\|)?|--\s+[^-]+?-->)", line[i:])
        if arrow_m:
            tokens.append(("ARROW", arrow_m.group(0).strip()))
            i += arrow_m.end()
            continue
        start = i
        depth = 0
        in_quote = False
        while i < n:
            ch = line[i]
            if ch == '"':
                in_quote = not in_quote
                i += 1
            elif in_quote:
                i += 1
            elif ch in "[{(":
                depth += 1
                i += 1
            elif ch in "]})" and depth > 0:
                depth -= 1
                i += 1
            elif depth == 0 and (ch.isspace() or ch == ";"):
                break
            elif depth == 0 and line[i:].startswith(("-->", "-.->", "==>", "---", "-- ")):
                break
            else:
                i += 1
        tokens.append(("NODE", line[start:i]))
    return tokens


def _mermaid_to_dot(mermaid_str: str) -> str:
    """Convert a Mermaid flowchart string into a dark-themed Graphviz DOT digraph."""
    cleaned = mermaid_str.replace("```mermaid", "").replace("```", "").replace("</div>", "").strip()
    if not cleaned:
        return ""

    rankdir = "TB"
    hdr_m = re.match(r"^(?:flowchart|graph)\s+([A-Za-z]+)(?:\s+|(?=\n|$))(.*)$", cleaned, re.DOTALL)
    if hdr_m:
        d = hdr_m.group(1).upper()
        rankdir = d if d in {"TB", "BT", "LR", "RL"} else "TB"
        body = hdr_m.group(2)
    else:
        body = cleaned

    nodes = {}  # nid -> {"label": str | None, "decision": bool}
    edges = []  # (src_id, dst_id, label, is_dashed)

    def register_node(tok):
        nid, label, is_dec = _parse_mermaid_node(tok)
        if not nid:
            return None
        entry = nodes.setdefault(nid, {"label": None, "decision": False})
        if label is not None and entry["label"] is None:
            entry["label"] = label
        if is_dec:
            entry["decision"] = True
        return nid

    skip_prefixes = ("%%", "subgraph ", "style ", "classdef ", "class ", "linkstyle ", "click ", "direction ")
    for raw_line in body.splitlines():
        line = raw_line.strip()
        low = line.lower()
        if not line or low == "end" or low.startswith(skip_prefixes):
            continue
        tokens = _tokenize_mermaid_line(line)
        idx = 0
        last_dst_id = None
        while idx < len(tokens):
            kind, val = tokens[idx]
            if kind == "NODE" and idx + 2 < len(tokens) and tokens[idx + 1][0] == "ARROW" and tokens[idx + 2][0] == "NODE":
                src_id = register_node(val)
                dst_id = register_node(tokens[idx + 2][1])
                lbl, dashed = _extract_edge_info(tokens[idx + 1][1])
                if src_id and dst_id:
                    edges.append((src_id, dst_id, lbl, dashed))
                    last_dst_id = dst_id
                idx += 3
            elif kind == "ARROW" and last_dst_id and idx + 1 < len(tokens) and tokens[idx + 1][0] == "NODE":
                dst_id = register_node(tokens[idx + 1][1])
                lbl, dashed = _extract_edge_info(val)
                if dst_id:
                    edges.append((last_dst_id, dst_id, lbl, dashed))
                    last_dst_id = dst_id
                idx += 2
            else:
                if kind == "NODE":
                    register_node(val)
                last_dst_id = None
                idx += 1

    if not edges:
        return ""

    out = [
        "digraph G {",
        f'  bgcolor="#0F172A";',
        f'  rankdir="{rankdir}";',
        "  nodesep=0.5;",
        "  ranksep=0.6;",
        '  node [shape=box, style="rounded,filled", fillcolor="#134E4A", color="#14B8A6", fontcolor="#FFFFFF", fontname="Sans-Serif", fontsize=12, penwidth=1.5];',
        '  edge [color="#F59E0B", fontcolor="#E2E8F0", fontname="Sans-Serif", fontsize=11, penwidth=1.5];',
    ]
    for nid, info in nodes.items():
        lbl = _dot_escape(info["label"] if info["label"] is not None else nid)
        qid = f'"{_dot_escape(nid)}"'
        if info["decision"]:
            out.append(f'  {qid} [label="{lbl}", shape=diamond, style="filled", fillcolor="#1E3A8A", color="#3B82F6"];')
        else:
            out.append(f'  {qid} [label="{lbl}"];')
    for src_id, dst_id, lbl, dashed in edges:
        attrs = []
        if lbl:
            attrs.append(f'label=" {_dot_escape(lbl)} "')
        if dashed:
            attrs.append('style=dashed')
        attr_str = f" [{', '.join(attrs)}]" if attrs else ""
        out.append(f'  "{_dot_escape(src_id)}" -> "{_dot_escape(dst_id)}"{attr_str};')
    out.append("}")
    return "\n".join(out)

with st.sidebar:
    st.title("LegacyLens")
    use_mem = st.toggle("Enable Hindsight Memory", value=True)
    st.caption("Turn OFF to show the agent without memory.")
    st.divider()
    st.subheader("Teach / Correct Agent")
    rule = st.text_area(
        "Domain rule",
        placeholder="e.g. WS-RT-CD-04 is the RBI Repo-Linked Base Rate (6.5%)",
        height=110,
    )
    if st.button("Save to memory (retain)") and rule.strip():
        ok = memory.retain_knowledge(rule.strip())
        st.success("Retained in Hindsight." if ok else (memory.last_error or "Saved locally."))
    st.divider()
    names = ["(paste your own)"] + sorted(p.name for p in SAMPLES.glob("*.cbl"))
    pick = st.selectbox("Load sample", names)

st.title("LegacyLens Memory Agent")
st.caption("An AI agent that remembers legacy COBOL rules, built on Hindsight memory.")

code = st.text_area(
    "COBOL program",
    value=(SAMPLES / pick).read_text() if pick != names[0] else "",
    height=260,
)

if st.button("Analyze", type="primary") and code.strip():
    with st.spinner("Recalling memory and analysing..."):
        mems = memory.recall_knowledge(code) if use_mem else []
        try:
            res = llm.analyze(code, mems)
            res["memories"] = mems
            res["used_memory"] = use_mem
            if memory.last_error and use_mem:
                res["note"] = memory.last_error
            st.session_state["res"] = res
        except Exception as e:
            st.error(f"Analysis failed: {e}")

res = st.session_state.get("res")
t_exp, t_map, t_wi, t_mem = st.tabs(["Explain", "Flow Map", "What-If Simulator", "Memory Bank"])

with t_exp:
    if not res:
        st.info("Load a sample and click Analyze.")
    else:
        if res["used_memory"]:
            if res["memories"]:
                st.success(f"Memory ON: {len(res['memories'])} remembered rule(s) recalled.")
            else:
                st.warning("Memory ON, but nothing relevant remembered yet (cold start).")
        else:
            st.warning("Memory OFF: generic analysis.")
        if res.get("note"):
            st.caption(res["note"])
        st.write(res["explanation"])
        if res["applied_rules"]:
            st.subheader("Hindsight rules applied")
            for r in res["applied_rules"]:
                st.markdown(f"- {r}")
        if res["steps"]:
            st.subheader("Step by step")
            for i, s in enumerate(res["steps"], 1):
                st.markdown(f"{i}. {s}")
        st.caption(f"Model: {res['model']}")

with t_map:
    if res:
        mer = res["mermaid"].replace("```mermaid", "").replace("```", "").replace("</div>", "").strip()
        dot_code = _mermaid_to_dot(mer)
        if dot_code:
            st.graphviz_chart(dot_code, use_container_width=True)
        else:
            st.warning("Flowchart unavailable; showing ordered steps.")
            for i, s in enumerate(res["steps"], 1):
                st.markdown(f"{i}. {s}")
        if mer:
            with st.expander("Mermaid source"):
                st.code(mer)

with t_wi:
    if res:
        code_py = res["python_code"]
        passed, total = runner.auto_test(code_py, res["tests"]) if res["tests"] else (0, 0)
        if total and passed == total:
            st.success(f"Auto-Test Verified: {passed}/{total} logic checks passed")
        elif total:
            st.warning(f"Auto-Test: only {passed}/{total} checks passed. Verify results manually.")
        base, err = runner.run_calculation(code_py, res["inputs"])
        if err:
            st.error(err)
        else:
            st.subheader("Change an input")
            new = {}
            cols = st.columns(max(1, min(4, len(res["inputs"]))))
            for i, (k, v) in enumerate(res["inputs"].items()):
                col = cols[i % len(cols)]
                if _is_numeric(v):
                    new[k] = col.number_input(k, value=float(v), format="%.2f", key=f"wi_{k}")
                else:
                    new[k] = col.text_input(k, value=str(v), key=f"wi_{k}")
            after, err2 = runner.run_calculation(code_py, {k: str(v) for k, v in new.items()})
            if err2:
                st.error(err2)
            else:
                rows = []
                for k in base:
                    if k in after:
                        try:
                            diff = str(Decimal(str(after[k])) - Decimal(str(base[k])))
                        except (InvalidOperation, TypeError):
                            diff = "—"
                        rows.append({
                            "Output": k,
                            "Before": str(base[k]),
                            "After": str(after[k]),
                            "Change": diff,
                        })
                st.table(rows)
        with st.expander("Generated Python (Decimal)"):
            st.code(code_py, language="python")

with t_mem:
    st.subheader("What the agent has learned")
    for r in memory.local_rules():
        st.markdown(f"- {r['text']}  \n  <small>{r['time']}</small>", unsafe_allow_html=True)
    if not memory.local_rules():
        st.info("Nothing learned yet. Use Teach / Correct Agent in the sidebar.")
    if st.button("Synthesize Expertise (reflect)"):
        with st.spinner("Reflecting..."):
            st.markdown(memory.reflect_on_codebase())
