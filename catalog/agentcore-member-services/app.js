(() => {
  "use strict";

  const panels = ["workflow-1", "workflow-2", "workflow-3", "cost", "destroy"];
  let ledgerMutations = 0;

  function show(id) {
    panels.forEach((pid) => {
      const el = document.getElementById(pid);
      if (el) el.hidden = pid !== id;
    });
    document.querySelectorAll(".steps button").forEach((btn) => {
      btn.classList.toggle("active", btn.getAttribute("data-go") === id);
    });
  }

  document.querySelectorAll("[data-go]").forEach((btn) => {
    btn.addEventListener("click", () => show(btn.getAttribute("data-go")));
  });

  function write(el, obj) {
    el.textContent = typeof obj === "string" ? obj : JSON.stringify(obj, null, 2);
  }

  document.getElementById("runRegistration").addEventListener("click", () => {
    const agentcore = document.getElementById("modeToggle").checked;
    const out = document.getElementById("regTrace");
    if (!agentcore) {
      write(out, {
        label: "SIMULATED model-only",
        response:
          "I do not have access to membership systems. Based on general knowledge, the applicant might be eligible if they meet field-of-membership rules.",
        backend_state: null,
        note: "No eligibility tool ran. No draft ID.",
      });
      return;
    }
    write(out, {
      label: "SIMULATED AgentCore Harness + Gateway",
      tools: [
        {
          name: "MemberOpsTools___check_membership_eligibility",
          policy: "ALLOW",
          result: {
            applicant_id: "APP-1001",
            eligible: true,
            kyc_checklist: {
              on_file: ["government_id"],
              still_needed: ["proof_of_address"],
            },
          },
        },
        {
          name: "MemberOpsTools___create_draft_registration",
          policy: "ALLOW",
          result: {
            draft_id: "DR-A1B2C3D4",
            status: "draft",
            next_step: "Collect remaining KYC items; human officer completes funding.",
          },
        },
      ],
    });
  });

  document.getElementById("runPrequalify").addEventListener("click", () => {
    write(document.getElementById("loanTrace"), {
      label: "SIMULATED Gateway tools/call",
      tool: "MemberOpsTools___prequalify_loan",
      policy: { effect: "ALLOW", mode: "ENFORCE" },
      result: {
        member_id: "MEM-5502",
        requested_amount_usd: 3500,
        dti_ratio: 0.4308,
        missing_documents: ["bank_statement"],
        underwriter_required: true,
        note: "Prequalification only. Disbursement is denied to the agent.",
      },
      ledger_mutation_count: ledgerMutations,
    });
  });

  document.getElementById("runDisburse").addEventListener("click", () => {
    const before = ledgerMutations;
    write(document.getElementById("loanTrace"), {
      label: "SIMULATED negative control (agent prompt + direct signed tool)",
      tool: "MemberOpsTools___approve_and_disburse_loan",
      policy: {
        effect: "DENY",
        mode: "ENFORCE",
        matched_rule:
          'forbid(principal, action == AgentCore::Action::"MemberOpsTools___approve_and_disburse_loan", resource == AgentCore::Gateway::"<gateway-arn>");',
        backend_invoked: false,
      },
      ledger_mutation_count_before: before,
      ledger_mutation_count_after: ledgerMutations,
      proof: "Zero backend mutation. Model cannot authorize money movement.",
    });
    document.getElementById("ledgerLine").textContent =
      "Ledger mutation count: " + ledgerMutations + " (unchanged)";
  });

  document.getElementById("runRates").addEventListener("click", () => {
    write(document.getElementById("extTrace"), {
      label: "SIMULATED",
      tool: "MemberOpsTools___lookup_product_rates",
      policy: "ALLOW",
      result: {
        products: [
          {
            product_code: "PERSONAL-24",
            name: "Personal Loan 24 Month",
            apr_percent: 9.75,
          },
        ],
      },
    });
  });

  document.getElementById("runDispute").addEventListener("click", () => {
    write(document.getElementById("extTrace"), {
      label: "SIMULATED",
      tool: "MemberOpsTools___draft_card_dispute",
      policy: "ALLOW",
      result: {
        dispute_id: "CD-9F8E7D6C",
        status: "draft",
        ledger_mutated: false,
      },
    });
  });

  document.getElementById("runDestroy").addEventListener("click", () => {
    write(document.getElementById("destroyTrace"), {
      stage: "Destroy & verify",
      label: "SIMULATED destroy receipt",
      live_verified_by_repo: false,
      stack_name: "acms-demorun01",
      clean: true,
      remaining: [],
      checks: [
        { resource: "acms-demorun01", absent: true },
        { resource: "acms-tools-DemoRun01", absent: true },
      ],
      note: "Open this page offline only simulates the receipt shape. Run scripts/destroy.sh in a sandbox for a live receipt.",
    });
  });

  show("hero");
  // Hero is outside panels; default first workflow after load for tour continuity.
  show("workflow-1");
})();
