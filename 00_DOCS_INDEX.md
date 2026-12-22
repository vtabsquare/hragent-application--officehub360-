# 00. Reading order for the agent documents

Read top to bottom. Each plan is followed by the document that reports what was built from it.

| # | Document | Kind | What it is |
|---|---|---|---|
| 01 | [01_SELF_LEARNING_AGENTS_PLAN.md](01_SELF_LEARNING_AGENTS_PLAN.md) | Plan | The agents, their layers and how they learn |
| 02 | [02_LEARNING_MECHANISM_IMPLEMENTATION.md](02_LEARNING_MECHANISM_IMPLEMENTATION.md) | Design | Validation-gated learning: how a threshold is learned and approved |
| 03 | [03_IMPLEMENTATION_STATUS.md](03_IMPLEMENTATION_STATUS.md) | Status | What is built, section by section, kept up to date (latest: section 15) |
| 04 | [04_SCENARIO_CATALOG.md](04_SCENARIO_CATALOG.md) | Catalogue | Every scenario by module with its current status. The Operations Room's Register tab is built from it |
| 05 | [05_SECURITY_FIX_PLAN.md](05_SECURITY_FIX_PLAN.md) | Plan | Protecting the backend's write actions |
| 06 | [06_LEARNING_FROM_CORRECTIONS_PLAN.md](06_LEARNING_FROM_CORRECTIONS_PLAN.md) | Plan | Learning from what people do after an alert |
| 07 | [07_PRODUCTION_REAL_DATA_REPORT.md](07_PRODUCTION_REAL_DATA_REPORT.md) | Report | Production on real data, read-only, with evidence |
| 08 | [08_APPLICATION_FUNCTIONALITY_INVENTORY.md](08_APPLICATION_FUNCTIONALITY_INVENTORY.md) | Inventory | What the application does today |
| 09 | [09_AGENT_GAP_ANALYSIS.md](09_AGENT_GAP_ANALYSIS.md) | Analysis | 08 against the agents: what they did not know |
| 10 | [10_WHAT_THE_AGENTS_AND_ASSISTANT_DO.md](10_WHAT_THE_AGENTS_AND_ASSISTANT_DO.md) | Explainer | The agents and the assistant in plain words |
| 11 | [11_SCENARIOS_IMPLEMENTATION_PLAN.md](11_SCENARIOS_IMPLEMENTATION_PLAN.md) | Plan | Build the remaining scenarios and close the 09 gaps |
| 12 | [12_SCENARIOS_CLOSURE_REPORT.md](12_SCENARIOS_CLOSURE_REPORT.md) | Report | 11 and 09 closed item by item: file, test, state, what is left and why |
| 13 | [13_REAL_DATA_LEARNING_IMPLEMENTATION_PLAN.md](13_REAL_DATA_LEARNING_IMPLEMENTATION_PLAN.md) | Plan | Learning from real data: store, adapters for every check, backfill, gates, privacy, monitoring |
| 14 | [14_REAL_DATA_LEARNING_CLOSURE_REPORT.md](14_REAL_DATA_LEARNING_CLOSURE_REPORT.md) | Report | 13 item by item: what is built, the test that proves it, the defaults chosen, and the decisions still yours |
| 15 | [15_AGENT_ACTION_PLAN.md](15_AGENT_ACTION_PLAN.md) | Plan | Agents that do the work, not only alert: the action for each of the 145 alerts |
| 16 | [16_REVIEW_PLAN.md](16_REVIEW_PLAN.md) | Plan | The manager's review: super admin, agents that act, prompt box, own scenarios, new dashboard sections |
| 17 | [17_REVIEW_CLOSURE_REPORT.md](17_REVIEW_CLOSURE_REPORT.md) | Report | 16 point by point: what changed and where, what to do before deploying, the off switches |
| 22 | [22_OFFICEHUB360_V1_2_FINAL_IMPLEMENTATION_PLAN.md](22_OFFICEHUB360_V1_2_FINAL_IMPLEMENTATION_PLAN.md) | Plan | Version 1.2: bulk assign, daily meetings, checklists, Tasks vs. Meetings |
| 23 | [23_OFFICEHUB360_V1_2_CLOSURE_REPORT.md](23_OFFICEHUB360_V1_2_CLOSURE_REPORT.md) | Report | 22 closed: what was built, tests, what to do before deploying |

Developer notes: [agents/README.md](agents/README.md). Settings: [agents/.env.example](agents/.env.example).
