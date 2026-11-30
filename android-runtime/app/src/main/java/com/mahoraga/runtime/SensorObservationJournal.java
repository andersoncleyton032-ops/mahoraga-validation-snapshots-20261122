package com.mahoraga.runtime;

import android.content.Context;
import android.content.SharedPreferences;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;
import java.util.UUID;

public final class SensorObservationJournal {
    private static final String PREFERENCES = "mahoraga_sensor_observations_v1";
    private static final String KEY_RECORDS = "records";
    private static final String KEY_ACKNOWLEDGED = "acknowledged_capture_ids";
    public static final int MAX_RECORDS = 50;

    private SensorObservationJournal() {}

    public static synchronized int append(Context context, JSONObject observation)
            throws JSONException {
        if (observation == null
                || !"mahoraga.android_sensor_observation.v1".equals(
                        observation.optString("schema")
                )) {
            throw new JSONException("Invalid Android sensor observation envelope.");
        }
        SharedPreferences preferences = context.getApplicationContext()
                .getSharedPreferences(PREFERENCES, Context.MODE_PRIVATE);
        String captureId = requireCaptureId(observation);
        JSONArray records = readRecords(preferences);
        Set<String> acknowledged = readAcknowledgedIds(preferences);
        for (int index = 0; index < records.length(); index++) {
            JSONObject existing = records.getJSONObject(index);
            if (captureId.equals(requireCaptureId(existing))) {
                if (!observation.toString().equals(existing.toString())) {
                    throw new JSONException("Capture ID cannot be reused with changed journal data.");
                }
                return records.length();
            }
        }
        records.put(new JSONObject(observation.toString()));
        while (records.length() > MAX_RECORDS) {
            records.remove(0);
        }
        acknowledged = SensorJournalPolicy.retainAcknowledgedIds(
                captureIds(records),
                acknowledged
        );
        SharedPreferences.Editor editor = preferences.edit()
                .putString(KEY_RECORDS, records.toString())
                .putString(KEY_ACKNOWLEDGED, toJsonArray(acknowledged).toString());
        if (!editor.commit()) {
            throw new JSONException("Sensor observation could not be durably committed.");
        }
        return records.length();
    }

    public static synchronized JSONObject latest(Context context) throws JSONException {
        SharedPreferences preferences = context.getApplicationContext()
                .getSharedPreferences(PREFERENCES, Context.MODE_PRIVATE);
        JSONArray records = readRecords(preferences);
        if (records.length() == 0) return null;
        return records.getJSONObject(records.length() - 1);
    }

    public static synchronized JSONObject nextPending(Context context)
            throws JSONException {
        SharedPreferences preferences = context.getApplicationContext()
                .getSharedPreferences(PREFERENCES, Context.MODE_PRIVATE);
        JSONArray records = readRecords(preferences);
        Set<String> acknowledged = readAcknowledgedIds(preferences);
        int pendingIndex = SensorJournalPolicy.nextPendingIndex(
                captureIds(records),
                acknowledged
        );
        if (pendingIndex < 0) return null;
        return new JSONObject(records.getJSONObject(pendingIndex).toString());
    }

    public static synchronized int pendingCount(Context context) throws JSONException {
        SharedPreferences preferences = context.getApplicationContext()
                .getSharedPreferences(PREFERENCES, Context.MODE_PRIVATE);
        JSONArray records = readRecords(preferences);
        Set<String> acknowledged = SensorJournalPolicy.retainAcknowledgedIds(
                captureIds(records),
                readAcknowledgedIds(preferences)
        );
        return records.length() - acknowledged.size();
    }

    public static synchronized boolean markIngested(Context context, String captureId)
            throws JSONException {
        if (!isCanonicalCaptureId(captureId)) return false;
        SharedPreferences preferences = context.getApplicationContext()
                .getSharedPreferences(PREFERENCES, Context.MODE_PRIVATE);
        JSONArray records = readRecords(preferences);
        boolean retained = false;
        for (int index = 0; index < records.length(); index++) {
            if (captureId.equals(requireCaptureId(records.getJSONObject(index)))) {
                retained = true;
                break;
            }
        }
        if (!retained) return false;
        Set<String> acknowledged = readAcknowledgedIds(preferences);
        if (acknowledged.contains(captureId)) return true;
        acknowledged.add(captureId);
        return preferences.edit()
                .putString(KEY_ACKNOWLEDGED, toJsonArray(acknowledged).toString())
                .commit();
    }

    public static synchronized int count(Context context) throws JSONException {
        SharedPreferences preferences = context.getApplicationContext()
                .getSharedPreferences(PREFERENCES, Context.MODE_PRIVATE);
        JSONArray records = readRecords(preferences);
        return records.length();
    }

    private static JSONArray readRecords(SharedPreferences preferences)
            throws JSONException {
        final String raw;
        try {
            raw = preferences.getString(KEY_RECORDS, "[]");
        } catch (ClassCastException corruptPreference) {
            throw new JSONException("Sensor journal preference has an invalid type.");
        }
        JSONArray records = new JSONArray(raw);
        if (records.length() > MAX_RECORDS) {
            throw new JSONException("Sensor journal exceeds its retention bound.");
        }
        for (int index = 0; index < records.length(); index++) {
            JSONObject record = records.optJSONObject(index);
            if (record == null || !"mahoraga.android_sensor_observation.v1".equals(
                    record.optString("schema")
            ) || !isCanonicalCaptureId(record.optString("capture_id", null))) {
                throw new JSONException("Sensor journal contains an invalid record.");
            }
        }
        return records;
    }

    private static Set<String> readAcknowledgedIds(SharedPreferences preferences)
            throws JSONException {
        final String raw;
        try {
            raw = preferences.getString(KEY_ACKNOWLEDGED, "[]");
        } catch (ClassCastException corruptPreference) {
            throw new JSONException("Sensor journal acknowledgement preference has an invalid type.");
        }
        JSONArray values = new JSONArray(raw);
        if (values.length() > MAX_RECORDS) {
            throw new JSONException("Sensor journal acknowledgement set exceeds its retention bound.");
        }
        Set<String> result = new LinkedHashSet<>();
        for (int index = 0; index < values.length(); index++) {
            Object value = values.opt(index);
            if (!(value instanceof String) || !isCanonicalCaptureId((String) value)
                    || !result.add((String) value)) {
                throw new JSONException("Sensor journal acknowledgement set is invalid.");
            }
        }
        return result;
    }

    private static List<String> captureIds(JSONArray records) throws JSONException {
        List<String> result = new ArrayList<>();
        for (int index = 0; index < records.length(); index++) {
            result.add(requireCaptureId(records.getJSONObject(index)));
        }
        return result;
    }

    private static String requireCaptureId(JSONObject observation) throws JSONException {
        String captureId = observation == null ? null : observation.optString("capture_id", null);
        if (!isCanonicalCaptureId(captureId)) {
            throw new JSONException("Sensor journal record has an invalid capture ID.");
        }
        return captureId;
    }

    private static boolean isCanonicalCaptureId(String captureId) {
        if (captureId == null || captureId.length() != 36) return false;
        try {
            return UUID.fromString(captureId).toString().equals(captureId.toLowerCase());
        } catch (IllegalArgumentException malformed) {
            return false;
        }
    }

    private static JSONArray toJsonArray(Set<String> values) {
        JSONArray result = new JSONArray();
        for (String value : values) result.put(value);
        return result;
    }

    public static synchronized boolean clear(Context context) {
        return context.getApplicationContext()
                .getSharedPreferences(PREFERENCES, Context.MODE_PRIVATE)
                .edit()
                .remove(KEY_RECORDS)
                .remove(KEY_ACKNOWLEDGED)
                .commit();
    }
}
