package com.mahoraga.runtime;

import android.content.Context;
import android.hardware.Sensor;
import android.hardware.SensorEvent;
import android.hardware.SensorEventListener;
import android.hardware.SensorManager;
import android.os.Handler;
import android.os.Looper;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.util.UUID;

public final class AndroidSensorAdapter {
    public interface CaptureCallback {
        void onCaptured(JSONObject observation, int retainedRecordCount);
        void onFailure(String errorCode);
    }

    private static final long CAPTURE_TIMEOUT_MS = 5_000L;

    private final Context appContext;
    private final SensorManager sensorManager;
    private final SensorConsentStore consentStore;
    private final Handler mainHandler = new Handler(Looper.getMainLooper());

    private SensorEventListener activeListener;
    private Runnable activeTimeout;
    private CaptureCallback activeCallback;

    public AndroidSensorAdapter(Context context) {
        appContext = context.getApplicationContext();
        sensorManager = (SensorManager) appContext.getSystemService(Context.SENSOR_SERVICE);
        consentStore = new SensorConsentStore(appContext);
    }

    public JSONArray inventory() throws JSONException {
        JSONArray sensors = new JSONArray();
        if (sensorManager == null) return sensors;
        int count = 0;
        for (Sensor sensor : sensorManager.getSensorList(Sensor.TYPE_ALL)) {
            if (count++ >= 256) break;
            sensors.put(new JSONObject()
                    .put("type", sensor.getType())
                    .put("name", bounded(sensor.getName(), 160))
                    .put("vendor", bounded(sensor.getVendor(), 160))
                    .put("version", sensor.getVersion())
                    .put("maximum_range", finiteOrNull(sensor.getMaximumRange()))
                    .put("resolution", finiteOrNull(sensor.getResolution()))
                    .put("power_ma", finiteOrNull(sensor.getPower())));
        }
        return sensors;
    }

    private static String bounded(String value, int maximum) {
        if (value == null) return "";
        return value.substring(0, Math.min(value.length(), maximum));
    }

    private static Object finiteOrNull(float value) {
        return Float.isFinite(value) ? (double) value : JSONObject.NULL;
    }

    public boolean isAccelerometerAvailable() {
        return sensorManager != null
                && sensorManager.getDefaultSensor(Sensor.TYPE_ACCELEROMETER) != null;
    }

    public boolean hasAccelerometerConsent() {
        return consentStore.isGranted(Sensor.TYPE_ACCELEROMETER);
    }

    public boolean grantAccelerometerConsent() {
        return consentStore.grant(
                Sensor.TYPE_ACCELEROMETER,
                System.currentTimeMillis()
        );
    }

    public boolean revokeAccelerometerConsent() {
        boolean revoked = consentStore.revoke(Sensor.TYPE_ACCELEROMETER);
        if (revoked) cancelCapture("consent_revoked");
        return revoked;
    }

    public void captureAccelerometerOnce(CaptureCallback callback) {
        captureAccelerometerOnce(callback, null);
    }

    public void captureAccelerometerOnce(CaptureCallback callback, String intentId) {
        if (callback == null) return;
        if (intentId != null && (intentId.length() != 32
                || !intentId.matches("[0-9a-f]{32}"))) {
            callback.onFailure("invalid_observation_intent_id");
            return;
        }
        if (Looper.myLooper() != Looper.getMainLooper()) {
            callback.onFailure("capture_must_start_on_main_thread");
            return;
        }
        if (activeListener != null) {
            callback.onFailure("capture_already_in_progress");
            return;
        }

        Sensor sensor = sensorManager == null
                ? null
                : sensorManager.getDefaultSensor(Sensor.TYPE_ACCELEROMETER);
        boolean available = sensor != null;
        boolean consent = consentStore.isGranted(Sensor.TYPE_ACCELEROMETER);
        // Android does not require a dangerous runtime permission for the
        // accelerometer. This does not replace the app's explicit consent gate.
        boolean platformServiceAvailable = sensorManager != null;
        if (!SensorCapturePolicy.mayCapture(consent, available, platformServiceAvailable)) {
            callback.onFailure(!consent
                    ? "explicit_sensor_consent_required"
                    : "accelerometer_unavailable");
            return;
        }

        activeCallback = callback;
        activeListener = new SensorEventListener() {
            @Override
            public void onSensorChanged(SensorEvent event) {
                if (event == null || event.sensor == null
                        || event.sensor.getType() != Sensor.TYPE_ACCELEROMETER) {
                    return;
                }
                if (!consentStore.isGranted(Sensor.TYPE_ACCELEROMETER)) {
                    finishFailure("consent_revoked");
                    return;
                }
                float[] values = event.values == null ? null : event.values.clone();
                if (values == null || values.length != 3
                        || !SensorCapturePolicy.hasValidValues(values)) {
                    finishFailure("invalid_accelerometer_values");
                    return;
                }
                try {
                    JSONObject observation = buildObservation(sensor, values, event, intentId);
                    int count = SensorObservationJournal.append(appContext, observation);
                    finishSuccess(observation, count);
                } catch (JSONException failure) {
                    finishFailure("observation_persistence_failed");
                }
            }

            @Override
            public void onAccuracyChanged(Sensor changedSensor, int accuracy) {
                // Accuracy is captured from the first sample; no stream is retained.
            }
        };
        activeTimeout = () -> finishFailure("sensor_capture_timeout");

        boolean registered = sensorManager.registerListener(
                activeListener,
                sensor,
                SensorManager.SENSOR_DELAY_NORMAL,
                mainHandler
        );
        if (!registered) {
            finishFailure("sensor_listener_registration_failed");
            return;
        }
        mainHandler.postDelayed(activeTimeout, CAPTURE_TIMEOUT_MS);
    }

    public void cancelCapture(String reason) {
        if (Looper.myLooper() != Looper.getMainLooper()) {
            mainHandler.post(() -> cancelCapture(reason));
            return;
        }
        if (activeListener != null) finishFailure(reason);
    }

    private JSONObject buildObservation(
            Sensor sensor,
            float[] values,
            SensorEvent event,
            String intentId
    ) throws JSONException {
        long capturedAt = System.currentTimeMillis();
        JSONArray vector = new JSONArray();
        for (float value : values) vector.put((double) value);

        JSONObject sensorData = new JSONObject()
                .put("type", sensor.getType())
                .put("name", sensor.getType() == Sensor.TYPE_ACCELEROMETER
                        ? "Accelerometer" : bounded(sensor.getName(), 160))
                .put("device_name", bounded(sensor.getName(), 160))
                .put("vendor", bounded(sensor.getVendor(), 160))
                .put("version", sensor.getVersion());

        JSONObject reading = new JSONObject()
                .put("values", vector)
                .put("accuracy", event.accuracy)
                .put("unit", "device_reported_unspecified");

        JSONObject capture = new JSONObject()
                .put("sample_count", 1)
                .put("continuous", false)
                .put("sampling_rate", "SENSOR_DELAY_NORMAL")
                .put("sensor_timestamp_ns", event.timestamp)
                .put("captured_at_epoch_ms", capturedAt);

        JSONObject authorization = new JSONObject()
                .put("app_consent", "granted")
                .put(
                        "app_consent_granted_at_epoch_ms",
                        consentStore.grantedAt(Sensor.TYPE_ACCELEROMETER)
                )
                .put(
                        "platform_permission",
                        "not_required_for_accelerometer"
                );

        JSONObject observation = new JSONObject()
                .put("schema", "mahoraga.android_sensor_observation.v1")
                .put("capture_id", UUID.randomUUID().toString())
                .put("source", "android.hardware.SensorManager")
                .put("modality", "sensor")
                .put("sensor", sensorData)
                .put("reading", reading)
                .put("capture", capture)
                .put("authorization", authorization)
                .put(
                        "epistemic_state",
                        "device_reported_not_independently_calibrated"
                );
        if (intentId != null) observation.put("intent_id", intentId);
        return observation;
    }

    private void finishSuccess(JSONObject observation, int retainedRecordCount) {
        CaptureCallback callback = detachActiveCapture();
        if (callback != null) callback.onCaptured(observation, retainedRecordCount);
    }

    private void finishFailure(String errorCode) {
        CaptureCallback callback = detachActiveCapture();
        if (callback != null) callback.onFailure(errorCode);
    }

    private CaptureCallback detachActiveCapture() {
        if (activeListener != null && sensorManager != null) {
            sensorManager.unregisterListener(activeListener);
        }
        if (activeTimeout != null) mainHandler.removeCallbacks(activeTimeout);
        activeListener = null;
        activeTimeout = null;
        CaptureCallback callback = activeCallback;
        activeCallback = null;
        return callback;
    }
}
