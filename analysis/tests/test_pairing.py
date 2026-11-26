"""Pairing video labels with node jumps: order kept, misses and false triggers handled."""

import pytest
from honestsignal import pairing

# Flight times (ms) of a realistic set; the node reads about 20 ms long.
VIDEO = [650.4, 629.2, 658.3, 646.3, 666.7, 633.8]
OFFSET = 20.0


def node_from(video, drop=(), extra=None, noise=(1.0, -2.0, 0.5, -1.0, 2.0, -0.5)):
    out, idx = [], 1
    for k, v in enumerate(video, start=1):
        if extra is not None and extra[0] == k:
            out.append((idx, extra[1]))
            idx += 1
        if k in drop:
            continue
        out.append((idx, v + OFFSET + noise[k - 1]))
        idx += 1
    return out


def matched(pairs):
    return [(p.video, p.node) for p in pairs if p.video is not None and p.node is not None]


def test_equal_counts_pair_in_order():
    pairs, offset = pairing.align(VIDEO, node_from(VIDEO))
    assert matched(pairs) == [(k, k) for k in range(1, 7)]
    assert offset == pytest.approx(OFFSET, abs=2.0)


def test_missed_jump_does_not_shift_later_pairs():
    pairs, _ = pairing.align(VIDEO, node_from(VIDEO, drop={3}))
    assert matched(pairs) == [(1, 1), (2, 2), (4, 3), (5, 4), (6, 5)]
    assert [p for p in pairs if p.node is None][0].video == 3
    assert [p.video for p in pairs] == [1, 2, 3, 4, 5, 6]


def test_false_trigger_is_left_unmatched():
    pairs, _ = pairing.align(VIDEO, node_from(VIDEO, extra=(4, 420.0)))
    assert matched(pairs) == [(1, 1), (2, 2), (3, 3), (4, 5), (5, 6), (6, 7)]
    extra = [p for p in pairs if p.video is None]
    assert len(extra) == 1 and extra[0].node == 4


def test_forced_skip_keeps_its_place():
    pairs, _ = pairing.align(VIDEO, node_from(VIDEO, drop={5}), skip_video={5})
    assert [p.video for p in pairs] == [1, 2, 3, 4, 5, 6]
    assert next(p for p in pairs if p.video == 5).node is None
    assert matched(pairs) == [(1, 1), (2, 2), (3, 3), (4, 4), (6, 5)]


def test_no_node_jumps():
    pairs, offset = pairing.align(VIDEO, [])
    assert all(p.node is None for p in pairs) and len(pairs) == 6 and offset == 0.0


def test_storage_index():
    pairs, _ = pairing.align(VIDEO, node_from(VIDEO, drop={3}))
    assert [pairing.video_idx(p) for p in pairs] == [1, 2, 103, 3, 4, 5]
