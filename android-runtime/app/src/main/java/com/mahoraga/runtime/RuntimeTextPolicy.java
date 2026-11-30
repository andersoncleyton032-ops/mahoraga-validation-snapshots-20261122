package com.mahoraga.runtime;

/** Text predicates kept compatible with the runtime's minSdk. */
final class RuntimeTextPolicy {
    private RuntimeTextPolicy() {}

    static boolean isBlank(String value) {
        if (value == null || value.length() == 0) return true;
        for (int index = 0; index < value.length(); index++) {
            if (!Character.isWhitespace(value.charAt(index))) return false;
        }
        return true;
    }
}
