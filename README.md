# Jarvis Local Agent

Jarvis is a local-first AI assistant workspace for macOS. It combines a desktop
GUI, local LLM routing, voice input/output, governed operation modes, and
declarative skills for safe browser and workspace automation.

The project is designed as a starter kit: clone it, customize the skills, and
keep private workflows outside the public repository.

## Core Features

- Local LLM support through Ollama.
- Desktop GUI with chat, mode selector, approvals, workspace status, and monitor card.
- Operation modes: Analyst, Operator, Administrator.
- Governed skill runner with confirmation gates and domain policy checks.
- Optional XTTS voice server and macOS `say` fallback.
- Workspace manager for tasks, research briefs, records, and reports.
- Browser automation through visible Playwright/Chromium sessions.

## Repository Layout

```text
~/Jarvis
├── jarvis_gui.py
├── jarvis_llm_router.py
├── process_supervisor.py
├── requirements.txt
├── scripts/
├── security/
├── skills/
├── skills_runtime/
├── tts_xtts/
├── workspace/
└── docs/
```

Large local artifacts are intentionally ignored:

- `venv/`
- `cache/`
- `logs/`
- `browser-profiles/`
- `whisper.cpp/`
- `whisper-models/`
- voice samples such as `tts_xtts/*.wav`
- private workspace records

## Quick Start

```bash
cd ~/Jarvis
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

Install optional components as needed:

```bash
bash instalar_whisper.sh
bash instalar_xtts.sh
bash instalar_skills.sh
```

Run the GUI:

```bash
bash start_gui.sh
```

Open the Jarvis console helper:

```bash
bash --rcfile ~/Jarvis/scripts/jarvis_rc.sh -i
```

Useful commands:

```bash
jarvis-status
jarvis-start
jarvis-start-full
jarvis-stop
jarvis-restart
jarvis-check
```

## Modes

Analyst:
Read, explain, summarize, classify, and help plan.

Operator:
Open browser/app actions and run approved skills.

Administrator:
Open the operational terminal and manage local services.

## Skills

Skills live in `skills/*.toml` and are executed by `skills_runtime/runner.py`.
Keep personal or proprietary automations out of the public repository. Suggested
pattern:

```text
skills/
├── _exemplos/
├── learned/
└── private/        # ignored locally for personal workflows
```

Use `skills/learned/README.md` for examples of safe skill creation.

## Security Notes

This project is intentionally conservative:

- Browser profiles and cookies are not tracked.
- Voice samples are not tracked.
- Secrets should live in macOS Keychain or environment variables, never in Git.
- High-risk operations should require explicit confirmation.
- Do not publish private skills, local workspace records, screenshots, logs, or browser profiles.

## Publishing

Before making your fork public, run:

```bash
git status --short
git grep -n -I -E "(api[_-]?key|secret|password|passwd|token|client_secret|PRIVATE KEY|github_pat_|ghp_)"
git grep -n -I -E "(/Users/|private-domain|personal-workflow)"
```

If anything personal appears, sanitize it before pushing.
