"""Rule-based recommendations: filter on hard needs, rank by weighted aspect scores."""
from .models import ASPECTS

TIER_ORDER = {"budget": 1, "mid": 2, "premium": 3}


def matches(product, budget, form_factor, phone):
    if TIER_ORDER[product.price_tier] > TIER_ORDER[budget]:
        return False
    if form_factor != "any" and product.form_factor != form_factor:
        return False
    return product.ecosystem in ("any", phone)


def weighted_score(scores, weights):
    """Return (score, coverage). Coverage is the share of the weight backed by data."""
    known = {a: w for a, w in weights.items() if a in scores}
    if not known:
        return None, 0.0
    total = sum(known.values())
    value = sum(scores[a] * w for a, w in known.items()) / total
    return round(value, 1), total / sum(weights.values())


def recommend(products, visible_scores, weights, *, budget, form_factor, phone, limit=5):
    """visible_scores maps product id to {aspect: score}; weights maps aspect to weight."""
    results = []
    for product in products:
        if not matches(product, budget, form_factor, phone):
            continue
        scores = visible_scores.get(product.id, {})
        score, coverage = weighted_score(scores, weights)
        top = sorted((a for a in weights if a in scores), key=lambda a: -scores[a])[:2]
        results.append({"product": product, "score": score, "coverage": coverage,
                        "strengths": [ASPECTS[a] for a in top]})
    # Scored products first; unscored ones fall back to battery life.
    results.sort(key=lambda r: (r["score"] is None, -(r["score"] or 0) * r["coverage"],
                                -(r["product"].battery_hours or 0)))
    return results[:limit]
