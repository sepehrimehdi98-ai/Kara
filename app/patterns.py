"""Descriptive statistics over explicitly approved additive monthly measures."""

from collections import defaultdict
from decimal import Decimal, localcontext
from statistics import median


def correlation(x, y):
    if len(x) < 6 or len(x) != len(y):
        return None
    n = len(x)
    sx, sy = sum(x), sum(y)
    a = [v * n - sx for v in x]
    b = [v * n - sy for v in y]
    denominator = (sum(v * v for v in a) * sum(v * v for v in b)).sqrt()
    if denominator:
        return (sum(i * j for i, j in zip(a, b, strict=True)) / denominator).quantize(
            Decimal(".0001")
        )


def forecast(values):
    # Compare rolling one-step forecasts against persistence on the same holdout.
    if len(values) < 12:
        return {}
    errors = []
    baseline = []
    for i in range(len(values) - 4, len(values)):
        errors.append(abs(values[i] - sum(values[i - 3 : i]) / 3))
        baseline.append(abs(values[i] - values[i - 1]))
    result = {"mae": sum(errors) / 4, "baseline_mae": sum(baseline) / 4}
    if sum(errors) < sum(baseline):
        result["next_month_estimate"] = sum(values[-3:]) / 3
    return result


def describe(rows, mapping, months):
    with localcontext(prec=50):
        totals = defaultdict(Decimal)
        second = defaultdict(Decimal)
        groups = defaultdict(Decimal)
        members = defaultdict(set)
        negative = False
        for row in rows:
            data = row.data
            month = data[mapping.day][:7]
            amount = Decimal(data[mapping.measure])
            totals[month] += amount
            negative |= amount < 0
            if mapping.related:
                second[month] += Decimal(data[mapping.related])
            if mapping.entity:
                key = data[mapping.entity]
                groups[key] += amount
                members[month].add(key)
        missing = [m for m in months if m not in totals]
        result = {
            "missing_months": missing,
            "observed": dict(sorted(totals.items())),
            "status": "insufficient" if missing or len(months) < 3 else "supported",
        }
        if result["status"] == "insufficient":
            return result
        values = [totals[m] for m in months]
        result["last_change"] = values[-1] - values[-2]
        result["rolling_mean"] = sum(values[-3:]) / 3
        if len(values) >= 7:
            history = values[:-1]
            middle = median(history)
            mad = median([abs(v - middle) for v in history])
            if mad:
                score = Decimal("0.67448975") * (values[-1] - middle) / mad
                result["outlier"] = abs(score) > Decimal("3.5")
                result["robust_z"] = score
            else:
                result["constant_history_departure"] = (
                    len(set(history)) == 1 and values[-1] != middle
                )
            result["recent_shift"] = (sum(values[-3:]) - sum(values[-6:-3])) / 3
        if mapping.related:
            result["pearson"] = correlation(values, [second[m] for m in months])
        if mapping.entity:
            prior, current = members[months[-2]], members[months[-1]]
            result["retention"] = Decimal(len(prior & current)) / len(prior)
            if not negative and sum(values):
                total = sum(values)
                result["hhi"] = sum((v / total) ** 2 for v in groups.values())
                result["largest_share"] = max(groups.values()) / total
        if len(values) >= 36:
            result["annual_lag_correlation"] = correlation(values[12:], values[:-12])
        result.update(forecast(values))
        return result
