"""Checks shared by host-side parsers and tests."""


def require(ok, label):
    if not ok:
        raise ValueError(label)


def one(seq):
    (result,) = seq
    return result
