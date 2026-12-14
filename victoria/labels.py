"""Fit passenger-facing names to a 31-byte V1 field before computing the CRC."""

_ROUTE_SUFFIXES = {
    "Altona Loop and Flinders Street": "Altona Lp + FSS",
    "City Loop": "CL",
    "Flinders Street": "Flinders St",
}
_WORDS = {"Station": "Stn", "Junction": "Jct", "Street": "St", "Road": "Rd",
          "Mount": "Mt", "Beach": "Bch", "Loop": "Lp", "and": "+"}


def _fit(name, room):
    if len(name) <= room:
        return name
    words = [_WORDS.get(word, word) for word in name.split()]
    # Keep the first and last words intact as long as possible.
    for i in sorted(range(1, len(words) - 1), key=lambda j: -len(words[j])):
        if len(" ".join(words)) <= room:
            break
        if len(words[i]) > 2:
            words[i] = words[i][0] + "."
    value = " ".join(words)
    if len(value) <= room:
        return value
    # Only an unfamiliar future name should get here. Mark omissions explicitly.
    left = (room - 3) * 2 // 3
    return value[:left].rstrip() + "..." + value[-(room - 3 - left):].lstrip()


def wire_label(value):
    text = "".join(c if 32 <= ord(c) < 127 and c != "|" else " " for c in str(value))
    if len(text) <= 31:
        return text or "-"
    destination, separator, routing = text.partition(" via ")
    if separator and destination.strip() and routing.strip():
        routing = _ROUTE_SUFFIXES.get(routing, routing)
        # Reserve up to 8 characters for a long via, plus the literal separator.
        destination = _fit(destination, 26 - min(len(routing), 8))
        return destination + separator + _fit(routing, 26 - len(destination))
    return _fit(text, 31) or "-"
