---
name: rutherford-model
description: Use the interactive Rutherford nuclear atom viewer when a user asks to view, inspect, rotate, zoom, pan, or select parts of the Rutherford model.
---

# Rutherford model viewer

Use `show_rutherford_model` for requests to display or inspect Rutherford's 1911 nuclear atom model.

## Rules

- Call the tool instead of generating visualization code.
- Use 8 illustrative electrons unless the user explicitly requests another count.
- Do not describe the orbit guide lines as Bohr shells or quantized electron orbits.
- Explain that the electron count and scene scale are schematic and do not identify an element.
- Return the viewer URL from the tool result. In a Web host, render `viewer.url` in an iframe with the returned sandbox value.
- Treat `chem-history:selection` messages from the iframe as viewing events, not edits to the model.
