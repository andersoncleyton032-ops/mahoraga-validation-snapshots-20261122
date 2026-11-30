# Validation snapshot manifest — 30/11/2026

Private source repository: `andersoncleyton032-ops/mahoraga-core`
Private source branch: `fix/visual-executor-connectome-347-20261129`
Private source HEAD represented by this validation snapshot: `f81a55e877593018cd37ac09ae50e64d175f00b1`
Private PR: #352 (Draft; stacked on the integrated candidate #347)
Public validation PR: #73
Public validation branch: `snapshot/validation-runner-source-integrity-20261129`

## Scope

This is a curated, validation-only snapshot. It is not a full clone of the private repository and must never be treated as full-core or device validation.

The snapshot now includes exact source/test blobs for these additional integrated subsystems:
- PersistentBackgroundWorkQueue and canonical KnowledgeStore contract.
- AdaptiveLearning evidence receipt/replay and attestation.
- ExecutiveEngine goal projection.
- CognitiveFabric bounded concurrency and graph traversal.
- ResearchOrchestrator cooperative budget/checkpoint contract.
- Existing VisualDocumentLab, ArtifactStore, ValidationRunner, Android Capability Lab, Shizuku Probe and Android Runtime slices.

The full private `physics-tests.yml` is stored at `tests/fixtures/physics-tests.yml` as inert test data. The snapshot does not execute the private full-core CI workflow. The tests read the real workflow in the private checkout and this fixture in the curated snapshot.

## Validation policy

- Run the complete included Python test tree on Python 3.12 and 3.14.
- Run ValidationRunner contract groups and the focused VisualDocumentLab slice.
- Build Android Capability Lab, Shizuku Probe and Android Runtime; verify binary manifest policies and retain JUnit reports.
- Do not infer private full-core completion from this curated repository.
- Do not infer physical Android capability from APK build success.
- Keep the public repository as temporary validation infrastructure only; do not merge it into the private project.

## Explicit exclusions

- Full IntegratedCore end-to-end execution and the four real VisualDocumentLab integration tests.
- The complete private evaluator scripts/data used by the `ci` profile.
- Realme installation, Termux execution, Shizuku authorization, sensor capture, background scheduling or runtime thermal/battery tests.
- Neural visual generation and Blender execution.

## Latest confirmed evidence — run group #463359 (30/11/2026)

The public workflow group completed successfully against snapshot commit `f196462c75a055725f6d65897be6d284857d8f1f`:

- Full included Python test tree: 568 passed on Python 3.12.16 and 568 passed on Python 3.14.10 (run #46335921001).
- Focused ValidationRunner groups and all other included focused tests: successful on Python 3.12.16 and 3.14.10; the included non-runner tests reported 523 passed per runtime.
- Focused visual component slice: 285 passed per runtime. This is the 10-file curated component slice, not the complete 13-file private `visual` profile.
- Android Capability Lab: Gradle build successful; JUnit 24/24 (5 + 16 + 3), no failures/errors/skips; manifest policy passed.
- Shizuku Probe Alpha1: Gradle build successful; JUnit 8/8, no failures/errors/skips; manifest policy passed.
- Android Runtime: 38/38 JVM tests passed; 26 Python contract tests passed; Gradle build successful.
- Exact SHA comparison confirmed that all 11 integrated-subsystem source/test files copied into this snapshot, including the hardened queue implementation and tests, match the current private branch blobs. The public snapshot remains curated and does not include the real IntegratedCore/VisualDocumentLab integration tests.

Links: [Python regression](https://github.com/andersoncleyton032-ops/mahoraga-validation-snapshots-20261122/actions/runs/46335921001), [focused and Capability Lab](https://github.com/andersoncleyton032-ops/mahoraga-validation-snapshots-20261122/actions/runs/46335921030), [Android Runtime](https://github.com/andersoncleyton032-ops/mahoraga-validation-snapshots-20261122/actions/runs/46335921049).

Private branch `fix/visual-executor-connectome-347-20261129` is currently at `9eff95cf806dee4fe38fb906c0b7b55acc99898a`. Private Actions runs #46335889276, #46335889247 and #46335889242 failed before steps (`runner_id=0`, empty steps); no private pytest collection or Android build occurred. The private runner remains blocked.

## Last confirmed evidence before this snapshot expansion

- Python curated snapshot: 411 tests passed on Python 3.12 and 411 on Python 3.14 in the pytest stage of run #46334041879; the overall `ci` profile remained failed because six private evaluator scripts were absent from the curated snapshot.
- Android Capability Lab and Shizuku Probe: Gradle build and manifest policy checks passed in run #46334597392.
- Android Runtime: 38/38 JVM tests passed and Gradle build succeeded in run #46334415997.
- ValidationRunner: all 45 distinct runner contract tests passed in run #46333732788; selected VisualDocumentLab slice executed successfully there.
- New integrated-subsystem tests in this expansion have not yet been executed; the next workflow run must provide the evidence.

## Files added for the integrated-subsystem slice

- `agent/store.py`
- `agent/dharma.py`
- `agent/graph_algorithms.py`
- `agent/adaptive_learning.py`
- `agent/attestation.py`
- `agent/background_work_queue.py`
- `agent/cognitive_fabric.py`
- `agent/executive_engine.py`
- `agent/research_orchestrator.py`
- `tests/test_attestation.py`
- `tests/test_adaptive_consolidation_result_contract.py`
- `tests/test_adaptive_learning_evidence_receipt.py`
- `tests/test_adaptive_learning_receipt_replay_contract.py`
- `tests/test_background_work_queue.py`
- `tests/test_background_capabilities.py`
- `tests/test_background_capability_contract.py`
- `tests/test_cognitive_fabric_concurrency.py`
- `tests/test_executive_goal_projection.py`
- `tests/test_research_orchestrator.py`
- `tests/test_validation_runner.py` (workflow fixture fallback)


## VisualDocumentLab headless path hardening — 30/11/2026

The private branch now resolves relative `--database` paths beneath the explicit `--root` and rejects relative aliases of the canonical KnowledgeStore before opening it. Two regression tests were added to `tests/test_visual_document_lab.py`. The exact source/test blobs are included in this snapshot update and the focused visual slice reruns them.

## ResourceArbiter process-scope hardening — 30/11/2026

The private branch now allows multiple `IntegratedCore` instances in the same Python process to share one reservation pool when they use the same canonical project-root coordination key. Reservations, lock and HMAC secret are shared; distinct scopes remain isolated. Cross-process coordination is explicitly not implemented. The exact `agent/resource_arbiter.py` and `tests/test_resource_arbiter.py` blobs are included in this snapshot update and are exercised by the full included Python regression suite.

## ResourceArbiter test fixture correction — 30/11/2026

The first execution of the newly included `tests/test_resource_arbiter.py` exposed two pre-existing test assumptions: aggregate RAM/runtime tests requested a second task while each session allowed only one concurrent task, so the earlier concurrency gate correctly fired first. The test helper now allows those two aggregate-budget scenarios to explicitly use `max_concurrent_tasks=2`; tests that verify the one-task limit retain the default of 1. The implementation was not weakened. The updated test blob is included in this snapshot rerun.

## Android WorkManager Python wake contract — 30/11/2026

The snapshot now also includes the exact Python `AndroidWorkManagerWakeAdapter`, its contract tests, and the one-shot worker descriptor script. These tests cover fixed explicit broadcast arguments, exact ordered-receiver acknowledgement, delay bounds, command failure, deterministic 15-minute poll identity and per-invocation worker IDs. They do not execute an Android broadcast or prove WorkManager scheduling on a device.

## Latest confirmed evidence — snapshot commit `df22bc4397114cf6a480f6a37b52a603f490e4a6` (30/11/2026)

- Full included Python regression: 643 passed on Python 3.12.16 and 643 passed on Python 3.14.10 (run #46337838977).
- Focused ValidationRunner groups: successful; 598 passed in the other included focused tests and 287 passed in the 10-file visual component slice, per Python 3.12.16 and 3.14.10 (run #46337834856).
- VisualDocumentLab path tests include relative `--database` resolution under explicit `--root` and rejection of a relative alias to the canonical KnowledgeStore. The visual slice passed after these two tests were added.
- ResourceArbiter process-local sharing tests passed in the included Python suite. This validates the in-process pool only; `IntegratedCore` wiring and cross-process coordination are not included/validated by the public mirror.
- Android Capability Lab: BUILD SUCCESSFUL, JUnit 24/24, manifest policy passed. Shizuku Probe: BUILD SUCCESSFUL, JUnit 8/8, manifest policy passed (run #46337834856).
- Android Runtime: BUILD SUCCESSFUL, JUnit 38/38, 26 Python contract tests passed (run #46337838904). The JUnit artifact was downloaded and parsed; seven suites total 38 tests, zero failures/errors/skips.
- Python `AndroidWorkManagerWakeAdapter` and the one-shot worker descriptor contract are present in the snapshot and included in the full regression run. This validates command construction and receipt parsing, not an actual Android broadcast or WorkManager schedule.
- The public snapshot is curated. It excludes the private IntegratedCore end-to-end graph, all five tests in `tests/test_visual_document_lab_integration.py`, the full private evaluator tree, and physical-device execution.
- Private Actions runs #46335889276/#46335889247/#46335889242 still failed before steps (`runner_id=0`, empty steps). Private pytest collection remains UNKNOWN.

Links: [full Python regression](https://github.com/andersoncleyton032-ops/mahoraga-validation-snapshots-20261122/actions/runs/46337838977), [focused visual and Capability Lab](https://github.com/andersoncleyton032-ops/mahoraga-validation-snapshots-20261122/actions/runs/46337834856), [Android Runtime](https://github.com/andersoncleyton032-ops/mahoraga-validation-snapshots-20261122/actions/runs/46337838904).

## KnowledgeStore concurrent initialization test — 30/11/2026

The snapshot now includes `tests/test_store.py` from the current private branch. A new barrier-synchronized 8-thread test concurrently initializes the same SQLite schema and writes eight independent memories, then checks schema migration versions 1–5 and all writes. This is a targeted regression for startup races across KnowledgeStore instances; it does not claim cross-process validation.

## Latest confirmed evidence — complete snapshot after KnowledgeStore concurrency test (30/11/2026)

- Full included Python regression: **676 passed** on Python 3.12.16 and **676 passed** on Python 3.14.10 (run #46339021651). The run was executed after adding `tests/test_store.py` and enabling full-regression runs on `snapshot/**` pushes.
- The JUnit XML from the preceding identical source/test commit #46338914270 was downloaded and inspected: 676 testcases, zero failures/errors/skips. It includes one `test_knowledge_store_concurrent_initialization_is_idempotent`, 73 `test_resource_arbiter` cases, six `test_android_workmanager_wake` cases and 20 `test_visual_document_lab` cases; zero `test_visual_document_lab_integration` cases.
- The concurrent KnowledgeStore test starts eight threads behind a barrier, initializes one shared SQLite schema and writes eight independent memory entries; it asserts migration versions 1–5 and all writes. It passed in the focused suite on Python 3.12/3.14 (run #46338908778, 631 passed plus 287 visual cases per runtime) and in the full regression run (676 per runtime).
- VisualDocumentLab: 287 passed in the 10-file curated slice per runtime. This includes relative database path resolution under explicit `--root` and canonical database alias refusal; it is not the full 13-file private visual profile.
- Android Capability Lab 24/24 JUnit and Shizuku Probe 8/8 JUnit with successful builds and manifest policy passed; Android Runtime 38/38 JUnit plus 26 Python contracts and BUILD SUCCESSFUL (runs #46338138528/#46338138481). JUnit artifacts were downloaded and parsed; zero failures/errors/skips.
- ResourceArbiter same-process shared-pool tests and WorkManager Python wake adapter contracts are included and passed. The former does not establish cross-process coordination; the latter does not establish actual Android broadcasts or WorkManager scheduling.
- Private full-core remains NOT EXECUTED: private Actions still fail before steps (`runner_id=0`, `steps=[]`). Private collection count remains UNKNOWN; five VisualDocumentLab/IntegratedCore integration tests and all real-device validation remain excluded.

Links: [full Python regression](https://github.com/andersoncleyton032-ops/mahoraga-validation-snapshots-20261122/actions/runs/46339021651), [focused visual and Android Capability Lab](https://github.com/andersoncleyton032-ops/mahoraga-validation-snapshots-20261122/actions/runs/46338908778), [Android Runtime](https://github.com/andersoncleyton032-ops/mahoraga-validation-snapshots-20261122/actions/runs/46338138481).

## ModelRuntime Android provider deadline receipt — 30/11/2026

The snapshot now includes `agent/model_runtime.py` and `tests/test_model_runtime.py` from the private branch. A completed Android provider result must explicitly carry `deadline_met=true` or `deadline_met=false`; missing or malformed deadline evidence is rejected without acknowledging the terminal record. The new parameterized regression covers absent and unknown deadline receipts. This is a Python contract test only; no Android ContentProvider implementation or physical device execution is claimed.

## ModelRuntime contract scope correction — 30/11/2026

The first attempt to mirror the entire private `tests/test_model_runtime.py` suite failed because 14 tests depended on private fixtures/integration modules intentionally absent from this curated snapshot. That run is explicitly a failed snapshot experiment, not a private-code regression. The oversized test file has been removed from the public snapshot and replaced with `tests/test_android_model_runtime_deadline_contract.py`, a focused contract test that exercises only the Python Android provider adapter and its required deadline receipt. The full private test file remains in the private branch. No failing test was suppressed; the snapshot scope was corrected to avoid claiming a full ModelRuntime suite without its dependencies.

## Android request-ID cancellation contract tests — 30/11/2026

The isolated ModelRuntime contract file now also covers exact request-ID cancellation, terminal cancelled-result ACK, bounded post-timeout polling, no ACK on cancellation transport failure or still-pending results, and per-poll IPC timeout capped to remaining terminal budget. The Python client code is present in `agent/model_runtime.py`; Kotlin provider implementation remains in separate stacked Draft PRs #190/#192 and is not integrated into this candidate. These are Python fake-provider contract tests, not device/ContentProvider integration tests.

## Request-cancellation test fixture correction — 30/11/2026

The first run of the expanded cancellation contract had two test-only failures: one compared the ACK request ID to the entire serialized infer payload, and one patched the process-global `time` module, allowing pytest's own clock reads to consume the fake iterator. The assertions now compare the explicit request ID, and the tests replace only `agent.model_runtime.time` with a local fake clock. The implementation was not weakened. The rerun will re-execute the same 684-test included suite.

## Fake clock stabilization — 30/11/2026

The remaining timeout-test failure was caused by the fake monotonic iterator exhausting during terminal polling. The test now returns a stable expired timestamp after its scripted sequence; it does not patch the process-global clock and cannot affect pytest timing. The production timeout logic is unchanged.

## Explicit validation boundary

The historical 86-test inventory is obsolete and must not be reported as the current collection count. The 568 count is the actual executed count for this curated snapshot only. The full private collection count remains UNKNOWN. The complete private visual profile (13 files), five current tests in `tests/test_visual_document_lab_integration.py`, full-core evaluators and Realme/device validation were not run here.
