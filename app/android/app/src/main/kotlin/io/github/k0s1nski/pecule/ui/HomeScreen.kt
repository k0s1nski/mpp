package io.github.k0s1nski.pecule.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.IntrinsicSize
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import io.github.k0s1nski.pecule.HomeView
import io.github.k0s1nski.pecule.R
import io.github.k0s1nski.pecule.Reading
import io.github.k0s1nski.pecule.link.Freshness
import io.github.k0s1nski.pecule.link.Group
import io.github.k0s1nski.pecule.link.Point
import io.github.k0s1nski.pecule.link.TodoItem

@Composable
fun HomeScreen(reading: Reading<HomeView>) = ReadingList(reading) { home(it) }

fun LazyListScope.home(view: HomeView) {
    item { NetWorth(view) }
    items(view.portfolio.groups.withIndex().chunked(2)) { pair ->
        Row(Modifier.fillMaxWidth().height(IntrinsicSize.Min), Arrangement.spacedBy(Gap)) {
            pair.forEach { (index, group) -> GroupCard(index, group, Modifier.weight(1f).fillMaxHeight()) }
            if (pair.size == 1) Spacer(Modifier.weight(1f))
        }
    }
    item { Heading(stringResource(R.string.todo)) }
    if (view.todo.items.isEmpty()) item { Muted(stringResource(R.string.todo_none)) }
    items(view.todo.items) { TodoCard(it) }
}

@Composable
private fun NetWorth(view: HomeView) {
    val points = view.history.netWorth
    Hero(stringResource(R.string.net_worth), Words.rounded(view.portfolio.netWorth)) {
        if (points.size > 1) {
            val change = points.last().amount - points.first().amount
            Text(stringResource(R.string.over_90_days, Words.signed(change)), color = ocean.heroAccent)
            Curve(points)
        }
        if (view.portfolio.netWorthIncomplete) Text(stringResource(R.string.partial), color = ocean.heroSoft)
        Text(freshness(view.todo.freshness), color = ocean.heroSoft, style = MaterialTheme.typography.bodySmall)
    }
}

@Composable
private fun freshness(freshness: Freshness): String {
    val at = freshness.collectedAt ?: return stringResource(R.string.never_updated)
    return stringResource(if (freshness.stale) R.string.updated_late else R.string.updated, Words.moment(at))
}

@Composable
private fun Curve(points: List<Point>) {
    val color = ocean.heroAccent
    val description = stringResource(R.string.chart_description)
    Canvas(Modifier.fillMaxWidth().height(72.dp).padding(vertical = 8.dp).semantics { contentDescription = description }) {
        // Only where to put ink: the amounts shown stay exact decimals.
        val values = points.map { it.amount.toFloat() }
        val low = values.min()
        val range = (values.max() - low).takeIf { it > 0 } ?: 1f
        val places = values.mapIndexed { index, value ->
            Offset(size.width * index / (values.size - 1), size.height * (1 - (value - low) / range))
        }
        val path = Path().apply {
            moveTo(places.first().x, places.first().y)
            places.drop(1).forEach { lineTo(it.x, it.y) }
        }
        drawPath(path, color, style = Stroke(2.5.dp.toPx(), cap = StrokeCap.Round, join = StrokeJoin.Round))
        drawCircle(color, 4.dp.toPx(), places.last())
    }
}

@Composable
private fun GroupCard(index: Int, group: Group, modifier: Modifier) {
    val tint = listOf(ocean.mint, ocean.sand, ocean.blue, ocean.coral).let { it[index % it.size] }
    Card(modifier, tint.fill, tint.ink) {
        Text(group.name, style = MaterialTheme.typography.titleSmall)
        Text(Words.rounded(group.amount), style = MaterialTheme.typography.titleLarge)
        if (group.incomplete) Text(stringResource(R.string.partial), style = MaterialTheme.typography.bodySmall)
    }
}

@Composable
private fun TodoCard(item: TodoItem) {
    val tint = when (item.severity) {
        "alert" -> ocean.coral
        "warn" -> ocean.sand
        else -> Tint(MaterialTheme.colorScheme.surface, MaterialTheme.colorScheme.onSurface)
    }
    Card(fill = tint.fill, ink = tint.ink) {
        Text(item.title, style = MaterialTheme.typography.titleMedium)
        Text(item.detail, style = MaterialTheme.typography.bodyMedium)
    }
}
