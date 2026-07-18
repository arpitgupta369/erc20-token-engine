"""
test_erc20.py - correctness checks for the ERC-20 token engine.

Run with:  python test_erc20.py    (no third-party deps; uses assert + a tiny
runner so it works even without pytest installed).

Verifies the accounting round-trips (supply == sum of balances at all times),
that authorization checks hold, and that every illegal action reverts.
"""

from erc20 import (
    ERC20, Event, ZERO_ADDRESS, _MAX_UINT256,
    ALICE, BOB, CAROL, DEX,
)

_results = []


def check(name):
    """Decorator that registers a test and reports pass/fail without stopping."""
    def wrap(fn):
        _results.append((name, fn))
        return fn
    return wrap


def _expect_revert(fn, needle=""):
    try:
        fn()
    except ValueError as e:
        assert needle in str(e), f"wrong revert message: {e!r} (wanted {needle!r})"
        return
    raise AssertionError("expected a revert, but the call succeeded")


def _supply_invariant(tok):
    """Total supply must always equal the sum of all non-zero balances."""
    total = sum(tok._balances.values())
    assert total == tok.total_supply(), (
        f"supply invariant broken: sum(balances)={total} "
        f"!= totalSupply={tok.total_supply()}"
    )


# --------------------------------------------------------------------------

@check("mint credits balance and raises supply")
def test_mint():
    t = ERC20("T", "T")
    t.mint(ALICE, 1000)
    assert t.balance_of(ALICE) == 1000
    assert t.total_supply() == 1000
    _supply_invariant(t)
    # Minting emits Transfer(from=0x0, to=alice, value=1000).
    assert t.events[-1] == Event("Transfer",
                                 {"from": ZERO_ADDRESS, "to": ALICE, "value": 1000})


@check("transfer moves tokens and conserves supply")
def test_transfer():
    t = ERC20("T", "T")
    t.mint(ALICE, 1000)
    assert t.transfer(ALICE, BOB, 400) is True
    assert t.balance_of(ALICE) == 600
    assert t.balance_of(BOB) == 400
    _supply_invariant(t)


@check("over-spend transfer reverts and changes nothing")
def test_transfer_overspend():
    t = ERC20("T", "T")
    t.mint(ALICE, 100)
    _expect_revert(lambda: t.transfer(ALICE, BOB, 101), "exceeds balance")
    # State untouched by the failed call.
    assert t.balance_of(ALICE) == 100
    assert t.balance_of(BOB) == 0
    _supply_invariant(t)


@check("approve sets allowance and emits Approval")
def test_approve():
    t = ERC20("T", "T")
    t.approve(ALICE, DEX, 250)
    assert t.allowance(ALICE, DEX) == 250
    assert t.events[-1] == Event("Approval",
                                 {"owner": ALICE, "spender": DEX, "value": 250})


@check("transferFrom pulls funds and decrements allowance")
def test_transfer_from():
    t = ERC20("T", "T")
    t.mint(ALICE, 1000)
    t.approve(ALICE, DEX, 250)
    assert t.transfer_from(DEX, ALICE, CAROL, 150) is True
    assert t.balance_of(ALICE) == 850
    assert t.balance_of(CAROL) == 150
    assert t.allowance(ALICE, DEX) == 100  # 250 - 150
    _supply_invariant(t)


@check("transferFrom over allowance reverts")
def test_transfer_from_over_allowance():
    t = ERC20("T", "T")
    t.mint(ALICE, 1000)
    t.approve(ALICE, DEX, 100)
    _expect_revert(lambda: t.transfer_from(DEX, ALICE, CAROL, 101),
                   "insufficient allowance")
    # Nothing moved, allowance intact.
    assert t.balance_of(ALICE) == 1000
    assert t.allowance(ALICE, DEX) == 100


@check("transferFrom over balance reverts even with allowance")
def test_transfer_from_over_balance():
    t = ERC20("T", "T")
    t.mint(ALICE, 50)
    t.approve(ALICE, DEX, 1000)   # generous allowance
    _expect_revert(lambda: t.transfer_from(DEX, ALICE, CAROL, 51),
                   "exceeds balance")


@check("infinite allowance (max uint256) is not decremented")
def test_infinite_allowance():
    t = ERC20("T", "T")
    t.mint(ALICE, 1000)
    t.approve(ALICE, DEX, _MAX_UINT256)
    t.transfer_from(DEX, ALICE, CAROL, 400)
    assert t.allowance(ALICE, DEX) == _MAX_UINT256  # unchanged
    assert t.balance_of(CAROL) == 400


@check("burn destroys tokens and lowers supply")
def test_burn():
    t = ERC20("T", "T")
    t.mint(ALICE, 1000)
    t.burn(ALICE, 250)
    assert t.balance_of(ALICE) == 750
    assert t.total_supply() == 750
    _supply_invariant(t)
    assert t.events[-1] == Event("Transfer",
                                 {"from": ALICE, "to": ZERO_ADDRESS, "value": 250})


@check("burn over balance reverts")
def test_burn_overspend():
    t = ERC20("T", "T")
    t.mint(ALICE, 100)
    _expect_revert(lambda: t.burn(ALICE, 101), "exceeds balance")
    _supply_invariant(t)


@check("zero-address transfers are rejected")
def test_zero_address_guards():
    t = ERC20("T", "T")
    t.mint(ALICE, 100)
    _expect_revert(lambda: t.transfer(ALICE, ZERO_ADDRESS, 1), "zero address")
    _expect_revert(lambda: t.mint(ZERO_ADDRESS, 1), "zero address")
    _expect_revert(lambda: t.approve(ALICE, ZERO_ADDRESS, 1), "zero address")


@check("negative amounts are rejected")
def test_negative_amounts():
    t = ERC20("T", "T")
    t.mint(ALICE, 100)
    _expect_revert(lambda: t.transfer(ALICE, BOB, -1), "negative")
    _expect_revert(lambda: t.mint(ALICE, -1), "negative")


@check("zero-value transfer still succeeds and emits an event (EIP-20)")
def test_zero_value_transfer():
    t = ERC20("T", "T")
    t.mint(ALICE, 100)
    before = len(t.events)
    assert t.transfer(ALICE, BOB, 0) is True
    assert len(t.events) == before + 1
    assert t.events[-1].args["value"] == 0


@check("full scenario keeps the supply invariant end to end")
def test_full_scenario():
    t = ERC20("Scenario", "SCN")
    t.mint(ALICE, 1000)
    t.transfer(ALICE, BOB, 300)
    t.approve(ALICE, DEX, 250)
    t.transfer_from(DEX, ALICE, CAROL, 150)
    t.burn(BOB, 100)
    _supply_invariant(t)
    assert t.total_supply() == 900
    assert t.balance_of(ALICE) == 550
    assert t.balance_of(BOB) == 200
    assert t.balance_of(CAROL) == 150


# --------------------------------------------------------------------------

def main():
    passed = 0
    failed = 0
    for name, fn in _results:
        try:
            fn()
        except AssertionError as e:
            print(f"[FAIL] {name}: {e}")
            failed += 1
        except Exception as e:  # noqa: BLE001 - surface anything unexpected
            print(f"[ERROR] {name}: {type(e).__name__}: {e}")
            failed += 1
        else:
            print(f"[PASS] {name}")
            passed += 1

    print("-" * 60)
    print(f"{passed} passed, {failed} failed, {len(_results)} total")
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
