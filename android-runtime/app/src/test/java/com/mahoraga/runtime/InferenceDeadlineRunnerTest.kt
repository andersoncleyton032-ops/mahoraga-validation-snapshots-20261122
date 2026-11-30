package com.mahoraga.runtime

import java.util.concurrent.atomic.AtomicBoolean
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.TimeoutCancellationException
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class InferenceDeadlineRunnerTest {
    private class FakeConversation {
        val cancelled = AtomicBoolean(false)
        val closed = AtomicBoolean(false)
    }

    @Test
    fun deadlineIncludesSynchronousConversationCreationAndCancelsWhenHandleAppears() = runBlocking {
        val conversation = FakeConversation()
        var sent = false
        try {
            runConversationWithinDeadline(
                timeoutMillis = 20,
                createConversation = {
                    Thread.sleep(80)
                    conversation
                },
                onCreated = {},
                isCancellationRequested = { false },
                send = {
                    sent = true
                },
                cancel = { it.cancelled.set(true) },
                onClosing = {},
                close = { it.closed.set(true) },
            )
            throw AssertionError("creation overrun must time out")
        } catch (_: TimeoutCancellationException) {
            // Expected: cancellation is latched during the blocking factory call.
        }
        assertTrue(conversation.cancelled.get())
        assertTrue(conversation.closed.get())
        assertFalse(sent)
    }

    @Test
    fun deadlineIncludesSynchronousMessageSetup() = runBlocking {
        val conversation = FakeConversation()
        var sendStarted = false
        try {
            runConversationWithinDeadline(
                timeoutMillis = 20,
                createConversation = { conversation },
                onCreated = {},
                isCancellationRequested = { false },
                send = {
                    sendStarted = true
                    Thread.sleep(80)
                },
                cancel = { it.cancelled.set(true) },
                onClosing = {},
                close = { it.closed.set(true) },
            )
            throw AssertionError("message setup overrun must time out")
        } catch (_: TimeoutCancellationException) {
            // Expected.
        }
        assertTrue(sendStarted)
        assertTrue(conversation.cancelled.get())
        assertTrue(conversation.closed.get())
    }

    @Test
    fun deadlineIncludesSynchronousConversationCleanup() = runBlocking {
        val conversation = FakeConversation()
        var sendCompleted = false
        try {
            runConversationWithinDeadline(
                timeoutMillis = 20,
                createConversation = { conversation },
                onCreated = {},
                isCancellationRequested = { false },
                send = { sendCompleted = true },
                cancel = { it.cancelled.set(true) },
                onClosing = {},
                close = {
                    Thread.sleep(80)
                    it.closed.set(true)
                },
            )
            throw AssertionError("cleanup overrun must time out")
        } catch (_: TimeoutCancellationException) {
            // The close call is not interruptible; overrun is reported afterward.
        }
        assertTrue(sendCompleted)
        assertFalse(conversation.cancelled.get())
        assertTrue(conversation.closed.get())
    }

    @Test
    fun queuedCancellationAfterConversationCreationCancelsAndClosesWithoutSending() = runBlocking {
        val conversation = FakeConversation()
        var sent = false
        try {
            runConversationWithinDeadline(
                timeoutMillis = 500,
                createConversation = { conversation },
                onCreated = {},
                isCancellationRequested = { true },
                send = {
                    sent = true
                },
                cancel = { it.cancelled.set(true) },
                onClosing = {},
                close = { it.closed.set(true) },
            )
            throw AssertionError("request cancellation must stop before send")
        } catch (_: CancellationException) {
            // Expected.
        }
        assertTrue(conversation.cancelled.get())
        assertTrue(conversation.closed.get())
        assertFalse(sent)
    }

    @Test
    fun parentCancellationDuringSendDispatchesNativeCancellationExactlyOnce() = runBlocking {
        val conversation = FakeConversation()
        var cancelCalls = 0
        var closeCalls = 0
        try {
            runConversationWithinDeadline(
                timeoutMillis = 500,
                createConversation = { conversation },
                onCreated = {},
                isCancellationRequested = { false },
                send = {
                    throw CancellationException("parent_job_cancelled")
                },
                cancel = {
                    cancelCalls += 1
                    it.cancelled.set(true)
                },
                onClosing = {},
                close = {
                    closeCalls += 1
                    it.closed.set(true)
                },
            )
            throw AssertionError("parent cancellation must propagate")
        } catch (failure: CancellationException) {
            assertTrue(failure.message == "parent_job_cancelled")
        }
        assertTrue(conversation.cancelled.get())
        assertTrue(conversation.closed.get())
        assertTrue(cancelCalls == 1)
        assertTrue(closeCalls == 1)
    }

}
