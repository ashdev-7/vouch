"""The line of a lie detector: a small beat for each test that agrees, a big swing for one that does not."""

WIDTH, MIDDLE = 1000, 80
SWINGS = (-46, 60, -72, 70, -58, 34, -14)


def trace(beats: str) -> dict[str, str]:
    """Two SVG paths for a text like "....x": calm for the dots, spike for the crosses."""
    paths = {"calm": [], "spike": []}
    step = WIDTH / max(len(beats), 1)
    small = max(1, round(30 / max(len(beats), 1)))  # a few tests still give a lively line
    for n, beat in enumerate(beats):
        start = n * step
        moves = [f"M{start:.1f} {MIDDLE}"]
        if beat == "x":
            size = step / (len(SWINGS) + 1)
            moves += [f"L{start + (i + 1) * size:.1f} {MIDDLE + swing}" for i, swing in enumerate(SWINGS)]
        else:
            size = step / small
            for i in range(small):
                height = 5 + (n * 7 + i * 5) % 9
                left = start + i * size
                moves += [
                    f"L{left + size * 0.3:.1f} {MIDDLE - height}",
                    f"L{left + size * 0.65:.1f} {MIDDLE + height}",
                ]
        moves.append(f"L{start + step:.1f} {MIDDLE}")
        paths["spike" if beat == "x" else "calm"].append("".join(moves))
    return {name: "".join(parts) for name, parts in paths.items()}
