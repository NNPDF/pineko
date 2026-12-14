import pineappl
import pytest

import pineko.check
import pineko.theory


class Fake_grid:
    def __init__(self, order_list, convolutions=[]):
        self.orderlist = order_list
        self.convolutions = convolutions

    def orders(self):
        return [order._raw for order in self.orderlist]


class Order:
    def __init__(self, order_tup):
        self.orders = order_tup
        self._raw = pineappl.boc.Order(*order_tup)

    def as_tuple(self):
        return self.orders


def test_check_scvar_evolve():
    max_as = 3
    max_al = 0

    grid_both = Fake_grid(
        [
            Order((0, 0, 0, 0, 0)),
            Order((1, 0, 0, 0, 0)),
            Order((2, 0, 0, 0, 0)),
            Order((2, 0, 1, 0, 0)),
        ]
    )
    pineko.theory.check_scvar_evolve(
        grid_both,
        max_as,
        max_al,
        pineko.check.Scale.REN,
    )

    grid_central = Fake_grid(
        [
            Order((0, 0, 0, 0, 0)),
            Order((1, 0, 0, 0, 0)),
            Order((2, 0, 0, 0, 0)),
        ]
    )
    with pytest.raises(ValueError, match="CENTRAL only"):
        pineko.theory.check_scvar_evolve(
            grid_central,
            max_as,
            max_al,
            pineko.check.Scale.REN,
        )

    grid_scvar = Fake_grid(
        [
            Order((0, 0, 0, 0, 0)),
            Order((1, 0, 0, 0, 0)),
            Order((2, 0, 1, 0, 0)),
        ]
    )
    pineko.theory.check_scvar_evolve(
        grid_scvar,
        max_as,
        max_al,
        pineko.check.Scale.REN,
    )

    pineko.theory.check_scvar_evolve(
        grid_scvar,
        1,
        max_al,
        pineko.check.Scale.REN,
    )


def _qcd(m, n, lr=(), lf=()):
    """Central orders as^m..as^(m+n), plus all lr (lf) log powers at the listed as powers."""
    o = [(m + k, 0, 0, 0, 0) for k in range(n + 1)]
    o += [(p, 0, l, 0, 0) for p in lr for l in range(1, p - m + 1)]
    o += [(p, 0, 0, l, 0) for p in lf for l in range(1, p - m + 1)]
    return o


REN, FACT = pineko.check.Scale.REN, pineko.check.Scale.FACT
CASES = []
for m in (0, 1, 2):
    CASES += [
        # LO has no lower order to run, so no logs are expected
        (f"m{m}-LO", _qcd(m, 0), 1, REN, False),
        (f"m{m}-NLO-lr", _qcd(m, 1, lr=[m + 1]), 2, REN, False),
        # the NLO lr term is m * beta0 * LO, so it vanishes for m=0
        (f"m{m}-NLO-nolr", _qcd(m, 1), 2, REN, m > 0),
        (f"m{m}-NNLO-nologs", _qcd(m, 2), 3, REN, True),
        (f"m{m}-NNLO-NLOlr-only", _qcd(m, 2, lr=[m + 1]), 3, REN, True),
        (f"m{m}-NNLO-all-lr", _qcd(m, 2, lr=[m + 1, m + 2]), 3, REN, False),
        # only the top order is checked: a missing lower-order lr is not caught
        (f"m{m}-NNLO-top-lr-only", _qcd(m, 2, lr=[m + 2]), 3, REN, False),
    ]


@pytest.mark.parametrize(
    "orders,max_as,kind,raises", [c[1:] for c in CASES], ids=[c[0] for c in CASES]
)
def test_check_scvar_evolve_cases(orders, max_as, kind, raises):
    grid = Fake_grid([Order(o) for o in orders])
    if raises:
        with pytest.raises(ValueError, match="CENTRAL only"):
            pineko.theory.check_scvar_evolve(grid, max_as, 0, kind)
    else:
        pineko.theory.check_scvar_evolve(grid, max_as, 0, kind)
