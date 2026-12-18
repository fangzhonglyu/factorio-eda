"""Shared invariant checks with stable object IDs for diagnostics."""


class DesignError(ValueError):
    def __init__(self, stage: str, object_id: str, message: str):
        self.stage = stage
        self.object_id = object_id
        self.message = message
        super().__init__(f"{stage} [{object_id}] {message}")


def index(stage, rows, reserved=()):
    result = {}
    for row in rows:
        if not row.id.strip() or row.id in result or row.id in reserved:
            raise DesignError(stage, row.id, "empty, duplicate or reserved ID")
        result[row.id] = row
    return result


def require_rate(stage, name, value):
    if value <= 0:
        raise DesignError(stage, name, f"rate must be positive, got {value}")


def compare(stage, expected, actual):
    """Keep inputs and outputs separate, including the two sides of a catalyst loop."""
    for key in dict.fromkeys((*expected, *actual)):
        want, got = expected.get(key, 0), actual.get(key, 0)
        if want != got:
            if isinstance(key, tuple):
                owner, side, material = key
                label = f"{side} {material.kind} {material.name}"
            else:
                owner, label = key, "cycles"
            raise DesignError(stage, owner, f"{label} expected {want}/min, got {got}/min")
