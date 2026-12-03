# ADR-0003: Pointer files for assistant tools

- **Status:** Accepted

## Context
The owner wants Claude, GPT and Gemini based tools to run the project. ADR-0002 shipped no pointer
files, but some tools or tool versions do not load `AGENTS.md` by themselves.

## Decision
`AGENTS.md` stays the only source of rules. `CLAUDE.md` contains only the import `@AGENTS.md`.
`.gemini/settings.json` only names `AGENTS.md` as the context file. Codex needs no file.

## Consequences
Two small vendor-named files are kept; neither holds rules nor makes the project depend on a model.
