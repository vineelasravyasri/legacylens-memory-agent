# LegacyLens Memory Agent

An AI agent that **remembers, recalls and learns** the business rules of legacy COBOL systems, built on **Hindsight** memory.

Built for **HackwithHyderabad 4.0** (theme: *AI Agents That Learn Using Hindsight*).

## The problem

Banks, insurers and government departments still run critical logic in COBOL. The engineers who wrote it are retiring, documentation is missing, and the real knowledge (what a field means, why a rule exists) lives in people's heads. Generic AI tools do not help much, because they forget everything between sessions and give the same generic answer every time.

## The solution

LegacyLens explains COBOL programs in plain English, maps their logic as a flowchart, and lets you test what-if scenarios. Its key difference is **persistent memory**: when an engineer teaches the agent a rule, it is retained in Hindsight and recalled automatically for every later program.

**Demo story:** Program 1 is explained generically. The engineer teaches one rule. Program 2 uses the same field, and the agent applies the rule on its own. Switch memory OFF and the explanation is generic again.

## How Hindsight memory is used

Memory is central to the product, not an add-on. Each COBOL system lives in its own Hindsight memory bank (`core-banking-cobol`).

| Operation | Where | What happens |
|---|---|---|
| **Retain** | Sidebar: *Teach / Correct Agent* | The engineer's rule is stored in Hindsight (`memory.retain_knowledge`). |
| **Recall** | On every *Analyze* | Relevant rules are fetched from Hindsight and injected into the LLM prompt as ground truth (`memory.recall_knowledge`). |
| **Reflect** | *Memory Bank* tab: *Synthesize Expertise* | Hindsight combines what it learned into a summary of the system (`memory.reflect_on_codebase`). |

A local JSON log is kept as a fallback so the demo still works if the network fails. The sidebar toggle **Enable Hindsight Memory** shows the before and after difference live.

## Features

- **Explain:** step-by-step plain-English explanation, listing which remembered rules were applied.
- **Flow Map:** flowchart generated from the program logic.
- **What-If Simulator:** change inputs and see before and after results with exact `Decimal` arithmetic.
- **Auto-Test:** LLM-generated test cases are run automatically and shown as a verification badge.
- **Memory Bank:** everything the agent has learned, plus a Hindsight reflect summary.

## Safety of the What-If runner

Generated Python is never run directly. It passes three layers first:

1. **AST filter:** imports, `open`, `eval`, `exec` and dunder access are blocked.
2. **Isolated subprocess** with restricted built-ins.
3. **3-second timeout** so faulty code cannot hang the app.

## Architecture

```
COBOL code -> Streamlit UI -> recall (Hindsight) -> LLM (Groq) -> results
                                      ^                                 |
                                      +---- retain (engineer rules) <---+
```

| File | Role |
|---|---|
| `app.py` | Streamlit UI with four tabs and the memory toggle |
| `memory.py` | Hindsight retain / recall / reflect with local fallback |
| `llm.py` | Groq LLM client returning structured JSON |
| `runner.py` | Safe What-If runner and auto-tests |
| `samples/` | Realistic banking and insurance COBOL programs |

## Tech stack

Python, Streamlit, **Hindsight** (Vectorize), Groq (`openai/gpt-oss-120b`, with `qwen/qwen3-32b` fallback), Graphviz rendering in Streamlit.

## Setup

1. Install Python 3.10 or newer, then:
   ```
   pip install -r requirements.txt
   ```
2. Create a file named `.env` in the project folder (never commit it):
   ```
   GROQ_API_KEY=your_groq_key
   HINDSIGHT_API_KEY=your_hindsight_cloud_key
   HINDSIGHT_BASE_URL=https://api.hindsight.vectorize.io
   ```
3. Run:
   ```
   python -m streamlit run app.py
   ```

## 60-second demo

1. Load `01_loan_rate.cbl` and click **Analyze**. The agent starts cold (generic explanation).
2. In the sidebar, teach: `WS-RT-CD-04 is the RBI Repo-Linked Base Rate (6.5%). WS-TIER-X-BONUS is the 0.5% Senior Citizen concession.` and click **Save to memory (retain)**.
3. Load `04_overdue_penalty.cbl` and click **Analyze**. The agent recalls the rule and applies it without being told again.
4. Open **What-If Simulator**, change the margin or days overdue, and compare before and after (default penalty: 26.20).
5. Turn memory **OFF**, analyze again, and show the generic result.

## Team

Sravya, Sujatha, K Shanthi, K Nagasai, D Pujitha, V Chakrika

## Future scope

Shared memory across a team of engineers, memory of multi-file codebases and dependencies, COBOL to Python translation using remembered rules, and support for other legacy languages such as PL/I and RPG.
