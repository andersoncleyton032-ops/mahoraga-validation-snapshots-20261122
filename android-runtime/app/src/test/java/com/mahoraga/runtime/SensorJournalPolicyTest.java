package com.mahoraga.runtime;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

import java.util.Arrays;
import java.util.HashSet;
import java.util.Set;

import org.junit.Test;

public final class SensorJournalPolicyTest {
    @Test
    public void selectsOldestUnacknowledgedCapture() {
        assertEquals(
                1,
                SensorJournalPolicy.nextPendingIndex(
                        Arrays.asList("capture-a", "capture-b", "capture-c"),
                        new HashSet<>(Arrays.asList("capture-a"))
                )
        );
    }

    @Test
    public void returnsNoPendingIndexWhenEveryCaptureIsAcknowledged() {
        assertEquals(
                -1,
                SensorJournalPolicy.nextPendingIndex(
                        Arrays.asList("capture-a", "capture-b"),
                        new HashSet<>(Arrays.asList("capture-a", "capture-b"))
                )
        );
    }

    @Test
    public void evictedCaptureAcknowledgementsArePruned() {
        Set<String> retained = SensorJournalPolicy.retainAcknowledgedIds(
                Arrays.asList("capture-b", "capture-c"),
                new HashSet<>(Arrays.asList("capture-a", "capture-b"))
        );
        assertEquals(1, retained.size());
        assertTrue(retained.contains("capture-b"));
    }

    @Test
    public void acknowledgementRequiresExpectedSchemaStatusAndCaptureIdentity() {
        String schema = "mahoraga.android_sensor_ingestion_result.v1";
        assertTrue(SensorJournalPolicy.isAcknowledgementValid(
                schema, "ingested", "capture-a", "capture-a"
        ));
        assertTrue(SensorJournalPolicy.isAcknowledgementValid(
                schema, "already_ingested", "capture-a", "capture-a"
        ));
        assertFalse(SensorJournalPolicy.isAcknowledgementValid(
                "unexpected.schema", "ingested", "capture-a", "capture-a"
        ));
        assertFalse(SensorJournalPolicy.isAcknowledgementValid(
                schema, "failed", "capture-a", "capture-a"
        ));
        assertFalse(SensorJournalPolicy.isAcknowledgementValid(
                schema, "ingested", "capture-a", "capture-b"
        ));
        assertFalse(SensorJournalPolicy.isAcknowledgementValid(
                schema, "ingested", "", ""
        ));
        assertFalse(SensorJournalPolicy.isAcknowledgementValid(
                schema, "ingested", null, "capture-a"
        ));
    }

    @Test
    public void nullInputsFailClosed() {
        assertEquals(-1, SensorJournalPolicy.nextPendingIndex(null, new HashSet<>()));
        assertEquals(-1, SensorJournalPolicy.nextPendingIndex(Arrays.asList("capture-a"), null));
        assertTrue(SensorJournalPolicy.retainAcknowledgedIds(null, new HashSet<>()).isEmpty());
    }
}
