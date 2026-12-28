"""A copy of a picture that repeats sideways, at a width that horizontal bands can share a map with."""
from PIL import Image

from . import nodes

SLANT = 6           # what a dot sideways costs the join, from one row to the next
REACH = 3           # and how many it can go


def width_for(width):
    """The width to make it: the next that fits a page, or a whole page."""
    return next((side for side in (64, 128, 256) if side >= width), nodes.PAGE)


def _apart(a, b):
    return sum(abs(x - y) for x, y in zip(a, b))


def _join(rows, width, wider):
    """For each row, the column from which it takes the picture `wider` dots before: where the two look most alike.

    One way down all the rows, as a join that jumps would be seen.
    """
    old = width - wider
    places = range(max(wider, 0), min(old, width) + 1)
    total, came = None, []
    for row in rows:
        apart = [_apart(row[c % old], row[(c - wider) % old]) for c in range(places.start - 1, places.stop)]
        cost = [a + b for a, b in zip(apart, apart[1:])]
        if total is None:
            total = cost
            continue
        froms = [min(range(max(0, i - REACH), min(len(cost), i + REACH + 1)), key=lambda j: total[j] + abs(i - j) * SLANT)
                 for i in range(len(cost))]
        total = [c + total[j] + abs(i - j) * SLANT for i, (c, j) in enumerate(zip(cost, froms))]
        came.append(froms)
    i = min(range(len(total)), key=total.__getitem__)
    path = [i]
    for froms in reversed(came):
        path.append(i := froms[i])
    return [places[i] for i in reversed(path)]


def fitted(image, starts):
    """The picture at its new width, with a join for each band, as each moves alone. It has no colour that wasn't there."""
    image = image.convert("RGBA")
    old, height = image.size
    width = width_for(old)
    dots = [dot if dot[3] else (0, 0, 0, 0) for dot in image.getdata()]
    rows = [dots[y * old:(y + 1) * old] for y in range(height)]
    made = []
    for start, end in zip(starts, [*starts[1:], height]):
        for row, cut in zip(rows[start:end], _join(rows[start:end], width, width - old)):
            made += row[:cut] + row[cut - (width - old):][:width - cut]
    out = Image.new("RGBA", (width, height))
    out.putdata(made)
    return out
