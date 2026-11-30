package com.mahoraga.runtime;

import static org.junit.Assert.assertArrayEquals;
import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

import org.junit.Test;

public final class TermuxBridgePolicyTest {
    @Test
    public void workerCommandHasHardProcessTimeoutAndKillGrace() {
        assertArrayEquals(
                new String[]{
                        "--signal=TERM",
                        "--kill-after=2s",
                        "30s",
                        "/termux/usr/bin/python",
                        "/termux/home/mahoraga/scripts/mahoraga_background_worker.py"
                },
                TermuxBridge.buildTimeoutArguments(
                        "/termux/usr/bin/python",
                        "/termux/home/mahoraga/scripts/mahoraga_background_worker.py"
                )
        );
    }

    @Test
    public void sensorIngestionArgumentsRemainSeparateProcessArguments() {
        assertArrayEquals(
                new String[]{
                        "--signal=TERM",
                        "--kill-after=2s",
                        "30s",
                        "/termux/usr/bin/python",
                        "/termux/home/mahoraga/scripts/mahoraga_ingest_android_sensor.py",
                        "--observation-json",
                        "{\"capture_id\":\"sample-id\"}"
                },
                TermuxBridge.buildTimeoutArguments(
                        "/termux/usr/bin/python",
                        "/termux/home/mahoraga/scripts/mahoraga_ingest_android_sensor.py",
                        new String[]{"--observation-json", "{\"capture_id\":\"sample-id\"}"}
                )
        );
    }

    @Test
    public void structuredWorkerFailurePreservesItsBoundedReceipt() {
        TermuxBridge.ExecutionResult result = TermuxBridge.ExecutionResult.failure(
                "termux_worker_exit_1",
                true,
                "MAHORAGA_ANDROID_SENSOR_INGESTION:{\"status\":\"failed\"}"
        );

        assertFalse(result.success);
        assertTrue(result.retryable);
        assertEquals(
                "MAHORAGA_ANDROID_SENSOR_INGESTION:{\"status\":\"failed\"}",
                result.stdout
        );
    }

    @Test
    public void sensorIngestionEnvelopeMustBePresentAndBounded() {
        assertFalse(TermuxBridge.isValidAndroidSensorEnvelope(null));
        assertFalse(TermuxBridge.isValidAndroidSensorEnvelope(""));
        assertFalse(TermuxBridge.isValidAndroidSensorEnvelope("x".repeat(8193)));
    }


    @Test
    public void nativeSensorEnvelopeAcceptsOnlyWellFormedOptionalIntentIds() {
        String envelope = "{"
                + "\"schema\":\"mahoraga.android_sensor_observation.v1\","
                + "\"capture_id\":\"12345678-1234-4234-8234-123456789abc\","
                + "\"source\":\"android.hardware.SensorManager\","
                + "\"modality\":\"sensor\","
                + "\"sensor\":{\"type\":1,\"name\":\"Accelerometer\",\"vendor\":\"test\",\"version\":1},"
                + "\"reading\":{\"values\":[0.1,0.2,0.3],\"accuracy\":3},"
                + "\"capture\":{\"sample_count\":1,\"continuous\":false,\"sampling_rate\":\"SENSOR_DELAY_NORMAL\",\"sensor_timestamp_ns\":12345,\"captured_at_epoch_ms\":1795521005000},"
                + "\"authorization\":{\"app_consent\":\"granted\",\"app_consent_granted_at_epoch_ms\":1795521000000,\"platform_permission\":\"not_required_for_accelerometer\"}"
                + "}";
        assertTrue(TermuxBridge.isValidAndroidSensorEnvelope(envelope));
        assertTrue(TermuxBridge.isValidAndroidSensorEnvelope(
                envelope.substring(0, envelope.length() - 1)
                        + ",\"intent_id\":\"" + "a".repeat(32) + "\"}"
        ));
        assertFalse(TermuxBridge.isValidAndroidSensorEnvelope(
                envelope.substring(0, envelope.length() - 1)
                        + ",\"intent_id\":\"not-an-intent\"}"
        ));
    }

    @Test
    public void outputLengthsMustRespectBothStreamsAndCombinedBudget() {
        assertTrue(TermuxBridge.isOutputWithinLimits(1024, 1024));
        assertTrue(TermuxBridge.isOutputWithinLimits(48 * 1024, 16 * 1024));
        assertFalse(TermuxBridge.isOutputWithinLimits(48 * 1024 + 1, 0));
        assertFalse(TermuxBridge.isOutputWithinLimits(0, 16 * 1024 + 1));
        assertFalse(TermuxBridge.isOutputWithinLimits(60 * 1024, 8 * 1024));
        assertFalse(TermuxBridge.isOutputWithinLimits(-1, 0));
    }

    @Test
    public void originalLengthMetadataFailsClosedWhenMalformed() {
        assertEquals(12, TermuxBridge.parseOriginalLength(null, 12));
        assertEquals(120, TermuxBridge.parseOriginalLength("120", 12));
        assertEquals(Integer.MAX_VALUE, TermuxBridge.parseOriginalLength("invalid", 12));
        assertEquals(Integer.MAX_VALUE, TermuxBridge.parseOriginalLength("-1", 12));
    }

    @Test
    public void crossAppForegroundRestrictionRequiresBothAppsToTargetAndroid12() {
        assertFalse(TermuxBridge.requiresCrossAppFgsReview(30, 36, 36));
        assertFalse(TermuxBridge.requiresCrossAppFgsReview(31, 36, 28));
        assertFalse(TermuxBridge.requiresCrossAppFgsReview(31, 28, 36));
        assertTrue(TermuxBridge.requiresCrossAppFgsReview(31, 31, 31));
        assertTrue(TermuxBridge.requiresCrossAppFgsReview(36, 36, 36));
        assertFalse(TermuxBridge.requiresCrossAppFgsReview(36, 36, 28));
    }

    @Test
    public void foregroundServiceLaunchIsUsedFromAndroidOAndLater() {
        assertFalse(TermuxBridge.usesForegroundService(25));
        assertTrue(TermuxBridge.usesForegroundService(26));
        assertTrue(TermuxBridge.usesForegroundService(31));
        assertTrue(TermuxBridge.usesForegroundService(36));
    }
}
