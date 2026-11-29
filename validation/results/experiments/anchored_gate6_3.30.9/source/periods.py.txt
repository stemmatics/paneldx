"""The panel's period axis, in one place.

Two questions are asked of a time column all over this package: what are its
distinct periods, in order, and where on that list does each row sit. Both had
been written out by hand at every call site, and the hand-written version is
the kind that goes quietly wrong: `within_file_reference` subtracted raw time
values, which raises on a date column and silently closes up holes in an
unbalanced panel.

Adjacency is a difference of one **position**, never a difference of one in the
raw values. That is what makes a hole in an unbalanced panel, or the space
between two sampled windows, plainly not a step. The axis has to be taken on
the whole panel before anything is cut away, or the space between two windows
closes up and the boundary looks adjacent again.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def period_axis(time: pd.Series | np.ndarray) -> np.ndarray:
    """The panel's distinct periods, in order.

    Sorted, so position on this list is comparable across entities however the
    rows happen to be laid out in the file.
    """
    return np.sort(pd.unique(np.asarray(time)))


def period_positions(time: pd.Series) -> pd.Series:
    """Each row's position on the panel's period axis, counted from zero."""
    ordered = pd.Index(period_axis(time))
    positions = np.asarray(ordered.get_indexer(pd.Index(time.to_numpy())), dtype="int64")
    return pd.Series(positions, index=time.index)
