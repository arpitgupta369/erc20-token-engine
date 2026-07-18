"""
erc20.py - An educational, from-scratch simulation of an ERC-20 fungible token.

This mirrors the EIP-20 standard (https://eips.ethereum.org/EIPS/eip-20):
totalSupply, balanceOf, transfer, approve, allowance, transferFrom, plus the
mint/burn extensions and the Transfer / Approval event log that real tokens emit.

It is a *state machine*, not a real smart contract. On Ethereum, `msg.sender` is
the authenticated caller supplied by the EVM. Here there is no EVM, so every
method takes an explicit `caller` address to stand in for `msg.sender`. All the
authorization logic (who may move whose tokens) is the same as a real contract.

Educational reference only - see the disclaimer in README.md.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List

# The ERC-20 spec uses the zero address as the canonical "nowhere" account.
# Minting is a Transfer *from* the zero address; burning is a Transfer *to* it.
ZERO_ADDRESS = "0x0000000000000000000000000000000000000000"


@dataclass(frozen=True)
class Event:
    """A single log entry, matching the two events defined by EIP-20.

    Transfer(from, to, value)  - emitted by transfer / transferFrom / mint / burn
    Approval(owner, spender, value) - emitted by approve
    """

    name: str            # "Transfer" or "Approval"
    args: dict           # keyword args for that event

    def __str__(self) -> str:
        inner = ", ".join(f"{k}={_short(v) if _is_addr(v) else v}"
                          for k, v in self.args.items())
        return f"{self.name}({inner})"


class ERC20:
    """A single fungible token contract, in pure Python.

    Balances and allowances are held in plain dicts (the EVM equivalent is a
    `mapping(address => uint256)`). Every state-changing method performs the same
    require()-style checks a Solidity contract would, and reverts by raising
    ValueError instead of consuming gas.
    """

    def __init__(self, name: str, symbol: str, decimals: int = 18):
        self.name = name
        self.symbol = symbol
        self.decimals = decimals

        self._total_supply: int = 0
        self._balances: Dict[str, int] = {}
        # _allowances[owner][spender] = amount the spender may pull from owner
        self._allowances: Dict[str, Dict[str, int]] = {}
        self.events: List[Event] = []

    # ---- read-only views (ERC-20 "view" functions) -----------------------

    def total_supply(self) -> int:
        return self._total_supply

    def balance_of(self, account: str) -> int:
        return self._balances.get(account, 0)

    def allowance(self, owner: str, spender: str) -> int:
        return self._allowances.get(owner, {}).get(spender, 0)

    # ---- internal helpers (the EVM's private _transfer / _mint / _burn) ---

    def _emit(self, event: Event) -> None:
        self.events.append(event)

    def _transfer(self, sender: str, to: str, amount: int) -> None:
        # EIP-20: transfers of 0 value MUST be treated as normal transfers and
        # fire an event. We still forbid the zero address as a real endpoint so
        # that only mint/burn can touch it.
        if sender == ZERO_ADDRESS:
            raise ValueError("ERC20: transfer from the zero address")
        if to == ZERO_ADDRESS:
            raise ValueError("ERC20: transfer to the zero address")
        if amount < 0:
            raise ValueError("ERC20: negative amount")

        sender_balance = self.balance_of(sender)
        if sender_balance < amount:
            raise ValueError(
                f"ERC20: transfer amount exceeds balance "
                f"(have {sender_balance}, need {amount})"
            )

        self._balances[sender] = sender_balance - amount
        self._balances[to] = self.balance_of(to) + amount
        self._emit(Event("Transfer", {"from": sender, "to": to, "value": amount}))

    def _approve(self, owner: str, spender: str, amount: int) -> None:
        if owner == ZERO_ADDRESS:
            raise ValueError("ERC20: approve from the zero address")
        if spender == ZERO_ADDRESS:
            raise ValueError("ERC20: approve to the zero address")
        if amount < 0:
            raise ValueError("ERC20: negative amount")

        self._allowances.setdefault(owner, {})[spender] = amount
        self._emit(Event("Approval",
                         {"owner": owner, "spender": spender, "value": amount}))

    def _spend_allowance(self, owner: str, spender: str, amount: int) -> None:
        """Deduct `amount` from spender's allowance, enforcing the cap.

        By convention an allowance of the max uint256 is treated as "infinite"
        and never decremented - this matches OpenZeppelin's implementation.
        """
        current = self.allowance(owner, spender)
        if current != _MAX_UINT256:
            if current < amount:
                raise ValueError(
                    f"ERC20: insufficient allowance "
                    f"(allowed {current}, need {amount})"
                )
            self._approve(owner, spender, current - amount)

    # ---- public ERC-20 API ------------------------------------------------

    def transfer(self, caller: str, to: str, amount: int) -> bool:
        """Move `amount` of the caller's own tokens to `to`. Returns True."""
        self._transfer(caller, to, amount)
        return True

    def approve(self, caller: str, spender: str, amount: int) -> bool:
        """Let `spender` withdraw up to `amount` from the caller's balance."""
        self._approve(caller, spender, amount)
        return True

    def transfer_from(self, caller: str, sender: str, to: str, amount: int) -> bool:
        """Move `amount` from `sender` to `to`, spending the caller's allowance.

        This is the flow that powers DEXes and staking contracts: `sender`
        approves a contract, then the contract calls transferFrom to pull funds.
        """
        self._spend_allowance(sender, caller, amount)
        self._transfer(sender, to, amount)
        return True

    # ---- supply management (ERC-20 extensions) ---------------------------

    def mint(self, to: str, amount: int) -> None:
        """Create `amount` new tokens and credit them to `to`."""
        if to == ZERO_ADDRESS:
            raise ValueError("ERC20: mint to the zero address")
        if amount < 0:
            raise ValueError("ERC20: negative amount")

        self._total_supply += amount
        self._balances[to] = self.balance_of(to) + amount
        # Mint is modelled as a Transfer from the zero address.
        self._emit(Event("Transfer",
                         {"from": ZERO_ADDRESS, "to": to, "value": amount}))

    def burn(self, account: str, amount: int) -> None:
        """Destroy `amount` of `account`'s tokens, shrinking total supply."""
        if account == ZERO_ADDRESS:
            raise ValueError("ERC20: burn from the zero address")
        if amount < 0:
            raise ValueError("ERC20: negative amount")

        balance = self.balance_of(account)
        if balance < amount:
            raise ValueError(
                f"ERC20: burn amount exceeds balance (have {balance}, need {amount})"
            )

        self._balances[account] = balance - amount
        self._total_supply -= amount
        # Burn is modelled as a Transfer to the zero address.
        self._emit(Event("Transfer",
                         {"from": account, "to": ZERO_ADDRESS, "value": amount}))

    # ---- convenience ------------------------------------------------------

    def event_log(self) -> str:
        """Render the full event log as ASCII lines (index + event)."""
        if not self.events:
            return "(no events)"
        width = len(str(len(self.events) - 1))
        return "\n".join(f"  [{i:>{width}}] {e}" for i, e in enumerate(self.events))


_MAX_UINT256 = (1 << 256) - 1


def _is_addr(v) -> bool:
    return isinstance(v, str) and v.startswith("0x")


def _short(addr: str) -> str:
    """Shorten an address for display: 0x0000...0000."""
    if not _is_addr(addr) or len(addr) <= 11:
        return addr
    return f"{addr[:6]}...{addr[-4:]}"


# Deterministic, human-readable stand-in addresses for the demo/tests.
ALICE = "0xA11ce0000000000000000000000000000000A11c"
BOB   = "0xB0b0000000000000000000000000000000000B0b"
CAROL = "0xCar010000000000000000000000000000000Car0"
DEX   = "0xDe5000000000000000000000000000000000DE50"


def _demo() -> None:
    """Run the required demo: mint, transfer, approve+transferFrom, and show
    that over-spend and over-allowance are rejected. Prints the event log."""
    print("=" * 64)
    print("ERC-20 Token Engine - demo")
    print("=" * 64)

    tok = ERC20(name="Demo Token", symbol="DEMO", decimals=18)
    print(f"Deployed {tok.name} ({tok.symbol}), decimals={tok.decimals}")
    print(f"  Alice = {_short(ALICE)}   Bob = {_short(BOB)}")
    print(f"  Carol = {_short(CAROL)}   Dex = {_short(DEX)}\n")

    # 1) mint --------------------------------------------------------------
    print("[1] mint 1000 DEMO to Alice")
    tok.mint(ALICE, 1000)
    print(f"    totalSupply = {tok.total_supply()},  "
          f"balanceOf(Alice) = {tok.balance_of(ALICE)}\n")

    # 2) transfer ----------------------------------------------------------
    print("[2] Alice transfers 300 to Bob")
    tok.transfer(ALICE, BOB, 300)
    print(f"    Alice = {tok.balance_of(ALICE)},  Bob = {tok.balance_of(BOB)}\n")

    # 3) approve + transferFrom -------------------------------------------
    print("[3] Alice approves Dex for 250, Dex pulls 150 to Carol")
    tok.approve(ALICE, DEX, 250)
    print(f"    allowance(Alice -> Dex) = {tok.allowance(ALICE, DEX)}")
    tok.transfer_from(DEX, ALICE, CAROL, 150)
    print(f"    Alice = {tok.balance_of(ALICE)},  Carol = {tok.balance_of(CAROL)},"
          f"  remaining allowance = {tok.allowance(ALICE, DEX)}\n")

    # 4) reject over-spend -------------------------------------------------
    print("[4] Bob tries to transfer 9999 (balance is only 300) -> should revert")
    try:
        tok.transfer(BOB, CAROL, 9999)
        print("    ERROR: over-spend was NOT rejected!")
    except ValueError as e:
        print(f"    reverted as expected: {e}\n")

    # 5) reject over-allowance --------------------------------------------
    print("[5] Dex tries to pull 200 more (only 100 allowance left) -> should revert")
    try:
        tok.transfer_from(DEX, ALICE, CAROL, 200)
        print("    ERROR: over-allowance was NOT rejected!")
    except ValueError as e:
        print(f"    reverted as expected: {e}\n")

    # 6) burn --------------------------------------------------------------
    print("[6] Bob burns 100 of his own tokens")
    tok.burn(BOB, 100)
    print(f"    Bob = {tok.balance_of(BOB)},  totalSupply = {tok.total_supply()}\n")

    print("Final balances:")
    for label, addr in (("Alice", ALICE), ("Bob", BOB), ("Carol", CAROL), ("Dex", DEX)):
        print(f"    {label:<5} = {tok.balance_of(addr)}")
    print(f"    totalSupply = {tok.total_supply()}")

    print("\nEvent log:")
    print(tok.event_log())
    print("\nDemo complete.")


if __name__ == "__main__":
    import sys

    if "--demo" in sys.argv or len(sys.argv) == 1:
        _demo()
    else:
        print("usage: python erc20.py --demo")
