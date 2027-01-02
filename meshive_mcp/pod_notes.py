"""The SDK's sentences about what is wrong with a pod and what it loses, which the CLI says too; nothing from an SDK
without them."""
from __future__ import annotations

from typing import Any

try:
    from meshive import (pod_deletion_notes, pod_move_notes, pod_status_notes, pod_stop_notes, removed_folders_note,
                         saved_folders_note)
except ImportError:  # meshive < 1.20
    def _none(*_args: Any, **_kwargs: Any) -> list[str]:
        return []

    def _nothing(*_args: Any, **_kwargs: Any) -> str:
        return ""

    pod_deletion_notes = pod_move_notes = pod_status_notes = pod_stop_notes = _none
    removed_folders_note = saved_folders_note = _nothing

__all__ = ["pod_deletion_notes", "pod_move_notes", "pod_status_notes", "pod_stop_notes", "removed_folders_note",
           "saved_folders_note"]
