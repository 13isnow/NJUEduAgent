# Contributing to NJUEduAgent

This repository is intended for a small interdisciplinary team. Keep changes
focused, reviewable, and connected to a concrete teaching or engineering goal.

## Before Starting

1. Search existing Issues before creating duplicate work.
2. Create or claim an Issue for work that takes more than a small fix.
3. Record the goal, acceptance criteria, owner, and known dependencies.
4. Identify decisions that require a teacher or content reviewer before coding.

Use one primary owner per task. Cross-module contracts should be discussed with
the affected owners before implementation.

## Branches

Create short-lived branches from an up-to-date `main`:

```bash
git switch main
git pull --ff-only
git switch -c feat/course-package-validator
```

Use these prefixes:

- `feat/` for new behavior;
- `fix/` for bug fixes;
- `docs/` for documentation;
- `test/` for test-only changes;
- `refactor/` for behavior-preserving restructuring;
- `chore/` for maintenance;
- `ci/` for automation changes.

Do not commit directly to `main`. Delete short-lived branches after merging.

## Commits

Use Conventional Commit-style messages:

```text
feat(course): validate published course references
fix(session): preserve event order after reconnect
docs(repo): explain the first prototype milestone
test(memory): cover duplicate evaluation writes
```

Keep commits coherent. Do not combine unrelated formatting, dependency updates,
and feature work in one commit.

## Where to Put Changes

- Build NJUEduAgent-specific code outside `deepagents/` whenever possible.
- Treat `deepagents/` as the upstream foundation and reference snapshot.
- Changes inside `deepagents/` require an explicit reason in the Issue and PR.
- Do not copy the nested `deepagents/.github/` automation into the repository
  root. Project-level automation belongs in the root `.github/` directory.

## Local Checks

Run the checks relevant to your change. The current repository-wide smoke
checks are:

```bash
git diff --check
python -m compileall -q deepagents/libs/deepagents/deepagents
```

When root-level `src/` or `tests/` directories exist, also run:

```bash
python -m compileall -q src tests
```

Each new package should document its own install, lint, test, and run commands.
Tests should be deterministic and should not require live model credentials
unless explicitly marked as integration tests.

## Pull Requests

Push the branch and open a pull request against `main`:

```bash
git push -u origin feat/course-package-validator
```

A pull request should:

- address one main concern;
- explain the user or teaching need, not only the code changes;
- link its Issue with `Closes #123` when appropriate;
- list verification steps and results;
- call out contract, data, security, privacy, model-cost, or migration effects;
- include screenshots for visible UI changes;
- remain a draft while known required work is incomplete.

Use **Squash and merge** after approval. The squash commit title should follow
the same commit convention.

## Review

At least one other team member should review non-trivial changes. Reviewers
should check:

- acceptance criteria and observable behavior;
- evidence and citation handling;
- student and teacher authorization boundaries;
- secrets and identifiable data exposure;
- tool permissions, timeouts, retries, and failure behavior;
- tests appropriate to the change's risk;
- compatibility with shared course, session, event, and evaluation contracts;
- whether a Deep Agents modification should instead be an adapter or extension.

Teaching behavior changes should also be reviewed using a representative
conversation or course example by the appropriate content owner.

## Sensitive Data and Secrets

Never commit:

- API keys, tokens, passwords, or private keys;
- real student names, identifiers, conversations, or profiles;
- private course materials without authorization;
- production database exports or model-provider logs.

Use local `.env` files for development and GitHub Actions secrets for CI.
Provide sanitized fixtures for tests and examples.

## Issues and Project Tracking

Prefer small Issues with explicit acceptance criteria. Suggested labels include:

- `type:feature`, `type:bug`, `type:docs`;
- `area:harness`, `area:course`, `area:retrieval`, `area:frontend`,
  `area:evaluation`, `area:infra`;
- `priority:high`, `priority:medium`, `priority:low`;
- `status:blocked`.

When blocked by a teaching or architecture decision, record the decision owner
and unblock condition instead of silently inventing a permanent contract.
