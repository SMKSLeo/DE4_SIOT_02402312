"""Pair video-labelled jumps with the node's jumps from the same set.

My Jump Lab labels each jump by hand from 240 fps video; the node detects the
same jumps on the device. Both lists are in jump order, but either can have
extras: the node may miss a jump (or the athlete voided it with KEY2), or
trigger on something that was not a jump; the video may hold a jump the node
did not see. Pairing by position alone would then shift every later pair by
one and corrupt the agreement statistics.

``align`` is an order-preserving alignment (dynamic programming, as in
sequence alignment). A match costs the absolute flight-time residual once the
node's typical offset is removed; leaving a jump unmatched costs ``GAP_MS``.
The offset is not known in advance (measuring it is the point of the
validation), so it is estimated from the data: first from the medians of the
two lists, then from the matched pairs, and the alignment is run again.

Positions the athlete knows the node missed can be forced out with
``skip_video``; the result is printed for a person to check before it is
stored (tools/attach_video.py).
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass

GAP_MS = 30.0
"""Cost of leaving a jump unmatched. Within a set, flight times of
consecutive jumps differ by tens of milliseconds while the node-minus-video
residual is a few milliseconds, so a wrong match costs more than a gap."""


@dataclass(frozen=True)
class Pair:
    video: int | None  # 1-based position in the day's video labels
    node: int | None  # node jump idx
    video_ms: float | None
    node_ms: float | None

    @property
    def diff_ms(self) -> float | None:
        if self.video_ms is None or self.node_ms is None:
            return None
        return self.node_ms - self.video_ms


def _dp(
    video: list[tuple[int, float]], node: list[tuple[int, float]], offset: float, gap: float
) -> list[Pair]:
    n, m = len(video), len(node)
    inf = float("inf")
    cost = [[inf] * (m + 1) for _ in range(n + 1)]
    step = [[""] * (m + 1) for _ in range(n + 1)]
    cost[0][0] = 0.0
    for i in range(n + 1):
        for j in range(m + 1):
            c = cost[i][j]
            if c == inf:
                continue
            if i < n and j < m:
                m_cost = c + abs(node[j][1] - video[i][1] - offset)
                if m_cost < cost[i + 1][j + 1]:
                    cost[i + 1][j + 1], step[i + 1][j + 1] = m_cost, "match"
            if i < n and c + gap < cost[i + 1][j]:
                cost[i + 1][j], step[i + 1][j] = c + gap, "video"
            if j < m and c + gap < cost[i][j + 1]:
                cost[i][j + 1], step[i][j + 1] = c + gap, "node"
    pairs: list[Pair] = []
    i, j = n, m
    while i or j:
        s = step[i][j]
        if s == "match":
            pairs.append(Pair(video[i - 1][0], node[j - 1][0], video[i - 1][1], node[j - 1][1]))
            i, j = i - 1, j - 1
        elif s == "video":
            pairs.append(Pair(video[i - 1][0], None, video[i - 1][1], None))
            i -= 1
        else:
            pairs.append(Pair(None, node[j - 1][0], None, node[j - 1][1]))
            j -= 1
    return pairs[::-1]


def align(
    video_ms: list[float],
    node: list[tuple[int, float]],
    gap_ms: float = GAP_MS,
    skip_video: set[int] | frozenset[int] = frozenset(),
) -> tuple[list[Pair], float]:
    """Order-preserving pairing of video flight times with (idx, flight) node jumps.

    Returns the pairs (video positions are 1-based) in order, and the
    estimated node-minus-video offset in ms.
    """
    video = [(k, v) for k, v in enumerate(video_ms, start=1) if k not in skip_video]
    offset = (
        statistics.median(n for _, n in node) - statistics.median(v for _, v in video)
        if node and video
        else 0.0
    )
    pairs = _dp(video, node, offset, gap_ms)
    matched = [p.diff_ms for p in pairs if p.diff_ms is not None]
    if matched:
        offset = statistics.median(matched)
        pairs = _dp(video, node, offset, gap_ms)
    skipped = [Pair(k, None, v, None) for k, v in enumerate(video_ms, start=1) if k in skip_video]
    return _insert_in_order(pairs, skipped), offset


def _insert_in_order(pairs: list[Pair], skipped: list[Pair]) -> list[Pair]:
    """Put forced-out video jumps back at their place in the aligned sequence."""
    out: list[Pair] = []
    pending = sorted(skipped, key=lambda p: p.video or 0)
    for p in pairs:
        while pending and p.video is not None and (pending[0].video or 0) < p.video:
            out.append(pending.pop(0))
        out.append(p)
    return out + pending


def video_idx(p: Pair) -> int:
    """idx under which a video label is stored: the node's idx when matched,
    else 100 + its position, so a missed jump shows with no node value."""
    if p.video is None:
        raise ValueError("node-only entry has no video label")
    return p.node if p.node is not None else 100 + p.video
