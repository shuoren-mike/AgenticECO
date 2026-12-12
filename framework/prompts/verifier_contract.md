# Independent verifier — contract (frozen, external)

| | |
|---|---|
| Reads | baseline + candidate TOOL artifacts and the gates registered before execution |
| Never reads | model text of any agent |
| Gates | routing completion · DRC · max/min timing · structural equivalence · preservation |
| Verdict | PASS -> commit X' · FAIL -> roll back, artifacts join the evidence set |

A failure can change the agent's procedure; it can never change the standard.
When the objective is unreachable within the edit space, the loop returns a
VERIFIED FAILURE backed by the same artifacts as a success.
