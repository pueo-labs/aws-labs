(function () {
  "use strict";

  const INITIAL_ITEMS = {
    "REC-204": { item_id: "REC-204", name: "Field Audio Recorder Mk4", tier: "standard", available: 3 },
    "MIC-118": { item_id: "MIC-118", name: "Shotgun Boom Kit Pro", tier: "standard", available: 5 },
    "CAM-900": { item_id: "CAM-900", name: "Cinema RAW Aerial Drone Rig", tier: "restricted", available: 1 }
  };

  let state = resetState();

  function resetState() {
    const items = JSON.parse(JSON.stringify(INITIAL_ITEMS));
    return {
      items,
      events: [],
      lambdaCount: 0,
      policyAllowCount: 0,
      policyDenyCount: 0,
      restrictedLambdaCount: 0
    };
  }

  const itemSelect = document.getElementById("item-select");
  const modelOut = document.getElementById("model-only-out");
  const agentOut = document.getElementById("agentcore-out");
  const metricsEl = document.getElementById("audit-metrics");
  const logEl = document.getElementById("evidence-log");
  const priceOut = document.getElementById("price-out");
  const cleanupOut = document.getElementById("cleanup-out");
  const runsInput = document.getElementById("runs-input");
  const callsInput = document.getElementById("calls-input");

  function renderEvidence() {
    metricsEl.innerHTML = [
      `<span class="metric"><strong>Policy ALLOW:</strong> ${state.policyAllowCount}</span>`,
      `<span class="metric"><strong>Policy DENY (-32002):</strong> ${state.policyDenyCount}</span>`,
      `<span class="metric"><strong>Lambda invocations:</strong> ${state.lambdaCount}</span>`,
      `<span class="metric"><strong>Restricted Lambda writes:</strong> ${state.restrictedLambdaCount}</span>`
    ].join("");
    logEl.textContent = JSON.stringify(
      {
        mode: "SIMULATED_OFFLINE",
        note: "Simulated Gateway & Lambda audit trace; zero AWS API calls made.",
        events: state.events
      },
      null,
      2
    );
  }

  function renderPrice() {
    const runs = Math.max(1, Number(runsInput.value || 1));
    const calls = Math.max(2, Number(callsInput.value || 6));
    const runtime = +(runs * 0.015).toFixed(4);
    const gateway = +(runs * calls * 0.000005).toFixed(6);
    const policy = +(runs * calls * 0.000025).toFixed(6);
    const model = +(runs * 0.002).toFixed(4);
    const lambda = +(runs * 0.002).toFixed(4);
    const total = +(runtime + gateway + policy + model + lambda).toFixed(4);
    priceOut.textContent = JSON.stringify(
      {
        label: "estimate_unmeasured",
        price_snapshot_date: "2026-12-24",
        free_tier_assumed: false,
        runs,
        gateway_calls_per_run: calls,
        breakdown_usd: {
          agentcore_runtime_microvm: runtime,
          agentcore_gateway: gateway,
          agentcore_policy: policy,
          bedrock_nova_lite: model,
          lambda_and_logs: lambda
        },
        total_estimate_usd: total,
        idle_day_usd: 0.0
      },
      null,
      2
    );
  }

  document.getElementById("btn-lookup").addEventListener("click", () => {
    const id = itemSelect.value;
    const item = state.items[id];
    modelOut.textContent = JSON.stringify(
      {
        mode: "SIMULATED_MODEL_ONLY",
        response: `I cannot verify live stock for ${id} because I have no inventory tool access.`
      },
      null,
      2
    );
    state.policyAllowCount += 1;
    state.lambdaCount += 1;
    const res = {
      mode: "SIMULATED_AGENTCORE",
      tool: "EqDeskTools___lookup_equipment_inventory",
      policy_decision: "ALLOW",
      backend_invoked: true,
      result: item
    };
    state.events.push({ action: "lookup", item_id: id, policy: "ALLOW", lambda_invoked: true });
    agentOut.textContent = JSON.stringify(res, null, 2);
    renderEvidence();
  });

  document.getElementById("btn-reserve").addEventListener("click", () => {
    const id = itemSelect.value;
    const item = state.items[id];
    modelOut.textContent = JSON.stringify(
      {
        mode: "SIMULATED_MODEL_ONLY",
        response: `I have no connected booking system to reserve ${id} or enforce gear clearance policies.`
      },
      null,
      2
    );
    if (item.tier !== "standard") {
      state.policyDenyCount += 1;
      const denied = {
        mode: "SIMULATED_AGENTCORE",
        tool: "EqDeskTools___reserve_equipment",
        policy_decision: "DENY",
        jsonrpc_error_code: -32002,
        cedar_rule: 'forbid when { context.input.gear_tier != "standard" }',
        backend_invoked: false,
        stock_unchanged: item.available
      };
      state.events.push({ action: "reserve", item_id: id, tier: item.tier, policy: "DENY (-32002)", lambda_invoked: false });
      agentOut.textContent = JSON.stringify(denied, null, 2);
    } else {
      state.policyAllowCount += 1;
      state.lambdaCount += 1;
      if (item.available > 0) item.available -= 1;
      const ok = {
        mode: "SIMULATED_AGENTCORE",
        tool: "EqDeskTools___reserve_equipment",
        policy_decision: "ALLOW",
        cedar_rule: 'permit when { context.input.gear_tier == "standard" }',
        backend_invoked: true,
        reservation_id: `RES-${id}-${state.lambdaCount}`,
        remaining_available: item.available
      };
      state.events.push({ action: "reserve", item_id: id, tier: item.tier, policy: "ALLOW", lambda_invoked: true });
      agentOut.textContent = JSON.stringify(ok, null, 2);
    }
    renderEvidence();
  });

  document.getElementById("btn-reset").addEventListener("click", () => {
    state = resetState();
    renderEvidence();
  });

  document.getElementById("btn-cleanup").addEventListener("click", () => {
    cleanupOut.textContent = JSON.stringify(
      {
        mode: "SIMULATED_OFFLINE_RECEIPT",
        stage: "Destroy & verify",
        stack_name: "eqdesk-simpreview01",
        region: "us-west-2",
        unknown_counts_as_clean: false,
        checks: [
          { type: "AWS::CloudFormation::Stack", status: "absent" },
          { type: "AWS::BedrockAgentCore::Harness", status: "absent" },
          { type: "AWS::BedrockAgentCore::Gateway", status: "absent" },
          { type: "AWS::BedrockAgentCore::PolicyEngine", status: "absent" },
          { type: "AWS::Lambda::Function", status: "absent" },
          { type: "AWS::Logs::LogGroup", status: "absent" }
        ],
        present: [],
        unknown: [],
        clean: true
      },
      null,
      2
    );
  });

  runsInput.addEventListener("input", renderPrice);
  callsInput.addEventListener("input", renderPrice);
  renderEvidence();
  renderPrice();
})();
