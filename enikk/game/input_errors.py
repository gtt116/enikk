"""Input failure types shared by the input backends."""


class InputNotSent(OSError):
    """The operation failed before any input event reached Windows."""
