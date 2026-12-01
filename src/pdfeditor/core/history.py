"""Historial undo/redo basado en comandos (T-003)."""
from __future__ import annotations

from typing import Protocol


class Command(Protocol):
    def do(self, doc) -> None: ...
    def undo(self, doc) -> None: ...


class History:
    def __init__(self, limit: int = 100) -> None:
        self.limit = limit
        self._undo: list[Command] = []
        self._redo: list[Command] = []

    def execute(self, cmd: Command, doc) -> None:
        cmd.do(doc)
        self._undo.append(cmd)
        self._redo.clear()
        if len(self._undo) > self.limit:
            self._undo.pop(0)

    def undo(self, doc) -> bool:
        if not self._undo:
            return False
        cmd = self._undo.pop()
        cmd.undo(doc)
        self._redo.append(cmd)
        return True

    def redo(self, doc) -> bool:
        if not self._redo:
            return False
        cmd = self._redo.pop()
        cmd.do(doc)
        self._undo.append(cmd)
        return True

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    @property
    def depth(self) -> int:
        return len(self._undo)

    def clear(self) -> None:
        self._undo.clear()
        self._redo.clear()
