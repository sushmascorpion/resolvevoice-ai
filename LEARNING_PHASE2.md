# Learning Phase 2 through one call

Imagine EMP001 says "I need access to Visio."

1. **The interface collects the answer.** The CLI reads a line and voice.py receives a transcript. Both use SupportCall.reply. Each caller has a separate graph checkpoint.
2. **The graph chooses a path.** After eligibility and simulated verification, intent_classifier.py interprets the request as SOFTWARE_ACCESS. The model does not decide whether the employee has permission.
3. **The specialist asks for evidence.** software_agent.py finds Visio in the approved catalog. It checks that the product is available, that EMP001 does not already have it, that a license is available and that approval is required.
4. **The service supplies the wording.** The agent requests APPROVAL instructions. software_service.py owns that text. mcp_server.py makes the function callable over local stdio and mcp_client.py checks the response.
5. **The graph waits.** The caller hears how to request approval. LangGraph pauses at confirm_resolution. A yes resolves the support conversation. A no leads to IT referral. Neither answer grants Visio access.

## What the new agents borrow from VPN

Each specialist has the same basic job. Collect facts, choose a supported issue, then fetch approved instructions. The shared workflow checks the employee again before dispatch and validates the steps before presenting them. The application never needs a separate voice version of an agent.

VPN can benefit from interpreting a description alongside connection, network and DNS readings. It uses a model for that decision and checks the chosen diagnosis against the evidence. Account lock and expiration are already explicit facts. Software assignment and approval are explicit too. Python rules handle those choices without another model request.

Try changing the example to EMP001 asking for Slack. The agent sees an existing assignment and skips the new-license and approval checks. Try EMP002 reporting an expired password. The account agent checks for an outage first, then reads the account flags. If a flag is missing, it stops instead of assuming the flag is false.

## Explore without API charges

Run these commands from the project root in PowerShell.

~~~powershell
.\.venv\Scripts\python.exe -m unittest -v test_multi_agent.DecisionTests
.\.venv\Scripts\python.exe -m unittest -v test_multi_agent.RoutingTests
.\.venv\Scripts\python.exe -m unittest -v
~~~

Start with test_software_scenarios to see the decision table. Then read test_cli_real_software_approval to follow the same case through LangGraph and the local server. The tests substitute model responses so the expected path stays reproducible.
