# Mahoraga Android WorkManager bridge

This is a source-only Android bridge. It has **not** been installed, enabled or tested on the Realme device.

## Runtime contract

- WorkManager owns persistent scheduling and rescheduling across ordinary process death and reboot. Android force-stop is different: scheduled work may not resume until the user opens the app again.
- Background scheduling is supported only on Android API 34+ because the exported wake receiver must authenticate the sender UID. Below API 34, the Activity stops existing work and refuses new scheduling; the worker also fails closed. A periodic poll is not treated as a fallback on unsupported releases.
- On supported releases, a periodic queue poll uses the 15-minute WorkManager minimum. Timing is inexact and can be deferred by Android, Doze, quotas and OEM power management; this is not an exact alarm or an always-running daemon.
- When Python reports queued work, a fixed explicit broadcast appends a one-shot request to the serialized WorkManager chain.
- The Android worker calls one fixed Termux script. The Python queue lease, one-task scheduler, checkpoint and completion receipt remain authoritative.
- WorkManager has no charging, battery-not-low or storage-not-low hard constraints. The Android request only declares `NetworkType.NOT_REQUIRED`; the Python Governor performs contextual resource admission.
- The Governor selects a smaller `background_companion` budget when the screen is interactive and Mahoraga/Termux is not foreground, and the `background_idle` policy when screen-off conditions are verified. Unknown state fails closed or receives only the minimum budget. Thermal, battery, RAM and storage policies remain dynamic in Python.
- WorkManager's one-shot retry backoff is 120 seconds, above the Python queue's default 90-second lease. This gives an interrupted process's lease time to expire before retry.

## Termux invocation and process bounds

- The bridge invokes only the fixed executable `$PREFIX/bin/timeout`, with SIGTERM at 30 seconds and a 2-second SIGKILL grace period, wrapping the fixed Python executable and `~/mahoraga/scripts/mahoraga_background_worker.py`.
- The bridge waits up to 45 seconds for the Termux result. It passes Termux-private paths as strings to RUN_COMMAND and never probes Termux's private files using Mahoraga's UID. Missing scripts or executables are reported by Termux; the fixed timeout wrapper still bounds the process.
- A unique UUID worker identity is generated for each Python invocation. A stale process cannot reuse the logical queue-owner identity of a later invocation.
- The APK does not package the Python worker. The Termux checkout and worker file must match the recorded source commit independently.
- Termux RUN_COMMAND results are accepted only when the internal error code is `Activity.RESULT_OK`, the exit code is zero, a valid worker receipt is present, and original stdout/stderr lengths show that the result was not truncated. Limits are 48 KiB stdout, 16 KiB stderr and 64 KiB combined. The Android worker also enforces an allowlisted set of worker states, exact queue component/version and typed non-negative queue counts, plus consistency between queue.pending and the ordered wake acknowledgement.
- Termux is not a network sandbox. The current allowlisted worker capability does not use network tools, but the Termux process itself retains whatever network access Android grants to Termux.

## Explicit Termux prerequisites

The bridge requires:
1. Termux package `com.termux`, version 0.109 or newer for result PendingIntents.
2. The user to grant this app `com.termux.permission.RUN_COMMAND`.
3. The user to enable `allow-external-apps=true` in Termux.
4. The Termux coreutils `timeout` executable at `$PREFIX/bin/timeout`.

The bridge checks the installed Termux package/version, source-aware signer, and RUN_COMMAND permission. It does not inspect Termux's private filesystem; Termux itself resolves the fixed executable and script paths. The `allow-external-apps` property remains a manual Termux prerequisite; a Termux rejection is surfaced as a bridge error. The app does not edit Termux properties, Android settings, battery-optimization settings or permissions. No setup has been performed on a device.

## Android service launch and wake security

- On Android API 26+, the bridge calls `Context.startForegroundService()` to start Termux's `RunCommandService`; older versions use `startService()`.
- Current Termux upstream 0.118.0 declares target SDK 28. Android's Android-12+ cross-app foreground-service background-start restriction applies only when both the caller and service-owning app target API 31+. The Android O background-service launch contract still makes the foreground-service launch API necessary for the Mahoraga caller (target API 36). The bridge checks both installed target SDK values and fails closed if a future Termux version also targets API 31+, pending a revised background-start design.
- The exported wake receiver is required for the Termux process to send an explicit wake broadcast. On Android API 34+, it compares `getSentFromUid()` with the installed Termux package UID. Below API 34, sender identity cannot be authenticated; background scheduling is therefore disabled, existing work is stopped and worker execution is refused. The broadcast is ordered: the receiver returns result code 1 only after WorkManager accepts the one-shot enqueue. The Python adapter requires the exact `Broadcast completed: result=1` acknowledgement; exit code 0 alone is insufficient.
- Before any RUN_COMMAND dispatch, the bridge verifies the installed Termux APK signer against a source-aware allowlist of official release certificates. The Activity also checks the signer before scheduling, and the worker repeats the API-level gate. Unknown, malformed or ambiguous signers fail closed.
- Result PendingIntents use a unique request URI, and the waiter is cleaned up if PendingIntent creation fails or the result wait is interrupted.
- The bridge does not request INTERNET, microphone, camera, location, storage or overlay permissions. WorkManager may merge its standard scheduling/boot permissions.

## Observability

The Bridge Activity queries WorkManager's one-shot and periodic records and displays state, attempt count, worker status, task ID, wake status, error code and receipt validity when present. The view refreshes when the Activity resumes or when the user requests it.

This is WorkManager-side observability only. It does not yet read the Termux SQLite queue directly or provide a notification channel.

## Stop and validation boundary

Stopping cancels future periodic and one-shot work. A Termux process already started is bounded by the 30-second timeout plus 2-second kill grace; it is not synchronously cancelled by WorkManager's stop button.

Gradle build and CI unit tests validate source compatibility and local policy contracts only. They do not prove that Termux accepts RUN_COMMAND on the installed version, that the wake sender UID is reported as expected, that the Realme firmware honors WorkManager promptly, or that Shizuku/rish observations are available. Those require the explicit device validation plan in `docs/operations/REALME_COMPANION_DEVICE_VALIDATION_PLAN_20261122.md`.

No device installation, permission grant, Termux property change or Android power-policy change is performed by this source tree.

### Termux signer allowlist

The source-aware allowlist pins the official Termux release certificate fingerprints from upstream `TermuxConstants.java` at commit `8629e632fcb95da272221be327db653fb24befe9`:
- F-Droid: `228FB2CFE90831C1499EC3CCAF61E96E8E1CE70766B9474672CE427334D41C42`.
- Google Play: `738F0A30A04D3C8A1BE304AF18D0779BCF3EA88FB60808F657A3521861C2EBF9`.
- Termux Devs: `F7A038EB551F1BE8FDF388686B784ABAB4552A5D82DF423E3D8F1B5CBE1C69AE`.

For the documented F-Droid installation, F-Droid is the expected signer channel. A physical Realme check must confirm the installed signer before enabling the Companion. The GitHub APK signing digest is deliberately excluded: Termux documents that GitHub builds use a shared test key that is not an official developer trust anchor. Debug/test certificates are intentionally not trusted.


## Native sensor observation — experimental, one-shot only

The Android app now contains an independent native accelerometer path:

- The sensor inventory check uses Android `SensorManager`; it does not call Termux:API.
- The only implemented modality is the accelerometer (`TYPE_ACCELEROMETER`). No camera, microphone, location, or continuous sensor stream is enabled.
- The user must explicitly tap **Autorizar observações do acelerômetro**. Consent is stored per sensor in app-private `SharedPreferences`, with a grant timestamp. It is not granted on installation or app launch.
- Each capture requires the persisted app consent and an available accelerometer. It registers at `SENSOR_DELAY_NORMAL`, accepts the first valid sample only, unregisters immediately, and fails after a five-second timeout. Capture is foreground-Activity-only and is cancelled on `onPause()` or Activity destruction.
- Background sensor capture is deliberately **not enabled**. Android 9+ blocks background apps from receiving accelerometer events; a future autonomous capture path needs an eligible, user-visible foreground-service design. Android 14+ requires declared foreground-service types, and Android 16 enforces type-specific permissions and quotas. WorkManager by itself is not a sensor-access exemption.
- Android does not require a dangerous runtime permission for ordinary accelerometer sampling at this rate. This platform fact is recorded as `not_required_for_accelerometer`; it is not represented as a permission grant. App-level consent remains mandatory.
- Values must be finite and contain 1–16 dimensions. The envelope records sensor identity, accuracy, monotonic sensor timestamp, wall-clock capture time, consent provenance and epistemic limitations.
- A bounded app-private journal retains at most 50 observations. The user can revoke consent or clear the journal from the Activity. Revocation blocks future captures, cancels an in-progress capture and clears the unsent local queue. It does not delete records already ingested into the core database.
- The **Enviar última amostra ao núcleo Mahoraga** action sends the selected journal record to one fixed Python entry point through the existing Termux RUN_COMMAND bridge. The JSON is passed as a separate process argument (never interpolated into a shell command) and is capped at 8 KiB.
- The Python entry point validates the envelope (three finite axes, each within the broad numeric safety bound of ±1,000,000,000; valid Android accuracy; positive monotonic timestamp), then `PerceptionEngine.ingest_android_sensor_observation` atomically stores the observation and immutable event in the shared `KnowledgeStore`. The numeric bound prevents overflow in statistical adaptation; it is not a calibration or physical interpretation threshold. It also calls the existing episodic experience recorder and updates the provisional statistical sensor baseline.
- Every Android capture has a UUID. The store uses an atomic observation/event/idempotency transaction, so retrying the same capture returns the original IDs instead of duplicating the experience or baseline. Reusing the same UUID with changed event evidence is rejected.
- The Activity can query a bounded list of active Python observation intents through the fixed Termux entry point and exposes only `Accelerometer` intents to the native adapter. The user selects an intent and explicitly taps **Autorizar e executar intenção selecionada**; the app checks its persisted accelerometer consent and current sensor availability, asks the core to authorize the intent, then captures exactly one sample and attaches the intent ID to the envelope. The Android sensor's vendor-specific name is preserved as `device_name`; the canonical Android sensor type name `Accelerometer` is used for intent matching. Listing and authorization are separate bounded CLI operations; neither operation captures data.
- The user can cancel a selected pending or ready intent through a separate confirmation dialog. Cancellation is persisted by the core and performs no sensor capture. The Activity blocks cancellation while that intent's foreground capture or ingestion is active; intents already in the core `sampling` state are not cancelled by this action. An interrupted capture remains governed by the Activity lifecycle and consent gate.
- Native intent capture admission is single-flight and foreground-session-bound. If the Activity pauses while authorization is being checked, the authorization callback is discarded and cannot start a sensor listener after the app resumes; the user must query/select the intent again. A foreground lifecycle epoch prevents an old callback from interfering with a newer authorization request.
- The Python ingestion contract verifies that the linked intent exists, is authorized, has not expired at the sample's capture time, and names the exact same canonical sensor. The immutable sensor event carries the intent ID and the lifecycle is completed against that event. Replaying the same capture is idempotent; a different capture cannot reuse an already completed or in-progress intent.
- The bridge's permission verifier is a host-side assertion that the app checked for an available accelerometer before authorization; it is not cryptographic platform attestation. Consent is rechecked by the Activity immediately before capture and again before transferring the sample.
- The ingestion receipt contains IDs and integration states, not raw sensor values. The native journal remains a bounded staging/retry surface; the canonical durable record is in the Python core. Clearing the local queue does **not** delete an already-ingested observation, event or episode from the core database.
- The native journal now tracks acknowledgements by capture UUID and exposes the oldest unacknowledged sample first. A sample is marked delivered only after the bridge returns a successful receipt whose schema, status and capture UUID match the submitted record. Failed or ambiguous transfers remain pending; retrying is safe because the core ingestion is idempotent. Journal acknowledgements are bounded and pruned when their corresponding records are evicted.
- **Trust boundary:** the Android host's persisted-consent assertion is validated and preserved, but is not cryptographically attested. The Python core records `host_asserted_not_cryptographically_attested`; this must not be presented as independent proof that a trusted UI action occurred. The bridge's RUN_COMMAND permission and fixed entry point constrain the normal app flow, but are not a cryptographic sandbox against a modified local device.
- Native acquisition does not use Termux:API. Transferring the observation into the Python core still requires the existing Termux package, RUN_COMMAND permission and a matching `~/mahoraga` checkout containing `scripts/mahoraga_ingest_android_sensor.py`.
- The integrated path has not been built, installed or exercised on a physical device. Python and Android tests are authored but not executed; device sensor delivery, IPC, SQLite persistence and episodic/baseline behavior still require runtime validation.

No Android sensor permission was added to the manifest. No permission was requested or granted on a device.
