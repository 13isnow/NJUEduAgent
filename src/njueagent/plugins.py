"""Discovery contract for local SDK harness plugins."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from langchain_core.tools import BaseTool


@dataclass(frozen=True)
class PluginContribution:
    """Tools and lifecycle hooks contributed to the central harness."""

    name: str
    tools: tuple[BaseTool, ...]
    system_prompt: str = ""
    shutdown: tuple[Callable[[], object], ...] = ()


def _contained_path(root: Path, relative: str) -> Path:
    target = (root / relative).resolve()
    if not target.is_relative_to(root.resolve()):
        msg = f"Plugin path escapes its root: {relative}"
        raise ValueError(msg)
    return target


def _load_entry(plugin_root: Path, entry: Path) -> PluginContribution:
    module_name = f"njue_harness_plugin_{hashlib.sha256(str(entry).encode()).hexdigest()[:12]}"
    spec = importlib.util.spec_from_file_location(module_name, entry)
    if spec is None or spec.loader is None:
        msg = f"Could not load harness plugin entry: {entry}"
        raise ImportError(msg)
    plugin_path = str(plugin_root)
    sys.path.insert(0, plugin_path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    finally:
        sys.path.remove(plugin_path)
    factory = getattr(module, "load_plugin", None)
    if not callable(factory):
        msg = f"Harness plugin entry must define load_plugin(): {entry}"
        raise TypeError(msg)
    contribution = factory(plugin_root)
    if not isinstance(contribution, PluginContribution):
        msg = f"load_plugin() returned an invalid contribution: {entry}"
        raise TypeError(msg)
    return contribution


def discover_plugins(workspace_root: Path) -> tuple[PluginContribution, ...]:
    """Discover SDK plugins declared by the workspace's local marketplace."""
    catalog_path = workspace_root / ".agents" / "plugins" / "marketplace.json"
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    contributions = []
    for item in catalog.get("plugins", []):
        source = item.get("source")
        if not isinstance(source, str):
            continue
        plugin_root = _contained_path(workspace_root, source)
        manifest = json.loads((plugin_root / "plugin.json").read_text(encoding="utf-8"))
        extensions = manifest.get("extensions", {})
        settings = extensions.get("com.njueduagent.harness", {})
        entry_name = settings.get("pythonEntrypoint")
        if not isinstance(entry_name, str):
            continue
        entry = _contained_path(plugin_root, entry_name)
        contributions.append(_load_entry(plugin_root, entry))
    return tuple(contributions)
