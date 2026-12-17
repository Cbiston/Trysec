# Supervised research agent

The agent is a fixed, sequential orchestration layer over `bin/research request`.
It cannot execute model-generated shell commands. Every request is constructed
from the policy and fixed HYP-036 matrix in `bin/agent.py`.

P_AS_D without a target means platform P authenticated with Stripe-Account:D;
it is never independent D authentication. P_AS_D combined with an explicit
target is rejected as ambiguous.

Launch with `bin/research experiment start HYP-036 --title "Stripe-Account authorization continuation"`, then
`bin/research agent plan HYP-036 --experiment EXP-NNN` and
`bin/research agent run AGENT-ID --pause-after 1`. Review the run directory
under `experiments/EXP-NNN/agent-runs/`. Interrupted or timed-out requests are
ambiguous and never replayed automatically. The agent never closes experiments
or resolves hypotheses.
