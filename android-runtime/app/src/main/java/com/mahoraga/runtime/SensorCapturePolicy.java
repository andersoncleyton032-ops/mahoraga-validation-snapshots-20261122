package com.mahoraga.runtime;

public final class SensorCapturePolicy {
    public static final int MAX_DIMENSIONS = 16;
    public static final float MAX_ABSOLUTE_VALUE = 1_000_000_000.0f;

    private SensorCapturePolicy() {}

    public static boolean mayCapture(
            boolean explicitConsentGranted,
            boolean sensorAvailable,
            boolean platformServiceAvailable
    ) {
        return explicitConsentGranted && sensorAvailable && platformServiceAvailable;
    }

    public static boolean mayStartIntentCapture(
            boolean activityResumed,
            boolean authorizationInProgress,
            boolean captureInProgress
    ) {
        return activityResumed && !authorizationInProgress && !captureInProgress;
    }

    public static boolean isSameForegroundSession(
            boolean activityResumed,
            long requestEpoch,
            long currentEpoch
    ) {
        return activityResumed && requestEpoch == currentEpoch;
    }

    public static boolean hasValidValues(float[] values) {
        if (values == null || values.length < 1 || values.length > MAX_DIMENSIONS) {
            return false;
        }
        for (float value : values) {
            if (!Float.isFinite(value) || Math.abs(value) > MAX_ABSOLUTE_VALUE) {
                return false;
            }
        }
        return true;
    }

    public static String consentKey(int sensorType) {
        if (sensorType <= 0) throw new IllegalArgumentException("Invalid sensor type.");
        return "sensor_capture_consent_v1_" + sensorType;
    }

    public static String consentTimestampKey(int sensorType) {
        if (sensorType <= 0) throw new IllegalArgumentException("Invalid sensor type.");
        return "sensor_capture_consent_at_v1_" + sensorType;
    }
}
