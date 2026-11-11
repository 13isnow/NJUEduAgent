# NJUEduAgent

NJUEduAgent is an AI-assisted teaching system for university-level history and
philosophy of chemistry courses. The first pilot targets the Nanjing University
general education course *History and Philosophy of Chemistry*.

The project is in an early design and prototyping stage. It is not ready for
production teaching or real student data.

## Goals

The system aims to help students reconstruct how scientific ideas emerged,
rather than only receiving final conclusions. An agent guides each student
through historical evidence, questions, exploration tasks, and reflection.

The main product principles are:

- **Teacher responsibility:** teachers review and publish course content and
  remain responsible for what the student-facing agent can do and say.
- **Traceable evidence:** historical claims and learning observations should be
  linked to sources or original conversation evidence.
- **Individual learning paths:** students can progress at different speeds and
  receive scaffolded guidance.
- **Formative assessment:** observations support reflection and teaching
  improvement; they are not used as grades.
- **Extension over forking:** educational capabilities should be implemented
  around a mature agent harness through adapters, middleware, skills, and tools.

## Planned System

The product is organized around two agent harnesses:

- **Course-authoring harness:** helps teachers prepare, review, version, and
  publish course packages.
- **Learning harness:** loads a published course package and guides a student
  through a learning unit.

Both harnesses share a model gateway, retrieval, memory, tool runtime, and
audit logs. A reviewed, versioned course package is the content contract
between them.

The broader system is expected to include:

- a student web experience with conversation, citations, and a visualization
  canvas;
- a teacher workspace for course preparation, live monitoring, reports, and
  private guidance to a student's agent;
- FastAPI-based application services and real-time event delivery;
- Postgres/pgvector-backed sessions, course data, retrieval, and memory;
- an OpenAI-compatible model gateway that can route different agent roles to
  configurable models;
- evidence-aware RAG, historical fact checking, and sandboxed visualizations.

## Current Milestone

The first milestone is a narrow end-to-end prototype:

1. validate Deep Agents with an OpenAI-compatible model;
2. load one manually reviewed course unit;
3. guide one student through one learning anchor with cited material;
4. inject one private teacher instruction into the next model call;
5. persist and restore the teaching state and conversation events.

This milestone intentionally excludes the complete teacher UI, automated
course authoring, broad visualization generation, and the full assessment
pipeline.

## Repository Layout

```text
NJUEduAgent/
|-- .github/          # Project-level CI and pull request conventions
|-- deepagents/       # Snapshot of the upstream Deep Agents codebase
|-- README.md         # Project overview
`-- CONTRIBUTING.md   # Development and review workflow
```

New NJUEduAgent code will be added at the repository root in dedicated
directories such as `src/`, `tests/`, and `docs/`. The `deepagents/` directory
is a reference foundation; project-specific behavior should normally be built
outside it.

## Getting Started

Clone the repository and create a feature branch:

```bash
git clone git@github.com:13isnow/NJUEduAgent.git
cd NJUEduAgent
git switch -c feat/short-description
```

The project-level runtime and dependency commands will be added with the first
prototype package. The bundled Deep Agents SDK requires Python 3.11 or newer;
its own development instructions remain under `deepagents/`.

Before opening a pull request, run the current lightweight checks:

```bash
git diff --check
python -m compileall -q deepagents/libs/deepagents/deepagents
```

See [CONTRIBUTING.md](CONTRIBUTING.md) for the complete contribution workflow.

## Roadmap

- **P0:** harness and model compatibility validation, first reviewed course
  unit, teacher-instruction prototype, and concurrency experiments.
- **P1:** tutor agent, course skills, retrieval and citations, fact checking,
  student conversation UI, and model gateway.
- **P2:** visualization skills, browser sandbox, reusable chemistry components,
  and interaction feedback.
- **P3:** evidence-based assessment, learner memory, reflection reports,
  teacher dashboard, and intervention workflows.
- **P4:** course-authoring agent, review and publication workflow, and reusable
  teaching assets.
- **P5:** internal testing, privacy and governance work, and a controlled course
  pilot.

## Safety and Data

Do not commit API keys, credentials, private course materials, or identifiable
student data. Real teaching pilots require separate review of authentication,
authorization, consent, retention, auditability, and model-provider data
handling.

## License

The code under `deepagents/` retains its upstream MIT license; see
[`deepagents/LICENSE`](deepagents/LICENSE). Licensing for new NJUEduAgent code
has not yet been finalized.
