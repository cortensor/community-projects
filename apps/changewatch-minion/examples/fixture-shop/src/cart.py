from .pricing import total


def checkout(items):
    return sum(total(p, q) for p, q in items)
