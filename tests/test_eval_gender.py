from eval_gender import kappa, wilson


def test_wilson_interval():
    assert wilson(47, 48) == (0.891, 0.996)
    assert wilson(0, 0) == (0.0, 0.0)


def test_kappa():
    assert kappa([("M", "M"), ("F", "F")]) == 1.0
    assert kappa([("M", "F"), ("F", "M")]) == -1.0
