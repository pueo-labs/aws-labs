# Known-Bad Teardown Failure Matrix (All Must Fail Clean)

| # | Simulated Failure Mode | Required Result |
| --- | --- | --- |
| 1 | `stack-create-complete` fails (`ROLLBACK_COMPLETE`) | Early inventory exists; `destroy.py` deletes stack cleanly. |
| 2 | Repeat `destroy.py` invoked twice on deleted stack | Idempotent `clean: true`, zero unowned resources touched. |
| 3 | Local `.runs/<id>.inventory.json` missing while stack exists | Fallback discovers stack by name and calls `delete-stack`. |
| 4 | `AccessDeniedException` on IAM / Logs / AgentCore recheck | Observation classified `unknown`; `clean` MUST be `false`. |
| 5 | `ResourceStatus: DELETE_SKIPPED` or retained resource | Observation classified `present`; `clean` MUST be `false`. |
| 6 | Unowned neighbor resources exist in account | Ignored completely; owned `RunId` resources verified `absent`. |
| 7 | `SIGINT` / crash mid-deploy in `run.py` | `finally` still runs `destroy` + `verify_clean` and redacts 12-digit account IDs. |
