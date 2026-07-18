# ERC-20 Token Engine

**A from-scratch, pure-Python simulation of the ERC-20 fungible-token standard - balances, allowances, transferFrom, mint/burn, and an event log - built to actually understand what a token contract does.**

## What this is

ERC-20 is the interface that virtually every fungible token on Ethereum implements (USDC, DAI, UNI, and thousands more). It is defined by [EIP-20](https://eips.ethereum.org/EIPS/eip-20) and boils down to a small mapping of addresses to balances plus an *allowance* mechanism that lets one account authorize another to spend on its behalf. That allowance flow is what makes DEXes, lending pools, and staking contracts possible.

This repo reimplements that standard as a plain Python state machine so you can read every line of the accounting and authorization logic without the noise of Solidity, gas, or the EVM. It models `totalSupply`, `balanceOf`, `transfer`, `approve`, `allowance`, `transferFrom`, the common `mint`/`burn` extensions, and the `Transfer` / `Approval` event log that real tokens emit and that indexers/wallets read.

## How it works

A token is a contract that owns two mappings. The engine mirrors them exactly:

- **`_balances[address] -> uint`** - how many tokens each account holds. `totalSupply` is the running sum.
- **`_allowances[owner][spender] -> uint`** - how much `spender` is permitted to pull from `owner`.

On real Ethereum, the caller is authenticated by the EVM as `msg.sender`. There is no EVM here, so every state-changing method takes an explicit `caller` argument that stands in for `msg.sender`; the authorization rules are otherwise identical to a production contract.

Key operations and their invariants:

1. **`mint(to, amount)`** - creates supply. `totalSupply += amount`, `_balances[to] += amount`, and it emits `Transfer(from=0x0, to, amount)`. By convention minting is a transfer *from* the zero address.
2. **`transfer(caller, to, amount)`** - requires `_balances[caller] >= amount`, then debits caller / credits `to` and emits `Transfer(caller, to, amount)`.
3. **`approve(caller, spender, amount)`** - sets `_allowances[caller][spender] = amount` and emits `Approval(caller, spender, amount)`.
4. **`transferFrom(caller, from, to, amount)`** - the delegated-spend path. It first *spends the allowance* (`require(allowance(from, caller) >= amount)`, then decrement) and then performs the balance-checked transfer. An allowance equal to `2**256 - 1` is treated as "infinite" and never decremented, matching OpenZeppelin.
5. **`burn(account, amount)`** - destroys supply: `require(balance >= amount)`, `totalSupply -= amount`, and emits `Transfer(from=account, to=0x0, amount)`.

Every illegal action (over-spend, over-allowance, zero-address endpoint, negative amount) raises a `ValueError`, which is the Python analog of a Solidity `require(...)` revert - the state is left unchanged, exactly as a reverted transaction would leave it. A global invariant holds after every call: **`totalSupply == sum(all balances)`**, and the test suite asserts it end to end.

## Features

- Full EIP-20 surface: `total_supply`, `balance_of`, `transfer`, `approve`, `allowance`, `transfer_from`.
- `mint` / `burn` supply-management extensions, modelled as transfers to/from the zero address.
- Append-only **event log** with `Transfer` and `Approval` events, printable as ASCII.
- Real authorization checks: balance guard, allowance guard, zero-address guard, negative-amount guard - each reverts with a descriptive message.
- "Infinite approval" (`2**256 - 1`) semantics that skip allowance decrement, like production tokens.
- `--demo` walkthrough that mints, transfers, does approve + transferFrom, and shows over-spend and over-allowance being rejected, then prints the log.
- 14-test correctness suite (no third-party deps) that verifies round-trips, forgery/authorization rejection, and the supply invariant.

## Tech stack

- **Python 3.8+** - standard library only (`dataclasses`, `typing`). No external packages, no `pip install` needed.

## Installation

```bash
git clone https://github.com/arpitgupta369/erc20-token-engine.git
cd erc20-token-engine
python --version   # 3.8 or newer
```

That's it - there are no dependencies to install.

## Usage

Run the demo:

```bash
python erc20.py --demo
```

Expected output:

```text
================================================================
ERC-20 Token Engine - demo
================================================================
Deployed Demo Token (DEMO), decimals=18
  Alice = 0xA11c...A11c   Bob = 0xB0b0...0B0b
  Carol = 0xCar0...Car0   Dex = 0xDe50...DE50

[1] mint 1000 DEMO to Alice
    totalSupply = 1000,  balanceOf(Alice) = 1000

[2] Alice transfers 300 to Bob
    Alice = 700,  Bob = 300

[3] Alice approves Dex for 250, Dex pulls 150 to Carol
    allowance(Alice -> Dex) = 250
    Alice = 550,  Carol = 150,  remaining allowance = 100

[4] Bob tries to transfer 9999 (balance is only 300) -> should revert
    reverted as expected: ERC20: transfer amount exceeds balance (have 300, need 9999)

[5] Dex tries to pull 200 more (only 100 allowance left) -> should revert
    reverted as expected: ERC20: insufficient allowance (allowed 100, need 200)

[6] Bob burns 100 of his own tokens
    Bob = 200,  totalSupply = 900

Final balances:
    Alice = 550
    Bob   = 200
    Carol = 150
    Dex   = 0
    totalSupply = 900

Event log:
  [0] Transfer(from=0x0000...0000, to=0xA11c...A11c, value=1000)
  [1] Transfer(from=0xA11c...A11c, to=0xB0b0...0B0b, value=300)
  [2] Approval(owner=0xA11c...A11c, spender=0xDe50...DE50, value=250)
  [3] Approval(owner=0xA11c...A11c, spender=0xDe50...DE50, value=100)
  [4] Transfer(from=0xA11c...A11c, to=0xCar0...Car0, value=150)
  [5] Transfer(from=0xB0b0...0B0b, to=0x0000...0000, value=100)

Demo complete.
```

Run the test suite:

```bash
python test_erc20.py
```

Expected output (tail):

```text
[PASS] mint credits balance and raises supply
...
[PASS] full scenario keeps the supply invariant end to end
------------------------------------------------------------
14 passed, 0 failed, 14 total
```

Use it as a library:

```python
from erc20 import ERC20, ALICE, BOB

tok = ERC20("My Token", "MYT", decimals=18)
tok.mint(ALICE, 1_000)
tok.transfer(ALICE, BOB, 250)
print(tok.balance_of(BOB))          # 250
print(tok.total_supply())           # 1000
print(tok.event_log())
```

## Project structure

```text
erc20-token-engine/
├── erc20.py          # ERC20 state machine + Event log + --demo walkthrough
├── test_erc20.py     # 14 correctness tests (stdlib-only runner)
├── README.md         # this file
├── LICENSE           # MIT
└── .gitignore
```

## Security / Educational disclaimer

**This is an educational / reference implementation for learning how the ERC-20 standard works. It is NOT audited, NOT constant-time, and NOT intended for production or for handling real funds.** It runs entirely in-process as a Python simulation - there is no blockchain, no consensus, no gas metering, and no cryptographic account authentication (the `caller` argument is a stand-in for `msg.sender`, not a verified signature). Real ERC-20 deployments face concerns this toy does not model, including the well-known `approve`/`transferFrom` front-running race, reentrancy, integer-overflow behavior of the EVM, and fee-on-transfer edge cases. Do not deploy this or use it to move value of any kind. Study it, break it, and read a well-audited implementation such as OpenZeppelin's before writing a token you intend to ship.

---

Built by **Arpit Gupta** - [GitHub](https://github.com/arpitgupta369) . [LinkedIn](https://linkedin.com/in/arpit-gupta-060b302a7/)
