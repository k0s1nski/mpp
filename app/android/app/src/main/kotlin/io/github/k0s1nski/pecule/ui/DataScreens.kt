package io.github.k0s1nski.pecule.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import io.github.k0s1nski.pecule.AccountsView
import io.github.k0s1nski.pecule.MonthView
import io.github.k0s1nski.pecule.R
import io.github.k0s1nski.pecule.Reading
import io.github.k0s1nski.pecule.link.Movement
import io.github.k0s1nski.pecule.link.Portfolio
import io.github.k0s1nski.pecule.link.Position
import java.math.BigDecimal
import java.time.YearMonth

private const val MOVEMENT_LIMIT = 1000

@Composable
private fun gainColor(value: BigDecimal): Color = when (value.signum()) {
    1 -> ocean.positive
    -1 -> ocean.negative
    else -> ocean.muted
}

@Composable
fun AccountsScreen(reading: Reading<AccountsView>) = ReadingList(reading) { accounts(it) }

fun LazyListScope.accounts(view: AccountsView) {
    if (view.accounts.isEmpty()) item { Muted(stringResource(R.string.accounts_none)) }
    val groups = view.portfolio.groups
    val byGroup = view.accounts.groupBy { account -> groups.firstOrNull { it.id == account.groupId } }
    // In the owner's order; accounts without a grouping come last.
    (groups.filter { it in byGroup } + listOf(null).filter { it in byGroup }).forEach { group ->
        item {
            Card {
                Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween, Alignment.CenterVertically) {
                    Heading(group?.name ?: stringResource(R.string.ungrouped), Modifier.weight(1f))
                    if (group != null) Text(Words.rounded(group.amount), style = MaterialTheme.typography.titleLarge)
                }
                byGroup.getValue(group).forEach { account ->
                    val balance = view.balances[account.id]
                    Line(account.name, balance?.amount?.let { Words.amount(it) } ?: stringResource(R.string.unknown_amount),
                        balance?.reportedOn?.let { stringResource(R.string.reported_on, Words.day(it)) } ?: account.broker)
                }
            }
        }
    }
}

@Composable
fun MovementsScreen(readingOf: (YearMonth) -> Reading<MonthView>) {
    var shown by rememberSaveable { mutableStateOf(YearMonth.now().toString()) }
    val month = YearMonth.parse(shown)
    Column {
        MonthChoice(month) { shown = it.toString() }
        ReadingList(readingOf(month)) { month(it) }
    }
}

@Composable
fun MonthChoice(month: YearMonth, choose: (YearMonth) -> Unit) {
    Row(Modifier.fillMaxWidth().padding(horizontal = 8.dp), verticalAlignment = Alignment.CenterVertically) {
        IconButton({ choose(month.minusMonths(1)) }) {
            Icon(painterResource(R.drawable.ic_back), stringResource(R.string.previous_month))
        }
        Text(Words.month(month), Modifier.weight(1f), style = MaterialTheme.typography.titleLarge, textAlign = TextAlign.Center)
        IconButton({ choose(month.plusMonths(1)) }, enabled = month < YearMonth.now()) {
            Icon(painterResource(R.drawable.ic_forward), stringResource(R.string.next_month))
        }
    }
}

fun LazyListScope.month(view: MonthView) {
    item {
        Row(horizontalArrangement = Arrangement.spacedBy(Gap)) {
            Sum(stringResource(R.string.income), view.summary.income, ocean.mint, Modifier.weight(1f))
            Sum(stringResource(R.string.spending), view.summary.spending, ocean.sand, Modifier.weight(1f))
        }
    }
    if (view.movements.isEmpty()) item { Muted(stringResource(R.string.movements_none)) }
    items(view.movements.groupBy { it.date }.toList()) { (day, movements) -> Day(day, movements, view) }
    if (view.movements.size == MOVEMENT_LIMIT) item { Muted(stringResource(R.string.movements_cut)) }
}

@Composable
private fun Sum(title: String, amount: BigDecimal, tint: Tint, modifier: Modifier) = Card(modifier, tint.fill, tint.ink) {
    Text(title, style = MaterialTheme.typography.titleSmall)
    Text(Words.rounded(amount.abs()), style = MaterialTheme.typography.titleLarge)
}

@Composable
private fun Day(day: String, movements: List<Movement>, view: MonthView) = Card {
    Muted(Words.weekday(day))
    movements.forEach { movement ->
        val detail = listOfNotNull(view.categories[movement.categoryId], view.accounts[movement.accountId]).joinToString(" · ")
        Line(movement.counterparty ?: movement.label.orEmpty(), Words.signed(movement.amount, movement.currency), detail,
            amountColor = if (movement.amount.signum() > 0) ocean.positive else Color.Unspecified)
    }
}

@Composable
fun PlacementsScreen(reading: Reading<Portfolio>) = ReadingList(reading) { placements(it) }

fun LazyListScope.placements(portfolio: Portfolio) {
    item {
        Hero(stringResource(R.string.placements_value), Words.rounded(portfolio.totals.value)) {
            val gain = portfolio.totals.unrealised
            Text(stringResource(if (gain.signum() < 0) R.string.unrealised_loss else R.string.unrealised, Words.amount(gain.abs())),
                color = ocean.heroAccent)
            if (portfolio.totals.incomplete) Text(stringResource(R.string.partial), color = ocean.heroSoft)
        }
    }
    if (portfolio.positions.isEmpty()) item { Muted(stringResource(R.string.placements_none)) }
    else item {
        Card { portfolio.positions.sortedByDescending { it.value ?: BigDecimal.ZERO }.forEach { PositionLine(it) } }
    }
}

@Composable
private fun PositionLine(position: Position) {
    val price = position.price
    val detail = if (price == null) Words.quantity(position.quantity)
    else stringResource(R.string.position_line, Words.quantity(position.quantity), Words.amount(price))
    val gain = position.unrealised
    Line(position.name, position.value?.let { Words.amount(it) } ?: stringResource(R.string.position_missing),
        if (position.estimate) "$detail · ${stringResource(R.string.position_estimate)}" else detail,
        gain?.let { Words.signed(it) }, amountDetailColor = gain?.let { gainColor(it) } ?: ocean.muted)
}
