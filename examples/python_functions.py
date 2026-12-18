"""Example functions for the MC/DC generator: paste or upload this file in
the UI (mcdc-ui). Every if/elif/while decision gets test inputs for the
function's parameters, chosen so that execution reaches the decision.
"""

MAX_SPEED = 120


def shipping_cost(weight: int, distance: int, express: bool):
    # Reached only when weight > 0; `base` is replaced by its definition.
    if weight <= 0:
        raise ValueError("weight must be positive")
    base = weight * 2 + distance
    if express and distance > 500:
        return base * 3
    elif base > 1000 or weight > 50:
        return base * 2
    return base


def speed_warning(speed: int, limit: int, raining: bool):
    # MAX_SPEED is a module constant; the second `if` needs speed <= 120.
    if speed > MAX_SPEED:
        return "danger"
    if speed > limit or (raining and speed > limit - 20):
        return "slow down"
    return "ok"


def grade(score: int, bonus: int):
    total = score + bonus
    if total < 0 or total > 100:
        return None
    if total >= 90:
        return "A"
    elif total >= 70 and score >= 60:
        return "B"
    return "C"


def countdown(start: int, step: int):
    # The `while` is tested on its first evaluation (values before the loop).
    n = start
    while n > 0 and step > 0:
        n -= step
    return n


class Account:
    def withdraw(self, amount: int, balance: int, overdraft: bool):
        # The assert is part of what is needed to reach the `if`.
        assert amount > 0
        if amount <= balance or (overdraft and amount <= balance + 500):
            return True
        return False


def not_supported_yet(items, k: int):
    for item in items:
        if item > k:          # depends on the loop variable: reported
            return item
    if len(items) > k:        # calls are not supported yet: reported
        return k
    return None
