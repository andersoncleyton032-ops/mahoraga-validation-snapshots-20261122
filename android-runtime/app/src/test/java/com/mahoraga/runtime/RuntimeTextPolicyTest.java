package com.mahoraga.runtime;

import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

import org.junit.Test;

public final class RuntimeTextPolicyTest {
    @Test
    public void blankCheckPreservesWhitespaceSemanticsWithoutStringIsBlank() {
        assertTrue(RuntimeTextPolicy.isBlank(null));
        assertTrue(RuntimeTextPolicy.isBlank(""));
        assertTrue(RuntimeTextPolicy.isBlank(" \t\n"));
        assertTrue(RuntimeTextPolicy.isBlank("\u2003"));
        assertFalse(RuntimeTextPolicy.isBlank(" a "));
        assertFalse(RuntimeTextPolicy.isBlank("\u00a0"));
    }
}
