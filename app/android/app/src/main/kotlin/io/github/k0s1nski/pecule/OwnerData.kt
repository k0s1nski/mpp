package io.github.k0s1nski.pecule

import io.github.k0s1nski.pecule.link.Account
import io.github.k0s1nski.pecule.link.Balance
import io.github.k0s1nski.pecule.link.History
import io.github.k0s1nski.pecule.link.LinkException
import io.github.k0s1nski.pecule.link.MonthSummary
import io.github.k0s1nski.pecule.link.Movement
import io.github.k0s1nski.pecule.link.OpenServer
import io.github.k0s1nski.pecule.link.Portfolio
import io.github.k0s1nski.pecule.link.Todo
import java.time.YearMonth
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.job
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** What a screen shows while it reads: the last value stays during a refresh. */
data class Load<out T>(val value: T? = null, val busy: Boolean = false, val trouble: Trouble? = null)

enum class Trouble { UNREACHABLE, IMPOSTOR, REFUSED, OTHER }

fun LinkException.trouble(): Trouble = when (this) {
    is LinkException.Unreachable -> Trouble.UNREACHABLE
    is LinkException.Impostor -> Trouble.IMPOSTOR
    is LinkException.Refused -> Trouble.REFUSED
    is LinkException.Locked, is LinkException.Answer -> Trouble.OTHER
}

data class HomeView(val portfolio: Portfolio, val history: History, val todo: Todo)
data class AccountsView(val portfolio: Portfolio, val accounts: List<Account>, val balances: Map<Long, Balance>)
data class MonthView(val month: YearMonth, val summary: MonthSummary, val movements: List<Movement>,
                     val accounts: Map<Long, String>, val categories: Map<Long, String>)

/** One screen's reading, in memory only. */
class Reading<T>(private val scope: CoroutineScope, private val io: CoroutineDispatcher, private val expired: () -> Unit,
                 private val read: () -> T) {
    private val state = MutableStateFlow(Load<T>())
    val load: StateFlow<Load<T>> = state

    fun start() {
        if (state.value.value == null) refresh()
    }

    fun refresh() {
        if (state.value.busy) return
        state.update { it.copy(busy = true, trouble = null) }
        scope.launch {
            try {
                val value = withContext(io) { read() }
                state.value = Load(value)
            } catch (_: LinkException.Locked) {
                expired()
            } catch (error: LinkException) {
                state.update { it.copy(busy = false, trouble = error.trouble()) }
            }
        }
    }
}

class OwnerData(private val server: OpenServer, parent: CoroutineScope, private val io: CoroutineDispatcher,
                private val expired: () -> Unit) {
    private val scope = CoroutineScope(parent.coroutineContext + SupervisorJob(parent.coroutineContext.job))
    private val months = mutableMapOf<YearMonth, Reading<MonthView>>()

    val home = reading { HomeView(server.portfolio(), server.history(HISTORY_DAYS), server.todo()) }
    val accounts = reading {
        AccountsView(server.portfolio(), server.accounts().filter { it.closedOn == null },
            server.balances().associateBy { it.accountId })
    }
    val placements = reading { server.portfolio() }

    fun month(month: YearMonth): Reading<MonthView> = months.getOrPut(month) {
        reading {
            MonthView(month, server.month(month.toString()),
                server.movements(month.atDay(1).toString(), month.atEndOfMonth().toString()),
                server.accounts().associate { it.id to it.name }, server.categories().associate { it.id to it.name })
        }
    }

    fun close() = scope.cancel()

    private fun <T> reading(read: () -> T) = Reading(scope, io, expired, read)

    private companion object {
        const val HISTORY_DAYS = 90
    }
}
