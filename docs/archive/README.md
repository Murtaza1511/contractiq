# Historical documentation

This index keeps the engineering history reachable without putting every phase diary on the primary documentation path.

Phase S6 did not move these files. Current reports still link to the existing `docs/` paths. A later archive move should rewrite those links first.

Current documentation starts at [../README.md](../README.md).

## Phase 1 design notes

These files describe the original design. Where they disagree with the README or a later research report, the later document wins.

- [../PRD.md](../PRD.md)
- [../SYSTEM_ARCHITECTURE.md](../SYSTEM_ARCHITECTURE.md)
- [../TECH_STACK.md](../TECH_STACK.md)
- [../EXPERIMENT_PLAN.md](../EXPERIMENT_PLAN.md)

## Older demo and screenshot notes

The current local demo is the showcase workspace on port 8765, using `demo/fixtures/lumen_harbor_services_agreement.pdf`.

- [../DEMO_PRESENTATION_SCRIPT.md](../DEMO_PRESENTATION_SCRIPT.md)
- [../DEMO_SCREENSHOT_PLAN.md](../DEMO_SCREENSHOT_PLAN.md)
- [../PHASE_17_0_DEMO_PREFLIGHT.md](../PHASE_17_0_DEMO_PREFLIGHT.md)
- [../PHASE_17_0_DEMO_SCRIPT.md](../PHASE_17_0_DEMO_SCRIPT.md)
- [../PHASE_17_0_SCREENSHOT_PLAN.md](../PHASE_17_0_SCREENSHOT_PLAN.md)
- [../VISUAL_ASSET_CHECKLIST.md](../VISUAL_ASSET_CHECKLIST.md)
- [../SHOWCASE_PROJECT_AUDIT.md](../SHOWCASE_PROJECT_AUDIT.md)
- [../SHOWCASE_DEMO_PLAN.md](../SHOWCASE_DEMO_PLAN.md)

## Research studies retained as history and evidence

These reports remain part of the research record. They are listed here so a reader can find the detailed study behind a later conclusion.

- [../PHASE_14_5_EVIDENCE_VERIFICATION_STUDY.md](../PHASE_14_5_EVIDENCE_VERIFICATION_STUDY.md)
- [../PHASE_14_6_PARSER_RECOVERY_STUDY.md](../PHASE_14_6_PARSER_RECOVERY_STUDY.md)
- [../PHASE_14_7_GLYPH_RECOVERY_PROPOSAL.md](../PHASE_14_7_GLYPH_RECOVERY_PROPOSAL.md)
- [../PHASE_14_8_GLYPH_RECOVERY_REGRESSION_GATE.md](../PHASE_14_8_GLYPH_RECOVERY_REGRESSION_GATE.md)
- [../PHASE_14_9_GLYPH_RECOVERY_SEMANTICS.md](../PHASE_14_9_GLYPH_RECOVERY_SEMANTICS.md)
- [../PHASE_15_0_SHADOW_IMPLEMENTATION.md](../PHASE_15_0_SHADOW_IMPLEMENTATION.md)
- [../PHASE_15_1_GLYPH_RECOVERY_SHADOW_STUDY.md](../PHASE_15_1_GLYPH_RECOVERY_SHADOW_STUDY.md)
- [../PHASE_15_2_RESEARCH_CLOSURE.md](../PHASE_15_2_RESEARCH_CLOSURE.md)
- [../PHASE_16_0_SEMANTIC_SUPPORT_STUDY.md](../PHASE_16_0_SEMANTIC_SUPPORT_STUDY.md)

## Phase diaries

Implementation, validation, security, and release logs:

- Phase 7: `PHASE_7_AUDIT.md`, `PHASE_7_IMPLEMENTATION.md`
- Phase 8: `PHASE_8_ARCHITECTURE.md`, `PHASE_8_IMPLEMENTATION.md`, `PHASE_8_5_PREFLIGHT.md`, `PHASE_8_5_LIVE_VALIDATION.md`, `PHASE_8_5_RECOVERY_DRILLS.md`
- Phase 9: `PHASE_9_SECURITY_AUDIT.md`
- Phase 10–11: container and staging validation reports
- Phase 12: license, integrity, and first-commit diaries, plus [../FIRST_COMMIT_MANIFEST.md](../FIRST_COMMIT_MANIFEST.md)
- Phase 14.1, 14.2, 14.4: earlier release and demo execution notes
- Phase 16.1–16.7: provider interruption, budget, recovery, and monitoring notes
- Phase 17.0: earlier portfolio demo notes
- Phase 17.2–17.11: CI, identity, PostgreSQL, storage, encryption, readiness, and paused AWS design

The full set is the `docs/PHASE_*.md` files. Do not treat a phase diary as the current setup guide.

## Paused infrastructure

Terraform remains in `infrastructure/terraform/`. Phase 17.11 notes remain in `docs/PHASE_17_11_*.md`. AWS deployment is paused. Those files are design evidence, not a deployment claim.
