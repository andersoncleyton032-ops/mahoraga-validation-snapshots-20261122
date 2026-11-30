package com.mahoraga.runtime;

import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;

public final class SensorJournalPolicy {
    private SensorJournalPolicy() {}

    public static int nextPendingIndex(List<String> captureIds, Set<String> acknowledgedIds) {
        if (captureIds == null || acknowledgedIds == null) return -1;
        for (int index = 0; index < captureIds.size(); index++) {
            String captureId = captureIds.get(index);
            if (captureId != null && !captureId.isEmpty()
                    && !acknowledgedIds.contains(captureId)) {
                return index;
            }
        }
        return -1;
    }

    public static boolean isAcknowledgementValid(
            String schema,
            String status,
            String expectedCaptureId,
            String receivedCaptureId
    ) {
        return "mahoraga.android_sensor_ingestion_result.v1".equals(schema)
                && ("ingested".equals(status) || "already_ingested".equals(status))
                && expectedCaptureId != null
                && !expectedCaptureId.isEmpty()
                && expectedCaptureId.equals(receivedCaptureId);
    }

    public static Set<String> retainAcknowledgedIds(
            List<String> retainedCaptureIds,
            Set<String> acknowledgedIds
    ) {
        Set<String> retained = new LinkedHashSet<>();
        if (retainedCaptureIds == null || acknowledgedIds == null) return retained;
        for (String captureId : retainedCaptureIds) {
            if (captureId != null && acknowledgedIds.contains(captureId)) {
                retained.add(captureId);
            }
        }
        return retained;
    }
}
