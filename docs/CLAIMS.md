# Claims

A note with five extra lines of frontmatter is no longer a note. It is a bet
with a date on it.

```yaml
---
title: Robinhood Chain testnet clears 10M transactions
claim: tx count is at or above 10000000
settles: 2026-10-01
reads: chain:robinhood-testnet/txcount
test: gte 10000000
confidence: 0.7
---
```

| field | means |
|---|---|
| `claim` | what you are betting, in words that name a number |
| `settles` | the first day it can be answered |
| `reads` | where the answer comes from |
| `test` | how to turn that number into true or false |
| `confidence` | 0–1, strictly. This is the thing that gets graded |

## Why `reads:` and not `source:`

`source:` already means "where this note came from" in every Obsidian vault on
earth. A clipping's URL is not the thing that settles a bet about it, and
letting one field mean both would eventually settle a claim from the address of
the article that inspired it.

(`source:` is still accepted on a note that is already a claim, so older vaults
keep working. It is never read off a plain clipping.)

## Making one

```bash
yoink claim robinhood-chain-testnet \
  --claim "tx count is at or above 10000000" \
  --settles 2026-10-01 \
  --reads chain:robinhood-testnet/txcount \
  --test "gte 10000000" \
  --confidence 0.7
```

or in one go, at capture time:

```bash
yoink "testnet is quieter than people think" \
  --claim "tx count is at or above 10000000" --settles 2026-10-01 \
  --reads chain:robinhood-testnet/txcount --test "gte 10000000" --confidence 0.7
```

or by typing the five fields into the note in Obsidian. They are just
frontmatter; yoink finds them next time it looks.

## Sources

```
file:path/to/data.json#key.path       a JSON file, by key path (`rows.2` indexes a list)
csv:bars.csv#close@2026-10-01         a column, on a date
chain:<network>/<metric>              a public chain, over JSON-RPC
manual:<url>                          you read it, and the address is recorded
```

Each returns a number **and a note of where it came from**, which is written
into the note as `read_from:` — so a settlement names the file, the column, or
the chain and block, rather than just asserting a value.

`manual:` requires `--value` at settlement time. It is not a loophole: it stores
the address and the number you typed, so the settlement can be argued with. What
it will not let you do is settle without writing down where you got it.

### chain:

```
chain:robinhood/blocknumber
chain:robinhood-testnet/gasprice
chain:ethereum/balance/0xabc…
chain:robinhood/txcount/0xabc…
chain:robinhood-testnet/chainid
```

| network | chain id |
|---|---|
| `robinhood` | 4663 |
| `robinhood-testnet` | 46630 |
| `ethereum` | 1 |

Before reading anything, yoink calls `eth_chainId` and **refuses if the endpoint
reports a chain other than the one the claim named.** A mainnet answer cannot
quietly settle a testnet bet.

`src/yoink/chain.py` contains four JSON-RPC methods and all four read. There is
no send, no signing, no key handling and no wallet — and a test parses the file
to prove those words do not appear in it. yoink cannot spend anything because
the capability is absent from the source, not because it chooses not to.

## Tests

```
gte 10          at or above
lte 3.5         at or below
gt 0            strictly above
lt 5            strictly below
eq 1            exactly
neq 1           anything but
between 2 4     inclusive on both ends
```

That is the complete list. A test that cannot be applied to a number is refused
at the moment you write it, not discovered on the day it was supposed to settle.

## What gets refused, and why

| refusal | reason |
|---|---|
| `"moon"`, `"significantly"`, `"probably"`, `"roughly"`, `"soon"` … | cannot be settled by reading a number |
| a date today or earlier | you cannot bet on yesterday's race |
| a source without a kind | nobody could check it |
| a test that is not in the list above | it could not be applied |
| a confidence of exactly 0 or 1 | not a probability; also, no |
| a note that is already settled | settling twice is how a record gets flattering |

Every refusal names the rule it broke and the word that broke it.

## Settling

```bash
yoink settle                     # everything whose date has arrived
yoink settle <note>              # one, by name
yoink settle --value 4           # for a manual: source
yoink settle --today 2026-10-02  # pretend, for testing
```

or press `s` in the terminal, which settles everything due and reports what it
could not read.

Settlement writes four fields into the note itself:

```yaml
outcome: false
reading: 8412998
settled: 2026-10-01T09:14:22
read_from: robinhood-testnet @ block 9412998
```

**A source that cannot be read leaves the claim open.** yoink would rather show
you an unsettled bet forever than invent an answer for it.
