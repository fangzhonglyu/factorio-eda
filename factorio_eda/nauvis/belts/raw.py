"""One-time construction inputs at nominal recipe yields."""

from fractions import Fraction

from ...optimization import ingredients


def raw_bill(tech, bill):
    """Expand equipment and installed modules together, preserving unknown inputs.

    Use fractional batches, minimizing crude first and cracking water second.
    Surplus refinery products carry no credit against the cost of construction.
    """
    raw = ingredients(tech, bill)
    oils = ("heavy-oil", "light-oil", "petroleum-gas")
    recipes = ("advanced-oil-processing", "heavy-oil-cracking", "light-oil-cracking")
    if any(raw[k] for k in oils) and all(k in tech.recipes for k in recipes):
        heavy, light, gas = (raw.pop(k, 0) for k in oils)

        def amounts(recipe, side):
            return {r["name"]: Fraction(r["amount"]) for r in tech.recipes[recipe][side]}

        refine, crack_heavy, crack_light = (amounts(k, "ingredients") for k in recipes)
        products, to_light, to_gas = (amounts(k, "results") for k in recipes)
        batch_heavy, batch_light, batch_gas = (products[k] for k in oils)
        light_per_heavy = to_light["light-oil"] / crack_heavy["heavy-oil"]
        gas_per_light = to_gas["petroleum-gas"] / crack_light["light-oil"]

        # Every batch satisfies three cumulative bounds. After reserving heavy
        # oil for lubricant and other uses, only the remainder can flow downstream.
        light_needed = light + light_per_heavy * heavy
        light_available = batch_light + light_per_heavy * batch_heavy
        batches = max(
            heavy / batch_heavy,
            light_needed / light_available,
            (gas + gas_per_light * light_needed) / (batch_gas + gas_per_light * light_available),
        )
        light_cracks = max(0, gas - batches * batch_gas) / to_gas["petroleum-gas"]
        heavy_cracks = (
            max(0, light + light_cracks * crack_light["light-oil"] - batches * batch_light)
            / to_light["light-oil"]
        )
        raw["crude-oil"] += batches * refine["crude-oil"]
        raw["water"] += (
            batches * refine["water"]
            + heavy_cracks * crack_heavy["water"]
            + light_cracks * crack_light["water"]
        )
    return {k: float(q) for k, q in sorted(raw.items()) if q}
