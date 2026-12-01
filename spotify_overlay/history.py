"""Bounded snapshots for live layout changes; independent of Qt."""
from copy import deepcopy


class History:
    def __init__(self, state, limit=100):
        self.items = [deepcopy(state)]
        self.index = 0
        self.limit = limit
        self.original = deepcopy(state)

    def push(self, state):
        if state == self.items[self.index]:
            return
        self.items = self.items[:self.index + 1] + [deepcopy(state)]
        self.items = self.items[-self.limit:]
        self.index = len(self.items) - 1

    def undo(self):
        self.index = max(0, self.index - 1)
        return deepcopy(self.items[self.index])

    def redo(self):
        self.index = min(len(self.items) - 1, self.index + 1)
        return deepcopy(self.items[self.index])
