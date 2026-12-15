# The claims pilot

From the head of claims operations at UnderCover Travel Insurance.

## How claims work today

UnderCover sells travel insurance on three plans: Economy, Premium and First. Our three claims handlers work through a queue of claims by hand. For each claim, a handler reads the customer's story and documents and checks them against the policy and our policy wording. Then they approve the claim with a payout, decline it or refer it. A claim is referred when it needs someone's judgment or more information, as the claims manual explains.

## The pilot

We want an AI agent, the UnderCover Agent, to work the queue the way a handler does. For each claim it should:

- read the claim and the customer's policy and claim history, and look up the sections of the policy wording and the claims manual it needs, the way a handler would
- approve, decline or refer the claim
- work out the payout when it approves
- explain the decision in two or three sentences, along with the relevant section of the policy

Our goal is to handle claims straight through, as accurately as our handlers do.

A handler starts a dispatch from the queue page, choosing N, the number of claim agents at once, from 1 to 25. A dispatcher with no model of its own works every claim in progress and every waiting claim, oldest submitted first, with up to N claim agents at once, each working one claim in its own thread. Only one dispatch or evaluation runs at a time. When it finishes, it sums up from our records how many claims were approved, declined and referred, each payout waiting for a sign-off, and each claim left for a handler or still in progress. A handler can also work one named claim from the command line.

Problems are put right without stopping the dispatch. A rate limit or a timeout is waited out and the claim carries on as the same attempt; if they keep coming, the claim stays in progress for the next dispatch. A claim that fails before it is decided goes back in the queue and is tried once more, and a claim that fails twice is left for a handler. No claim is ever decided or paid twice.

When the agent approves a payout that needs a handler's sign-off, it waits for one, keeping everything it has worked out. As soon as a handler signs off, the agent picks the claim up where it stopped and pays it; if the agent's service isn't running then, the next dispatch does so. If the agent is stopped partway through a claim, by a crash, a restart or Ctrl-C, the next dispatch carries on with that claim from where it got to, and that doesn't count as a new attempt. A dispatch that was stopped shows as stopped.

We record the tokens and cost of every model call and the time the agent spends on each claim, leaving out any wait for a sign-off, with the dispatch or evaluation they happened in.

To check the agent, a handler runs an evaluation on one of our two labelled sets, whole or just its five `tiny` claims: the queue's 25 claims, or the 25 held-out claims. It works copies of the claims through the same dispatcher and claim agent, and leaves the queue as it was. Nobody signs a copy off, and its saved progress is cleared once its work ends. The scores come from our records with the measures from our team's labs; a claim the agent didn't decide counts as a referral.

## What the team needs to see

- The queue, with where each claim stands: waiting, in progress, waiting for sign-off, decided or left for a handler.
- On the queue page, the latest dispatch: each of its claims and where it stands, its model cost and time, and its summary once it has finished.
- A Scoreboard page listing the evaluations, newest first, with decision accuracy, accuracy, the cost of mistakes, the straight-through rate, model cost and time per claim and the time for the whole run. Each evaluation opens to its claims, with the handler's decision and payout beside the agent's and the misses marked.
- Each claim in full, with the agent's decision and its reasons.
- What the agent is doing on a claim while it works, step by step, including the sections of the wording and the manual it read.
- The agent's instructions for working a claim, read only.

## Rules

- A payout over $1,000 needs a handler's sign-off. The agent can approve such a claim, but the payment waits until a handler signs off. The system must block the payment until then, even if the agent tries to pay.
- Decisions follow the policy wording and the claims manual. The wording comes first; the manual explains how we read it and covers what it leaves open.
- Our handlers' own decisions on these claims are in `data/evals/`. We use them to check the agent's work. The agent must never see them.
- Amounts are in US dollars.

## Our records

Everything is in `data/`, described in `data/README.md`: the claims queue, the policies, the customers, the plans, the handlers, the policy wording and the claims manual. The held-out claims in `data/evals/` are for checking the agent and stay out of the queue; an evaluation works copies of them.

## Not for now

- No sign-in. Everyone who uses the screens sees everything.
- No real payments.
- No messages to customers.