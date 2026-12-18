"""Exact quality mechanics for stock Factorio. A tier's level is not its chain index."""

from dataclasses import dataclass
from fractions import Fraction

from .library import Technology


@dataclass(frozen=True, slots=True)
class QualityModules:
    name: str
    count: int
    quality: str = "normal"


def tiers(tech: Technology, cap: str | None = None) -> tuple[str, ...]:
    chain = []
    current = "normal"
    while current:
        if current not in tech.qualities or current in chain:
            raise ValueError(f"Invalid quality chain at {current!r}.")
        chain.append(current)
        if current == cap:
            break
        current = tech.qualities[current].get("next")
    if cap is not None and cap not in chain:
        raise ValueError(f"Quality {cap!r} is unavailable in {tech.profile}.")
    return tuple(chain)


def quality_factor(tech: Technology, grade: str) -> Fraction:
    return 1 + Fraction(3, 10) * tech.qualities[grade]["level"]


def effects(tech: Technology, chain: tuple[str, ...], modules: QualityModules | None):
    """Return upgrade probability and speed factor. Negative speed is not quality-scaled."""
    if modules is None:
        return Fraction(0), Fraction(1)
    item = tech.items.get(modules.name, {})
    if item.get("type") != "module" or item.get("category") != "quality":
        raise ValueError(f"Expected a quality module, got {modules.name!r}.")
    if modules.quality not in chain or modules.count <= 0:
        raise ValueError("Invalid quality module grade or count.")
    effect = item["effect"]
    # The prototype bonus is in tenths. The game truncates each module to 0.1 percentage point.
    per_slot = int(Fraction(str(effect["quality"])) * quality_factor(tech, modules.quality) * 100)
    chance = min(Fraction(per_slot * modules.count, 1000), Fraction(1))
    speed = 1 + Fraction(str(effect.get("speed", 0))) * modules.count
    return chance, max(speed, Fraction(1, 5))


def distribution(tech: Technology, chain: tuple[str, ...], start: str, chance: Fraction):
    """The first roll uses the modules. Further promotions follow the prototype chain."""
    rest = Fraction(1)
    for grade in chain[chain.index(start) :]:
        promoted = rest * chance if grade != chain[-1] else Fraction(0)
        if rest > promoted:
            yield grade, rest - promoted
        if not promoted:
            return
        rest = promoted
        chance = Fraction(str(tech.qualities[grade].get("next_probability", 0)))


def fits(proto: dict, modules: QualityModules | None) -> bool:
    return modules is None or (
        proto.get("module_slots", 0) >= modules.count
        and "quality" in proto.get("allowed_effects", ["quality"])
        and proto.get("effect_receiver", {}).get("uses_module_effects", True)
    )
