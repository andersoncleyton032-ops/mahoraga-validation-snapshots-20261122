# Validation snapshot manifest — 30/11/2026

Private source repository: `andersoncleyton032-ops/mahoraga-core`
Private source branch: `fix/visual-executor-connectome-347-20261129`
Private source HEAD at snapshot creation: `7f839ea71f2f42663fd2eff3f37a956cbb1e3abd`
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
