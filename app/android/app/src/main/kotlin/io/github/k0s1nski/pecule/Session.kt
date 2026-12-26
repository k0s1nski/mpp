package io.github.k0s1nski.pecule

import io.github.k0s1nski.pecule.link.LinkException
import io.github.k0s1nski.pecule.link.OpenServer
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

sealed interface Stage {
    data object Unlinked : Stage
    data object Locked : Stage
    class Open(val data: OwnerData) : Stage
}

/** Locked or open. Everything read from the server lives in the open stage and goes with it. */
class Session(private val phone: Phone, private val scope: CoroutineScope, private val io: CoroutineDispatcher,
              private val clock: () -> Long) {
    private val current = MutableStateFlow(if (phone.linked) Stage.Locked else Stage.Unlinked)
    val stage: StateFlow<Stage> = current
    private var leftAt: Long? = null
    private var away: Job? = null

    fun linked() {
        current.value = Stage.Locked
    }

    fun opened(server: OpenServer) {
        current.value = Stage.Open(OwnerData(server, scope, io, ::lock))
    }

    fun lock() {
        if (current.value !is Stage.Open) return
        close(Stage.Locked)
        scope.launch(io) { endAccess() }
    }

    private fun close(next: Stage) {
        val open = current.value as? Stage.Open
        current.value = next
        open?.data?.close()
    }

    private fun endAccess() = try {
        phone.server().lock()
    } catch (_: LinkException) {
        // The server ends the access by itself after 15 minutes.
    }

    /** The app leaves the screen: two minutes later it is locked, even if it is not opened again. */
    fun left() {
        leftAt = clock()
        away?.cancel()
        away = scope.launch {
            delay(AWAY_MILLIS)
            lock()
        }
    }

    fun returned() {
        away?.cancel()
        // The timer above does not run while the phone sleeps; the clock does.
        if (leftAt?.let { clock() - it >= AWAY_MILLIS } == true) lock()
        leftAt = null
    }

    fun forget() {
        close(Stage.Locked)
        scope.launch {
            withContext(io) {
                endAccess()
                phone.forget()
            }
            current.value = Stage.Unlinked
        }
    }

    companion object {
        const val AWAY_MILLIS = 120_000L
    }
}
