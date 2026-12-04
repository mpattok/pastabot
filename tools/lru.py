from __future__ import annotations

from dataclasses import dataclass


class LRU[K, V]:
    @dataclass
    class Node[K1, V1]:
        key: K1
        val: V1
        more_recent: LRU.Node[K1, V1] | None = None
        less_recent: LRU.Node[K1, V1] | None = None

    def __init__(self, cap: int = 0):
        self.cap: int = cap
        self.most_recent: LRU.Node[K, V] | None = None
        self.least_recent: LRU.Node[K, V] | None = None
        self.lookup: dict[K, LRU.Node[K, V]] = {}

    def _unlink(self, key: K) -> LRU.Node[K, V]:
        node = self.lookup[key]
        del self.lookup[key]
        if node.more_recent is None:
            self.most_recent = node.less_recent
        else:
            node.more_recent.less_recent = node.less_recent
        if node.less_recent is None:
            self.least_recent = node.more_recent
        else:
            node.less_recent.more_recent = node.more_recent
        node.more_recent = None
        node.less_recent = None
        return node

    def _push(self, node: LRU.Node[K, V]) -> None:
        assert node.key not in self
        self.lookup[node.key] = node
        if self.most_recent is None:
            assert self.least_recent is None
            self.most_recent = node
            self.least_recent = node
            return
        node.less_recent = self.most_recent
        self.most_recent.more_recent = node
        self.most_recent = node

    def _pop(self) -> None:
        assert self.most_recent is not None
        assert self.least_recent is not None
        del self.lookup[self.least_recent.key]
        if self.most_recent is self.least_recent:
            self.most_recent = None
            self.least_recent = None
            return
        self.least_recent = self.least_recent.more_recent
        assert self.least_recent is not None
        self.least_recent.less_recent = None

    def __len__(self) -> int:
        return len(self.lookup)

    def __contains__(self, key: K) -> bool:
        return key in self.lookup

    def __getitem__(self, key: K) -> V:
        node = self._unlink(key)
        self._push(node)
        return node.val

    def __setitem__(self, key: K, val: V) -> None:
        if key in self:
            node = self._unlink(key)
            node.val = val
        else:
            if self.cap > 0 and len(self) == self.cap:
                self._pop()
            node = LRU.Node(key, val)
        self._push(node)

    def __delitem__(self, key: K) -> None:
        self._unlink(key)

    def pairs(self) -> list[tuple[K, V]]:  # most to least recent
        pairs = []
        node = self.most_recent
        while node is not None:
            pairs.append((node.key, node.val))
            node = node.less_recent
        return pairs
