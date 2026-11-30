package com.mahoraga.runtime;

import android.app.Activity;
import android.app.AlertDialog;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.os.Bundle;
import android.view.ViewGroup;
import android.widget.ArrayAdapter;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.Spinner;
import android.widget.ScrollView;
import android.widget.TextView;

import androidx.work.WorkInfo;
import androidx.work.WorkManager;

import java.util.ArrayList;
import java.util.HashSet;
import java.util.Set;

public final class MainActivity extends Activity {
    private TextView status;
    private TextView oneShotStatus;
    private TextView pollStatus;
    private TextView sensorStatus;
    private TextView intentStatus;
    private AndroidSensorAdapter sensorAdapter;
    private Spinner intentSpinner;
    private ArrayAdapter<String> intentSpinnerAdapter;
    private final ArrayList<String> observationIntentIds = new ArrayList<>();
    private final Set<String> locallyCancelledIntentIds = new HashSet<>();
    private String activeNativeCaptureIntentId;
    private String pendingIntentAuthorizationId;
    private boolean activityResumed;
    private long foregroundEpoch;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        sensorAdapter = new AndroidSensorAdapter(this);

        LinearLayout layout = new LinearLayout(this);
        layout.setOrientation(LinearLayout.VERTICAL);
        int padding = (int) (20 * getResources().getDisplayMetrics().density);
        layout.setPadding(padding, padding, padding, padding);

        TextView explanation = new TextView(this);
        explanation.setText(
                "Mahoraga Android Bridge\n\n"
                + "Agenda invocações curtas pelo WorkManager. Cada invocação "
                + "pede ao Termux uma única tarefa local e checkpointable.\n\n"
                + "A admissão é adaptativa: carregamento é opcional, 2 GiB de RAM/armazenamento "
                + "são preferenciais e limites críticos são avaliados pelo Governor. "
                + "O Android pode adiar execuções. Sem permissão INTERNET, microfone ou localização.\n\n"
                + "Requisitos configurados manualmente: Termux >= 0.109, permissão "
                + "RUN_COMMAND concedida a este app e allow-external-apps=true no Termux. "
                + "Este app não altera essas configurações.\n\n"
                + "O acelerômetro possui um caminho nativo experimental separado: exige "
                + "consentimento explícito no app, captura uma única amostra e não inicia streaming. "
                + "Câmera, microfone e localização permanecem desativados."
        );
        layout.addView(explanation, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT
        ));

        status = new TextView(this);
        status.setText("\nEstado: desativado.");
        layout.addView(status);

        TextView prerequisites = new TextView(this);
        prerequisites.setText("Requisitos manuais do Termux:\n- Termux 0.109 ou superior\n- Permissão RUN_COMMAND concedida ao Bridge\n- allow-external-apps=true em termux.properties\n- $PREFIX/bin/timeout disponível\nO Bridge não altera essas configurações.");
        layout.addView(prerequisites);

        oneShotStatus = new TextView(this);
        oneShotStatus.setText("Execução única: ainda sem leitura.");
        layout.addView(oneShotStatus);

        pollStatus = new TextView(this);
        pollStatus.setText("Polling periódico: ainda sem leitura.");
        layout.addView(pollStatus);

        Button refresh = new Button(this);
        refresh.setText("Atualizar estado das execuções");
        refresh.setOnClickListener(view -> refreshWorkStatus());
        layout.addView(refresh);

        Button start = new Button(this);
        start.setText("Ativar ciclo em segundo plano");
        start.setOnClickListener(view -> startCycle());
        layout.addView(start);

        Button stop = new Button(this);
        stop.setText("Parar novas execuções");
        stop.setOnClickListener(view -> stopCycle());
        layout.addView(stop);

        TextView sensorHeading = new TextView(this);
        sensorHeading.setText("\nPercepção nativa — acelerômetro");
        layout.addView(sensorHeading);

        sensorStatus = new TextView(this);
        refreshSensorStatus();
        layout.addView(sensorStatus);

        Button grantSensorConsent = new Button(this);
        grantSensorConsent.setText("Autorizar observações do acelerômetro");
        grantSensorConsent.setOnClickListener(view -> {
            boolean saved = sensorAdapter.grantAccelerometerConsent();
            if (saved) refreshSensorStatus();
            else sensorStatus.setText("Não foi possível persistir o consentimento.");
        });
        layout.addView(grantSensorConsent);

        Button captureSensor = new Button(this);
        captureSensor.setText("Capturar uma amostra");
        captureSensor.setOnClickListener(view -> {
            sensorStatus.setText("Captura pontual em andamento...");
            sensorAdapter.captureAccelerometerOnce(new AndroidSensorAdapter.CaptureCallback() {
                @Override
                public void onCaptured(org.json.JSONObject observation, int retainedRecordCount) {
                    sensorStatus.setText(formatSensorObservation(observation, retainedRecordCount));
                }

                @Override
                public void onFailure(String errorCode) {
                    sensorStatus.setText("Captura bloqueada ou indisponível: " + errorCode);
                }
            });
        });
        layout.addView(captureSensor);

        Button revokeSensorConsent = new Button(this);
        revokeSensorConsent.setText("Revogar consentimento do acelerômetro");
        revokeSensorConsent.setOnClickListener(view -> {
            boolean revoked = sensorAdapter.revokeAccelerometerConsent();
            if (!revoked) {
                sensorStatus.setText("Não foi possível revogar o consentimento.");
                return;
            }
            boolean cleared = SensorObservationJournal.clear(this);
            refreshSensorStatus();
            sensorStatus.setText(cleared
                    ? "Consentimento revogado; captura bloqueada e fila pendente apagada. Dados já integrados ao núcleo não são removidos."
                    : "Consentimento revogado e captura bloqueada, mas a fila local não pôde ser apagada.");
        });
        layout.addView(revokeSensorConsent);

        Button clearSensorJournal = new Button(this);
        clearSensorJournal.setText("Apagar fila local (não apaga a memória do núcleo)");
        clearSensorJournal.setOnClickListener(view -> {
            boolean cleared = SensorObservationJournal.clear(this);
            refreshSensorStatus();
            if (!cleared) sensorStatus.setText("Não foi possível apagar o histórico sensorial.");
        });
        layout.addView(clearSensorJournal);

        Button ingestSensor = new Button(this);
        ingestSensor.setText("Enviar próxima amostra pendente ao núcleo");
        ingestSensor.setOnClickListener(view -> {
            if (!sensorAdapter.hasAccelerometerConsent()) {
                sensorStatus.setText("Consentimento revogado ou ausente; envio ao núcleo bloqueado.");
                return;
            }
            final String observationJson;
            try {
                org.json.JSONObject pending = SensorObservationJournal.nextPending(this);
                if (pending == null) {
                    sensorStatus.setText("Não há amostras pendentes na fila local.");
                    return;
                }
                observationJson = pending.toString();
            } catch (org.json.JSONException failure) {
                sensorStatus.setText("Histórico sensorial inválido; integração bloqueada.");
                return;
            }
            String expectedCaptureId = pendingCaptureId(observationJson);
            sensorStatus.setText("Integrando a amostra pendente mais antiga ao núcleo Python...");
            Thread ingestionThread = new Thread(() -> {
                TermuxBridge.ExecutionResult result =
                        TermuxBridge.ingestAndroidSensorObservation(
                                getApplicationContext(),
                                observationJson
                        );
                boolean acknowledged = result.success
                        && acknowledgeJournalRecord(result.stdout, expectedCaptureId);
                runOnUiThread(() -> {
                    if (isFinishing() || isDestroyed()) return;
                    if (!result.success) {
                        if (result.stdout != null && !result.stdout.trim().isEmpty()) {
                            sensorStatus.setText(formatSensorIngestionReceipt(result.stdout)
                                    + "\nAmostra preservada na fila para nova tentativa.");
                        } else {
                            sensorStatus.setText(
                                    "Integração não concluída; amostra preservada na fila: "
                                    + (result.errorCode == null ? "unknown_error" : result.errorCode)
                            );
                        }
                        refreshSensorStatus();
                        return;
                    }
                    sensorStatus.setText(acknowledged
                            ? formatSensorIngestionReceipt(result.stdout)
                                    + "\nConfirmação local registrada; a próxima amostra pendente está disponível."
                            : "O núcleo pode ter recebido a amostra, mas a confirmação local não foi gravada. A repetição é segura por idempotência.");
                    refreshSensorStatus();
                });
            }, "mahoraga-android-sensor-ingestion");
            ingestionThread.start();
        });
        layout.addView(ingestSensor);

        TextView intentHeading = new TextView(this);
        intentHeading.setText("\nPercepção orientada por intenção");
        layout.addView(intentHeading);

        intentStatus = new TextView(this);
        intentStatus.setText("Intenções perceptivas: ainda não consultadas.");
        layout.addView(intentStatus);

        intentSpinner = new Spinner(this);
        intentSpinnerAdapter = new ArrayAdapter<>(
                this,
                android.R.layout.simple_spinner_item,
                new ArrayList<>()
        );
        intentSpinnerAdapter.setDropDownViewResource(
                android.R.layout.simple_spinner_dropdown_item
        );
        intentSpinner.setAdapter(intentSpinnerAdapter);
        layout.addView(intentSpinner);

        Button refreshIntents = new Button(this);
        refreshIntents.setText("Consultar intenções perceptivas pendentes");
        refreshIntents.setOnClickListener(view -> refreshObservationIntents());
        layout.addView(refreshIntents);

        Button captureIntent = new Button(this);
        captureIntent.setText("Autorizar e executar intenção selecionada");
        captureIntent.setOnClickListener(view -> captureSelectedObservationIntent());
        layout.addView(captureIntent);

        Button cancelIntent = new Button(this);
        cancelIntent.setText("Cancelar intenção selecionada");
        cancelIntent.setOnClickListener(view -> confirmCancelSelectedObservationIntent());
        layout.addView(cancelIntent);

        ScrollView scrollView = new ScrollView(this);
        scrollView.addView(layout);
        setContentView(scrollView);
        if (!WorkPolicy.supportsAuthenticatedWake(Build.VERSION.SDK_INT)) {
            WorkScheduler.stop(this);
            status.setText(
                    "\nAgendamento desativado: autenticação do emissor exige Android 14/API 34 ou superior."
            );
        } else if (WorkScheduler.isEnabled(this)) {
            TermuxSignerPolicy.Verification signer =
                    TermuxBridge.verifyInstalledSigner(this);
            if (!signer.trusted) {
                WorkScheduler.stop(this);
                status.setText(
                        "\nAgendamento desativado: assinatura do Termux não reconhecida ("
                        + signer.reason + ")."
                );
            } else {
                status.setText(
                        "\nEstado: agendamento habilitado. Termux verificado: "
                        + signer.source + "."
                );
            }
        }
        refreshWorkStatus();
    }

    private void refreshObservationIntents() {
        intentStatus.setText("Consultando intenções locais no núcleo Python...");
        Thread thread = new Thread(() -> {
            TermuxBridge.ExecutionResult result =
                    TermuxBridge.listNativeObservationIntents(getApplicationContext());
            runOnUiThread(() -> {
                if (isFinishing() || isDestroyed()) return;
                if (!result.success) {
                    intentStatus.setText("Não foi possível consultar intenções: "
                            + (result.errorCode == null ? "unknown_error" : result.errorCode));
                    return;
                }
                org.json.JSONObject payload = parseSensorBridgePayload(result.stdout);
                org.json.JSONArray intents = payload == null
                        ? null : payload.optJSONArray("intents");
                if (payload == null || !"available".equals(payload.optString("status"))
                        || intents == null) {
                    intentStatus.setText("Resposta de intenções inválida; nenhuma captura foi iniciada.");
                    return;
                }
                observationIntentIds.clear();
                intentSpinnerAdapter.clear();
                for (int index = 0; index < intents.length(); index++) {
                    org.json.JSONObject item = intents.optJSONObject(index);
                    if (item == null) continue;
                    String intentId = item.optString("intent_id", "");
                    String sensorName = item.optString("sensor_name", "");
                    String question = item.optString("question", "");
                    String state = item.optString("status", "");
                    if (!intentId.matches("[0-9a-f]{32}")
                            || !"Accelerometer".equalsIgnoreCase(sensorName)
                            || !("ready".equals(state) || "awaiting_authorization".equals(state))) {
                        continue;
                    }
                    observationIntentIds.add(intentId);
                    intentSpinnerAdapter.add(sensorName + " | " + question + " | " + state);
                }
                intentSpinnerAdapter.notifyDataSetChanged();
                intentStatus.setText(
                        "Intenções ativas compatíveis com o acelerômetro: "
                        + observationIntentIds.size()
                        + ". A captura só começa após autorização explícita neste app."
                );
            });
        }, "mahoraga-observation-intent-list");
        thread.start();
    }

    private void captureSelectedObservationIntent() {
        if (!SensorCapturePolicy.mayStartIntentCapture(
                activityResumed,
                pendingIntentAuthorizationId != null,
                activeNativeCaptureIntentId != null
        )) {
            intentStatus.setText(!activityResumed
                    ? "Abra o app em primeiro plano para iniciar uma captura."
                    : "Já existe uma autorização, captura ou integração em andamento.");
            return;
        }
        if (!sensorAdapter.hasAccelerometerConsent()) {
            intentStatus.setText("Consentimento explícito do acelerômetro ausente ou revogado.");
            return;
        }
        if (!sensorAdapter.isAccelerometerAvailable()) {
            intentStatus.setText("Acelerômetro nativo indisponível; nenhuma intenção foi executada.");
            return;
        }
        int selected = intentSpinner == null ? -1 : intentSpinner.getSelectedItemPosition();
        if (selected < 0 || selected >= observationIntentIds.size()) {
            intentStatus.setText("Selecione uma intenção ativa compatível com o acelerômetro.");
            return;
        }
        String intentId = observationIntentIds.get(selected);
        intentStatus.setText("Revalidando consentimento e autorização da intenção...");
        pendingIntentAuthorizationId = intentId;
        final long authorizationEpoch = foregroundEpoch;
        Thread thread = new Thread(() -> {
            TermuxBridge.ExecutionResult authorization;
            try {
                authorization = TermuxBridge.authorizeNativeObservationIntent(
                        getApplicationContext(),
                        intentId
                );
            } catch (RuntimeException failure) {
                authorization = TermuxBridge.ExecutionResult.failure(
                        "native_intent_authorization_exception",
                        false
                );
            }
            final TermuxBridge.ExecutionResult authorizationResult = authorization;
            org.json.JSONObject authorizationReceipt =
                    parseSensorBridgePayload(authorization.stdout);
            if (!authorization.success || authorizationReceipt == null
                    || !authorizationReceipt.optBoolean("ready", false)
                    || !intentId.equals(authorizationReceipt.optString("intent_id"))) {
                runOnUiThread(() -> {
                    if (!intentId.equals(pendingIntentAuthorizationId)
                            || authorizationEpoch != foregroundEpoch
                            || !activityResumed) return;
                    pendingIntentAuthorizationId = null;
                    intentStatus.setText(
                            "A intenção não foi autorizada: "
                            + (authorizationReceipt == null
                            ? (authorizationResult.errorCode == null ? "invalid_receipt" : authorizationResult.errorCode)
                            : authorizationReceipt.optString("status", "authorization_failed"))
                    );
                });
                return;
            }
            runOnUiThread(() -> {
                if (isFinishing() || isDestroyed()
                        || !intentId.equals(pendingIntentAuthorizationId)
                        || !SensorCapturePolicy.isSameForegroundSession(
                                activityResumed,
                                authorizationEpoch,
                                foregroundEpoch
                        )) return;
                pendingIntentAuthorizationId = null;
                if (locallyCancelledIntentIds.contains(intentId)) {
                    intentStatus.setText("A intenção foi cancelada antes do início da captura.");
                    return;
                }
                if (!sensorAdapter.hasAccelerometerConsent()
                        || !sensorAdapter.isAccelerometerAvailable()) {
                    intentStatus.setText("Consentimento ou sensor deixou de estar disponível; captura bloqueada.");
                    return;
                }
                intentStatus.setText("Intenção autorizada. Capturando uma única amostra...");
                activeNativeCaptureIntentId = intentId;
                sensorAdapter.captureAccelerometerOnce(
                        new AndroidSensorAdapter.CaptureCallback() {
                            @Override
                            public void onCaptured(
                                    org.json.JSONObject observation,
                                    int retainedRecordCount
                            ) {
                                intentStatus.setText(
                                        "Amostra capturada; enviando ao núcleo Mahoraga..."
                                );
                                Thread ingestion = new Thread(() -> {
                                    if (!sensorAdapter.hasAccelerometerConsent()) {
                                        runOnUiThread(() -> {
                                            activeNativeCaptureIntentId = null;
                                            intentStatus.setText(
                                                    "Consentimento revogado antes da integração; amostra mantida apenas na fila local."
                                            );
                                        });
                                        return;
                                    }
                                    TermuxBridge.ExecutionResult receipt;
                                    try {
                                        receipt = TermuxBridge.ingestAndroidSensorObservation(
                                                getApplicationContext(),
                                                observation.toString()
                                        );
                                    } catch (RuntimeException failure) {
                                        receipt = TermuxBridge.ExecutionResult.failure(
                                                "native_intent_ingestion_exception",
                                                false
                                        );
                                    }
                                    final TermuxBridge.ExecutionResult ingestionResult = receipt;
                                    boolean acknowledged = receipt.success
                                            && acknowledgeJournalRecord(
                                                    receipt.stdout,
                                                    observation.optString("capture_id", "")
                                            );
                                    runOnUiThread(() -> {
                                        activeNativeCaptureIntentId = null;
                                        if (isFinishing() || isDestroyed()) return;
                                        intentStatus.setText(ingestionResult.success
                                                ? (acknowledged
                                                ? formatSensorIngestionReceipt(ingestionResult.stdout)
                                                : "Núcleo recebeu ou reconheceu a amostra, mas a confirmação local falhou; repetição idempotente preservada.")
                                                : "Integração da intenção pendente; amostra preservada na fila: "
                                                + (ingestionResult.errorCode == null ? "unknown_error" : ingestionResult.errorCode));
                                        refreshSensorStatus();
                                    });
                                }, "mahoraga-native-intent-ingestion");
                                ingestion.start();
                            }

                            @Override
                            public void onFailure(String errorCode) {
                                activeNativeCaptureIntentId = null;
                                intentStatus.setText("Captura da intenção falhou: " + errorCode);
                            }
                        },
                        intentId
                );
            });
        }, "mahoraga-observation-intent-authorization");
        thread.start();
    }

    private void confirmCancelSelectedObservationIntent() {
        int selected = intentSpinner == null ? -1 : intentSpinner.getSelectedItemPosition();
        if (selected < 0 || selected >= observationIntentIds.size()) {
            intentStatus.setText("Selecione uma intenção ativa antes de cancelar.");
            return;
        }
        String intentId = observationIntentIds.get(selected);
        if (intentId.equals(activeNativeCaptureIntentId)
                || intentId.equals(pendingIntentAuthorizationId)) {
            intentStatus.setText("A autorização, captura ou integração desta intenção está em andamento; aguarde antes de cancelar.");
            return;
        }
        new AlertDialog.Builder(this)
                .setTitle("Cancelar intenção perceptiva?")
                .setMessage("A intenção deixará de solicitar esta observação. Nenhuma amostra será capturada por esta ação.")
                .setNegativeButton("Manter", null)
                .setPositiveButton("Cancelar intenção", (dialog, which) -> {
                    intentStatus.setText("Cancelando intenção no núcleo...");
                    Thread thread = new Thread(() -> {
                        TermuxBridge.ExecutionResult result =
                                TermuxBridge.cancelNativeObservationIntent(
                                        getApplicationContext(),
                                        intentId
                                );
                        org.json.JSONObject receipt = parseSensorBridgePayload(result.stdout);
                        runOnUiThread(() -> {
                            if (isFinishing() || isDestroyed()) return;
                            if (!result.success || receipt == null
                                    || !receipt.optBoolean("cancelled", false)
                                    || !intentId.equals(receipt.optString("intent_id"))) {
                                intentStatus.setText("A intenção não foi cancelada: "
                                        + (receipt == null
                                        ? (result.errorCode == null ? "invalid_receipt" : result.errorCode)
                                        : receipt.optString("status", "cancellation_rejected")));
                                return;
                            }
                            locallyCancelledIntentIds.add(intentId);
                            intentStatus.setText("Intenção cancelada. Nenhuma captura foi executada.");
                            refreshObservationIntents();
                        });
                    }, "mahoraga-observation-intent-cancellation");
                    thread.start();
                })
                .show();
    }

    private static org.json.JSONObject parseSensorBridgePayload(String stdout) {
        if (stdout == null) return null;
        String prefix = "MAHORAGA_ANDROID_SENSOR_INGESTION:";
        for (String line : stdout.split("\\r?\\n")) {
            int marker = line.indexOf(prefix);
            if (marker < 0) continue;
            try {
                return new org.json.JSONObject(line.substring(marker + prefix.length()).trim());
            } catch (org.json.JSONException malformed) {
                return null;
            }
        }
        return null;
    }

    private boolean acknowledgeJournalRecord(String stdout, String expectedCaptureId) {
        if (expectedCaptureId == null || expectedCaptureId.isEmpty()) return false;
        org.json.JSONObject receipt = parseSensorBridgePayload(stdout);
        if (receipt == null || !SensorJournalPolicy.isAcknowledgementValid(
                receipt.optString("schema"),
                receipt.optString("status"),
                expectedCaptureId,
                receipt.optString("capture_id")
        )) {
            return false;
        }
        try {
            return SensorObservationJournal.markIngested(
                    getApplicationContext(),
                    expectedCaptureId
            );
        } catch (org.json.JSONException failure) {
            return false;
        }
    }

    private static String pendingCaptureId(String observationJson) {
        try {
            return new org.json.JSONObject(observationJson).optString("capture_id", "");
        } catch (org.json.JSONException malformed) {
            return "";
        }
    }

    private void refreshSensorStatus() {
        if (sensorStatus == null || sensorAdapter == null) return;
        boolean available = sensorAdapter.isAccelerometerAvailable();
        boolean consent = sensorAdapter.hasAccelerometerConsent();
        try {
            int records = SensorObservationJournal.count(this);
            int sensorCount = sensorAdapter.inventory().length();
            sensorStatus.setText(
                    "Sensores Android inventariados: " + sensorCount
                    + "\nAcelerômetro disponível: " + available
                    + "\nConsentimento do app: " + (consent ? "concedido" : "não concedido")
                    + "\nPermissão Android perigosa: não exigida para este sensor"
                    + "\nRegistros locais retidos: " + records + "/"
                    + SensorObservationJournal.MAX_RECORDS
                    + "\nAmostras pendentes de integração: "
                    + SensorObservationJournal.pendingCount(this)
            );
        } catch (org.json.JSONException failure) {
            sensorStatus.setText("Estado do histórico sensorial inválido; captura exige revisão.");
        }
    }

    private static String formatSensorObservation(
            org.json.JSONObject observation,
            int retainedRecordCount
    ) {
        org.json.JSONObject sensor = observation.optJSONObject("sensor");
        org.json.JSONObject reading = observation.optJSONObject("reading");
        org.json.JSONArray values = reading == null ? null : reading.optJSONArray("values");
        StringBuilder builder = new StringBuilder("Amostra nativa persistida.");
        builder.append("\nSensor: ")
                .append(sensor == null ? "desconhecido" : sensor.optString("device_name", sensor.optString("name", "desconhecido")));
        builder.append("\nValores: ");
        if (values == null) {
            builder.append("indisponíveis");
        } else {
            for (int index = 0; index < values.length(); index++) {
                if (index > 0) builder.append(", ");
                builder.append(values.optDouble(index));
            }
        }
        builder.append("\nRegistros locais: ").append(retainedRecordCount)
                .append("/").append(SensorObservationJournal.MAX_RECORDS)
                .append("\nFonte: Android SensorManager")
                .append("\nAmostra única; sem streaming.");
        return builder.toString();
    }

    @Override
    protected void onResume() {
        super.onResume();
        activityResumed = true;
        refreshWorkStatus();
        refreshSensorStatus();
    }

    @Override
    protected void onPause() {
        activityResumed = false;
        foregroundEpoch++;
        pendingIntentAuthorizationId = null;
        if (sensorAdapter != null) sensorAdapter.cancelCapture("activity_paused");
        super.onPause();
    }

    @Override
    protected void onDestroy() {
        activityResumed = false;
        pendingIntentAuthorizationId = null;
        if (sensorAdapter != null) sensorAdapter.cancelCapture("activity_destroyed");
        super.onDestroy();
    }

    private static String formatSensorIngestionReceipt(String stdout) {
        if (stdout == null) return "O núcleo não retornou um recibo de integração.";
        String prefix = "MAHORAGA_ANDROID_SENSOR_INGESTION:";
        for (String line : stdout.split("\\r?\\n")) {
            int marker = line.indexOf(prefix);
            if (marker < 0) continue;
            try {
                org.json.JSONObject receipt = new org.json.JSONObject(
                        line.substring(marker + prefix.length()).trim()
                );
                String status = receipt.optString("status", "unknown");
                if (!"ingested".equals(status) && !"already_ingested".equals(status)) {
                    return "Núcleo recusou a observação: " + status
                            + "\nMotivo: " + receipt.optString("error_code", "não informado");
                }
                return "Observação integrada ao núcleo."
                        + "\nEstado: " + status
                        + "\nObservação: " + receipt.optLong("observation_id", -1L)
                        + "\nEvento: " + receipt.optLong("event_id", -1L)
                        + "\nExperiência: " + receipt.optString("experience_status", "unknown")
                        + "\nBaseline: " + receipt.optString("baseline_status", "unknown")
                        + ("not_linked".equals(receipt.optString("intent_status", "not_linked"))
                        ? "" : "\nIntenção: " + receipt.optString("intent_status"));
            } catch (org.json.JSONException malformed) {
                return "Recibo de integração inválido; verificação manual necessária.";
            }
        }
        return "O comando terminou sem um recibo válido de integração.";
    }

    private void startCycle() {
        if (!WorkPolicy.supportsAuthenticatedWake(Build.VERSION.SDK_INT)) {
            status.setText(
                    "\nExecução em segundo plano exige Android 14/API 34 ou superior "
                    + "para autenticar o emissor do wake."
            );
            return;
        }
        if (!TermuxBridge.isInstalled(this)) {
            status.setText("\nTermux não encontrado. Nenhuma tarefa foi iniciada.");
            return;
        }
        TermuxSignerPolicy.Verification signer =
                TermuxBridge.verifyInstalledSigner(this);
        if (!signer.trusted) {
            status.setText(
                    "\nAssinatura do Termux não reconhecida (" + signer.reason
                    + "). Nenhuma tarefa foi agendada."
            );
            return;
        }
        if (!TermuxBridge.hasRunCommandPermission(this)) {
            status.setText(
                    "\nPermissão RUN_COMMAND ausente. Conceda-a manualmente "
                    + "nas configurações do Android e tente novamente."
            );
            return;
        }
        WorkScheduler.start(this);
        status.setText(
                "\nAgendamento solicitado. Assinatura Termux verificada: " + signer.source
                + ". O Android decide os horários reais; a primeira execução depende "
                + "da disponibilidade de recursos e das políticas do sistema."
        );
        refreshWorkStatus();
    }



    private void refreshWorkStatus() {
        queryWorkStatus(WorkScheduler.ONE_SHOT_WORK, oneShotStatus, "Execução única");
        queryWorkStatus(WorkScheduler.PERIODIC_POLL_WORK, pollStatus, "Polling periódico");
    }

    private void queryWorkStatus(String uniqueName, TextView target, String label) {
        var future = WorkManager.getInstance(this).getWorkInfosForUniqueWork(uniqueName);
        future.addListener(() -> {
            String value;
            try {
                var infos = future.get();
                if (infos == null || infos.isEmpty()) {
                    value = label + ": sem trabalho registrado.";
                } else {
                    StringBuilder builder = new StringBuilder(label).append(":");
                    int shown = 0;
                    for (WorkInfo info : infos) {
                        if (shown++ >= 4) break;
                        var output = info.getOutputData();
                        builder.append("\n")
                                .append(info.getState())
                                .append(" | tentativas=")
                                .append(info.getRunAttemptCount());
                        appendField(builder, "status", output.getString("status"));
                        appendField(builder, "task", output.getString("task_id"));
                        appendField(builder, "wake", output.getString("wake_status"));
                        appendField(builder, "erro", output.getString("error_code"));
                        if (output.getKeyValueMap().containsKey("completion_receipt_valid")) {
                            builder.append(" | recibo=")
                                    .append(output.getBoolean("completion_receipt_valid", false));
                        }
                        if (output.getKeyValueMap().containsKey("queue_queued")) {
                            builder.append(" | fila=")
                                    .append(output.getInt("queue_queued", -1)).append("q/")
                                    .append(output.getInt("queue_claimed", -1)).append("c")
                                    .append(" | ativos=")
                                    .append(output.getInt("queue_active_items", -1))
                                    .append(" | rev=")
                                    .append(output.getInt("queue_revision", -1))
                                    .append(" | pendente=")
                                    .append(output.getBoolean("queue_pending", false));
                        }
                    }
                    value = builder.toString();
                }
            } catch (Exception failure) {
                value = label + ": falha ao consultar WorkManager.";
            }
            String finalValue = value;
            new Handler(Looper.getMainLooper()).post(() -> target.setText(finalValue));
        }, Runnable::run);
    }

    private static void appendField(StringBuilder builder, String label, String value) {
        if (value != null && !RuntimeTextPolicy.isBlank(value)) {
            builder.append(" | ").append(label).append("=").append(value);
        }
    }

    private void stopCycle() {
        WorkScheduler.stop(this);
        status.setText(
                "\nNovas execuções canceladas. Uma invocação Termux já iniciada "
                + "pode concluir seu checkpoint limitado."
        );
        refreshWorkStatus();
    }
}
