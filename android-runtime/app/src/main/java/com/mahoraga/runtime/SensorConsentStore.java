package com.mahoraga.runtime;

import android.content.Context;
import android.content.SharedPreferences;

public final class SensorConsentStore {
    private static final String PREFERENCES = "mahoraga_sensor_consent_v1";

    private final SharedPreferences preferences;

    public SensorConsentStore(Context context) {
        preferences = context.getApplicationContext().getSharedPreferences(
                PREFERENCES,
                Context.MODE_PRIVATE
        );
    }

    public boolean isGranted(int sensorType) {
        String key = SensorCapturePolicy.consentKey(sensorType);
        String timestampKey = SensorCapturePolicy.consentTimestampKey(sensorType);
        try {
            return preferences.getBoolean(key, false)
                    && preferences.getLong(timestampKey, 0L) > 0L;
        } catch (ClassCastException corruptPreference) {
            return false;
        }
    }

    public long grantedAt(int sensorType) {
        if (!isGranted(sensorType)) return 0L;
        try {
            return preferences.getLong(
                    SensorCapturePolicy.consentTimestampKey(sensorType),
                    0L
            );
        } catch (ClassCastException corruptPreference) {
            return 0L;
        }
    }

    public boolean grant(int sensorType, long grantedAtEpochMillis) {
        if (sensorType <= 0 || grantedAtEpochMillis <= 0L) return false;
        return preferences.edit()
                .putBoolean(SensorCapturePolicy.consentKey(sensorType), true)
                .putLong(
                        SensorCapturePolicy.consentTimestampKey(sensorType),
                        grantedAtEpochMillis
                )
                .commit();
    }

    public boolean revoke(int sensorType) {
        if (sensorType <= 0) return false;
        return preferences.edit()
                .remove(SensorCapturePolicy.consentKey(sensorType))
                .remove(SensorCapturePolicy.consentTimestampKey(sensorType))
                .commit();
    }
}
