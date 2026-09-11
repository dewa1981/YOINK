# Scoring

Two numbers, both computed only from the files in the vault and the ledger
beside them, and both easy to get subtly wrong in a flattering direction — which
is why the arithmetic is pinned down by tests rather than described.

---

## Alive and dead

A note is **alive** if any of these is true:

- something links to it
- it links to something that exists
- you opened it in yoink after the day you saved it
- it carries a claim that has not settled yet

Otherwise it is **dead**.

A dead note is not deleted, not hidden and not judged. It sits there exactly as
you left it. It is simply counted, and the count is the one number that says
whether your second brain is a brain or a landfill.

Three details that matter:

- **Glancing at it the same day does not count.** Opening a note four minutes
  after saving it is finishing the capture, not coming back to it. The window is
  one day.
- **A link to a note that does not exist is not a link.** A dangling
  `[[wikilink]]` cannot keep anything alive; `yoink doctor` lists them.
- **A note linking to itself is connected to nothing.**

Reading a note is the only thing yoink records about you. It lives in your own
vault, in `.yoink/ledger.jsonl`, and `rm -rf .yoink/` erases it completely.
Without it there is no way to tell a note you return to weekly from one you have
not looked at since the day you saved it — which is the entire distinction.

```bash
yoink dead          # oldest first. Most vaults have never seen this list.
```

---

## The record

Any note with a `confidence:` on a claim that has since settled goes on the
scoreboard.

```
said       75%      average confidence, folded to the side you took
right      40%      how often that side was the right one
gap        +35 pts  overconfident
brier      0.388    0 perfect · 0.25 a coin · 1 certain and wrong
```

**said** is folded to the side you took: writing 20% on a claim is an 80% bet
*against* it, and it is scored as one. Otherwise a habit of betting against
things would look like modesty.

**right** counts only the claims where you took a side. A claim at exactly 50%
is not a forecast, and it is left out of this number rather than counted as half
a win.

**gap** is `said − right`. Positive is overconfidence, and it usually is.

**brier** is the mean of `(p − outcome)²` — the same proper scoring rule used
for weather forecasts since 1950.

### Why Brier and not something friendlier

A scoring rule is *proper* when your best expected score comes from reporting
what you actually believe. Brier is the simplest one.

If you think something is 70% likely, saying 70% minimises your expected
`(p − outcome)²`. Saying 95% to look decisive scores better on the days you are
right and much worse on the days you are not, and the arithmetic works out
against you. Saying 50% on everything to stay safe parks you at 0.25 forever,
which is exactly the score of a coin.

There is no way to look good at this except by being right, or by being honest
about how right you expect to be.

### What cannot move the number

- **Writing more notes.** A vault of ten thousand notes and one settled claim
  has the score of that one claim. A test asserts this directly.
- **Settling twice.** Refused.
- **Editing a confidence after the outcome.** The ledger recorded the original,
  and `yoink doctor` names the edited line.
- **An unsettled claim.** Never graded, whatever you wrote on it.
- **A settled claim with no confidence.** Counts as a hit or a miss, is never
  graded — you did not say a number, so there is nothing to score.

---

## The headline

```
35 notes  ·  14 alive  ·  21 never opened again  ·  5 claims settled  ·  +35 pts overconfident
```

That line sits in the header of the terminal at all times, and it is the reason
the header exists. Everything else in the bar — even the vault's path — gives
way to it before a single fact of it is dropped.
