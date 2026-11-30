package com.mahoraga.runtime

import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.TimeoutCancellationException
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.withTimeout

/**
 * Owns one Conversation from creation through close under a single wall-clock budget.
 *
 * Synchronous native creation/close cannot be interrupted by coroutine cancellation;
 * cancellation is observed immediately after those calls return. The caller must
 * provide request-scoped cancellation and lifecycle callbacks.
 */
internal suspend fun <C, R> runConversationWithinDeadline(
    timeoutMillis: Long,
    createConversation: () -> C,
    onCreated: (C) -> Unit,
    isCancellationRequested: () -> Boolean,
    send: suspend (C) -> R,
    cancel: (C) -> Unit,
    onClosing: (C) -> Unit,
    close: (C) -> Unit,
): R {
    var conversation: C? = null
    var closed = false
    var primaryFailure: Throwable? = null

    suspend fun closeOnce() {
        val current = conversation ?: return
        if (closed) return
        closed = true
        var cleanupFailure: Throwable? = null
        try {
            onClosing(current)
        } catch (failure: Throwable) {
            cleanupFailure = failure
        }
        try {
            close(current)
        } catch (failure: Throwable) {
            if (cleanupFailure == null) cleanupFailure = failure
        }
        // Detect a deadline that elapsed while native close was synchronous.
        currentCoroutineContext().ensureActive()
        cleanupFailure?.let { throw it }
    }

    try {
        return withTimeout(timeoutMillis.coerceAtLeast(1L)) {
            val created = createConversation()
            conversation = created
            onCreated(created)
            currentCoroutineContext().ensureActive()
            if (isCancellationRequested()) {
                cancel(created)
                throw CancellationException("inference_request_cancelled")
            }
            val result = send(created)
            currentCoroutineContext().ensureActive()
            closeOnce()
            currentCoroutineContext().ensureActive()
            result
        }
    } catch (failure: Throwable) {
        primaryFailure = failure
        if (!closed && failure !is CancellationException) {
            conversation?.let {
                try {
                    cancel(it)
                } catch (_: Throwable) {
                    // Preserve the primary timeout/inference failure.
                }
            }
        }
        if (failure is TimeoutCancellationException && !closed) {
            // TimeoutCancellationException is a CancellationException; the
            // explicit branch above dispatches it separately.
            conversation?.let {
                try {
                    cancel(it)
                } catch (_: Throwable) {
                    // Preserve the timeout.
                }
            }
        }
        throw failure
    } finally {
        try {
            closeOnce()
        } catch (cleanupFailure: Throwable) {
            if (primaryFailure == null) throw cleanupFailure
        }
    }
}
