package io.github.k0s1nski.pecule.ui

import androidx.annotation.StringRes
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import io.github.k0s1nski.pecule.Load
import io.github.k0s1nski.pecule.R
import io.github.k0s1nski.pecule.Reading
import io.github.k0s1nski.pecule.Trouble

val Gap = 12.dp

@get:StringRes
val Trouble.words: Int
    get() = when (this) {
        Trouble.UNREACHABLE -> R.string.trouble_unreachable
        Trouble.IMPOSTOR -> R.string.trouble_impostor
        Trouble.REFUSED -> R.string.trouble_refused
        Trouble.OTHER -> R.string.trouble_other
    }

/** A list that reads its content, says what went wrong, and reads again when pulled down. */
@Composable
fun <T> ReadingList(reading: Reading<T>, content: LazyListScope.(T) -> Unit) {
    val load by reading.load.collectAsStateWithLifecycle()
    LaunchedEffect(reading) { reading.start() }
    LoadedList(load, reading::refresh, content)
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun <T> LoadedList(load: Load<T>, refresh: () -> Unit, content: LazyListScope.(T) -> Unit) {
    val value = load.value
    if (value == null && load.trouble == null) {
        Box(Modifier.fillMaxSize(), Alignment.Center) { CircularProgressIndicator() }
        return
    }
    PullToRefreshBox(isRefreshing = load.busy, onRefresh = refresh, modifier = Modifier.fillMaxSize()) {
        LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(16.dp), verticalArrangement = Arrangement.spacedBy(Gap)) {
            load.trouble?.let { trouble -> item { TroubleCard(trouble, refresh) } }
            if (value != null) content(value)
        }
    }
}

@Composable
fun TroubleCard(trouble: Trouble, retry: (() -> Unit)?) {
    Card(fill = ocean.coral.fill, ink = ocean.coral.ink, modifier = Modifier.semantics { liveRegion = LiveRegionMode.Polite }) {
        Text(stringResource(trouble.words))
        if (retry != null) Button(retry, Modifier.padding(top = 8.dp)) { Text(stringResource(R.string.retry)) }
    }
}

@Composable
fun Card(modifier: Modifier = Modifier, fill: Color = MaterialTheme.colorScheme.surface,
         ink: Color = MaterialTheme.colorScheme.onSurface, content: @Composable ColumnScope.() -> Unit) {
    Surface(modifier.fillMaxWidth(), shape = MaterialTheme.shapes.medium, color = fill, contentColor = ink) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(4.dp), content = content)
    }
}

@Composable
fun Heading(text: String, modifier: Modifier = Modifier) =
    Text(text, modifier.padding(top = 8.dp).semantics { heading() }, style = MaterialTheme.typography.titleLarge)

@Composable
fun Muted(text: String, modifier: Modifier = Modifier, align: TextAlign = TextAlign.Start) =
    Text(text, modifier, color = ocean.muted, style = MaterialTheme.typography.bodyMedium, textAlign = align)

/** A name on the left, an amount on the right; the name gives way first. */
@Composable
fun Line(name: String, amount: String, detail: String? = null, amountDetail: String? = null,
         amountColor: Color = Color.Unspecified, amountDetailColor: Color = ocean.muted) {
    Row(Modifier.fillMaxWidth().padding(vertical = 6.dp).semantics(mergeDescendants = true) {},
        horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) {
            Text(name, maxLines = 2, overflow = TextOverflow.Ellipsis, style = MaterialTheme.typography.titleMedium)
            if (detail != null) Muted(detail)
        }
        Column(horizontalAlignment = Alignment.End) {
            Text(amount, color = amountColor, style = MaterialTheme.typography.titleMedium)
            if (amountDetail != null) {
                Text(amountDetail, color = amountDetailColor, style = MaterialTheme.typography.bodyMedium)
            }
        }
    }
}

/** The navy card of the large figure. */
@Composable
fun Hero(title: String, figure: String, content: @Composable ColumnScope.() -> Unit = {}) {
    Column(Modifier.fillMaxWidth().background(ocean.hero, MaterialTheme.shapes.large).padding(22.dp),
        verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Text(title, color = ocean.heroSoft, style = MaterialTheme.typography.titleMedium)
        Text(figure, color = Color.White, style = MaterialTheme.typography.displaySmall, maxLines = 1)
        content()
    }
}
