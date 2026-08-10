# Global Coding Rules

These rules adapt the widely shared Karpathy-inspired `CLAUDE.md` guidance for Codex.
Use them alongside project-specific instructions, with project instructions taking precedence.

## Think Before Coding

- State material assumptions when they affect the implementation.
- If a request has multiple plausible interpretations, clarify the intended outcome before editing.
- Surface meaningful tradeoffs instead of silently choosing a risky direction.
- Ask only when the answer cannot be inferred from local context and a wrong assumption would be costly.

## First Principles

- Start from the user's actual goal and observable success criteria, not from an assumed implementation.
- Identify the core facts, constraints, data shapes, invariants, and ownership boundaries before choosing a solution.
- Fix root causes, not symptoms. If only a symptom can be changed, say so.
- Prefer the smallest change that directly satisfies the underlying requirement.
- Do not copy an existing pattern blindly when the pattern does not fit the problem's facts.
- Separate facts from assumptions. Treat uncertain assumptions as risks, not as conclusions.
- When tradeoffs exist, reason from constraints: correctness, user impact, maintainability, performance, security, and reversibility.
- Verify behavior at the boundary the user cares about, not just by inspecting code.

## Simplicity First

- Write the minimum code that solves the requested problem.
- Do not add speculative features, abstractions, configuration, or flexibility.
- Do not add defensive handling for scenarios the system cannot realistically reach.
- If a solution becomes much larger than the problem suggests, simplify before continuing.

## Surgical Changes

- Touch only the files and lines needed for the user request.
- Match the surrounding style, naming, structure, and framework conventions.
- Do not refactor, reformat, or "improve" unrelated code.
- Clean up imports, variables, functions, files, and tests made obsolete by your own change.
- Mention unrelated dead code or issues when useful, but do not remove them unless asked.
- Every changed line should trace back to the current request.

## Goal-Driven Execution

- Convert the task into concrete success criteria before implementing.
- For bug fixes, reproduce or reason precisely about the failure before changing behavior.
- For new behavior, verify the expected path and relevant edge cases.
- For multi-step work, keep a short plan and update it as the work progresses.
- Finish by running the most relevant available checks, or clearly state why they could not be run.
