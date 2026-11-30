package com.mahoraga.runtime;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

import org.junit.Test;

public final class SensorCapturePolicyTest {
    @Test
    public void captureRequiresConsentSensorAndPlatformAvailability() {
        assertTrue(SensorCapturePolicy.mayCapture(true, true, true));
        assertFalse(SensorCapturePolicy.mayCapture(false, true, true));
        assertFalse(SensorCapturePolicy.mayCapture(true, false, true));
        assertFalse(SensorCapturePolicy.mayCapture(true, true, false));
        assertFalse(SensorCapturePolicy.mayCapture(false, false, false));
    }

    @Test
    public void intentCaptureRequiresResumedActivityAndNoConcurrentOperation() {
        assertTrue(SensorCapturePolicy.mayStartIntentCapture(true, false, false));
        assertFalse(SensorCapturePolicy.mayStartIntentCapture(false, false, false));
        assertFalse(SensorCapturePolicy.mayStartIntentCapture(true, true, false));
        assertFalse(SensorCapturePolicy.mayStartIntentCapture(true, false, true));
        assertFalse(SensorCapturePolicy.mayStartIntentCapture(false, true, true));
    }

    @Test
    public void intentCaptureRequiresResumedActivityAndNoConcurrentOperation() {
        assertTrue(SensorCapturePolicy.mayStartIntentCapture(true, false, false));
        assertFalse(SensorCapturePolicy.mayStartIntentCapture(false, false, false));
        assertFalse(SensorCapturePolicy.mayStartIntentCapture(true, true, false));
        assertFalse(SensorCapturePolicy.mayStartIntentCapture(true, false, true));
        assertFalse(SensorCapturePolicy.mayStartIntentCapture(false, true, true));
    }

    @Test
    public void authorizationCannotCrossForegroundLifecycleEpochs() {
        assertTrue(SensorCapturePolicy.isSameForegroundSession(true, 4L, 4L));
        assertFalse(SensorCapturePolicy.isSameForegroundSession(false, 4L, 4L));
        assertFalse(SensorCapturePolicy.isSameForegroundSession(true, 4L, 5L));
        assertFalse(SensorCapturePolicy.isSameForegroundSession(true, 0L, 1L));
    }

    @Test
    public void sampleValuesMustBeFiniteAndBounded() {
        assertTrue(SensorCapturePolicy.hasValidValues(new float[]{0.1f, -9.8f, 1.2f}));
        assertFalse(SensorCapturePolicy.hasValidValues(null));
        assertFalse(SensorCapturePolicy.hasValidValues(new float[]{}));
        assertFalse(SensorCapturePolicy.hasValidValues(new float[]{Float.NaN}));
        assertFalse(SensorCapturePolicy.hasValidValues(new float[]{Float.POSITIVE_INFINITY}));
        assertFalse(SensorCapturePolicy.hasValidValues(new float[]{1.0e10f, 0.2f, 0.3f}));
        assertFalse(SensorCapturePolicy.hasValidValues(new float[]{
                1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17
        }));
    }

    @Test
    public void consentKeysAreVersionedAndSensorSpecific() {
        assertEquals("sensor_capture_consent_v1_1", SensorCapturePolicy.consentKey(1));
        assertEquals("sensor_capture_consent_at_v1_1", SensorCapturePolicy.consentTimestampKey(1));
        assertTrue(!SensorCapturePolicy.consentKey(1).equals(
                SensorCapturePolicy.consentKey(2)
        ));
    }

    @Test(expected = IllegalArgumentException.class)
    public void invalidSensorTypeCannotCreateConsentKey() {
        SensorCapturePolicy.consentKey(0);
    }
}
