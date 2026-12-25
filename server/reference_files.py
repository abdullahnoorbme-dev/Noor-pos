import gzip
import os


def resolve_reference(path):
    if os.path.isfile(path):
        return path
    if path.endswith(".gz") and os.path.isfile(path[:-3]):
        return path[:-3]
    return None


def open_reference_text(path, encoding="utf-8"):
    resolved = resolve_reference(path)
    if resolved is None:
        raise FileNotFoundError(path)
    if resolved.endswith(".gz"):
        return gzip.open(resolved, "rt", encoding=encoding)
    return open(resolved, "rt", encoding=encoding)
