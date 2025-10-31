# DocAudit

**Day X of 30 for 30**

Catch documentation and config drift before it catches you.

## The Problem

You know that feeling when a project’s README references a function that was deleted three months ago?  
Or when half your `.env` variables aren’t actually used anywhere in the codebase?

That’s **doc drift** — and it’s killing your credibility.  
Your code works, but your docs lie.

**DocAudit** solves that.

## Installation

```bash
pip install -e .[tui]
```

Or if you just want the CLI:

```bash
pip install -e .
```

## Usage

Scan current directory:
```bash
python -m docaudit
```

Run with the Textual UI:
```bash
python -m docaudit --tui
```

Scan a specific project:
```bash
python -m docaudit /path/to/project
```

Fail CI if issues found:
```bash
python -m docaudit --fail-on docs readme env config
```

## Features

- **Docstring audit** — Flags missing docstrings on all public functions and classes
- **README audit** — Finds functions/classes mentioned in README that no longer exist
- **Env audit** — Compares variables used in code vs declared in `.env`
- **Config audit** — Checks JSON/YAML config keys that aren’t referenced anywhere
- **TUI mode** — Interactive terminal viewer built with [Textual](https://textual.textualize.io/)
- **CI-ready** — `--fail-on` lets you enforce standards on pull requests

## How It Works

1. Walks through your codebase recursively  
2. Parses Python files via `ast`  
3. Extracts all functions, classes, and docstrings  
4. Reads your `.env`, `.json`, and `.yaml` configs  
5. Compares everything for missing or mismatched items  
6. Reports results in either plain text or a Textual dashboard

### TUI Controls

| Key | Action |
|-----|--------|
| 1 | View summary |
| 2 | View missing docstrings |
| 3 | View README issues |
| 4 | View env mismatches |
| 5 | View config drift |
| s | Save report to JSON |
| q | Quit |

## Limitations

- YAML parsing only checks top-level keys (fast & safe)
- Doesn’t check param-level docstring accuracy (yet)
- Doesn’t rewrite docs automatically (future goal)
- Requires Python 3.9+ (uses modern AST parsing)

## Lines of Code

~500 lines (including the TUI, CLI, and comments)

## Time to Build

~7 hours (including Textual debugging and CI integration)

## What Broke

**Bug #1: Textual Tabs Gone Wild**  
Initial version used `TabbedContent` and `TabPane` widgets, which broke after Textual 0.55 changed its API.  
Solution: dropped tabs entirely and wrote a version-agnostic Markdown viewer instead.  

**Bug #2: Indentation Hell**  
Python’s biggest strength is also its curse. Mixing programmatic code injections and multiline strings caused dozens of stray indents.  
Solution: rewrote the whole file cleanly instead of patching one error at a time.  

**Bug #3: Overzealous Regex**  
The README parser matched random words in code blocks as “functions.”  
Solution: limited matches to backticked or parenthesized names.  

**Bug #4: Env Chaos**  
Some projects used `.env.example`, others `.env.local`. Added recursive search for both and merged results.

**What I Learned**
- Textual is amazing but its API changes often — keep UIs minimal  
- Regexes need real-world examples to behave  
- Writing a 300-line rule means you’ll hit 299. Every time.  
- It’s easier to rewrite clean than patch broken code  

## Why This Is Useful

Because doc drift is death by a thousand paper cuts.

Perfect for:
- Teams that treat docs as code (and should)
- Solo devs managing multiple projects
- CI pipelines enforcing minimum documentation standards
- Writers who code and coders who write

Now, you’ll always know when your documentation lies to you.
