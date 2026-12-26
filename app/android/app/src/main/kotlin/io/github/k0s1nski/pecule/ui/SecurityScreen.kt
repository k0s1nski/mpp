package io.github.k0s1nski.pecule.ui

import android.Manifest
import android.os.Build
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import io.github.k0s1nski.pecule.AlertWorker
import io.github.k0s1nski.pecule.Phone
import io.github.k0s1nski.pecule.R
import io.github.k0s1nski.pecule.Reading
import io.github.k0s1nski.pecule.link.Attempt
import java.time.Instant
import java.time.ZoneId
import kotlinx.coroutines.Dispatchers

@Composable
fun SecurityScreen(phone: Phone, forget: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val reading = remember { Reading(scope, Dispatchers.IO, {}) { phone.server().alerts() } }
    var alertsOn by remember { mutableStateOf(AlertWorker.allowed(context)) }
    var asking by remember { mutableStateOf(false) }
    val ask = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) {
        alertsOn = AlertWorker.allowed(context)
    }
    val end = remember { phone.certificateEnd }
    if (asking) ForgetDialog({ asking = false }, forget)
    ReadingList(reading) { attempts ->
        if (!alertsOn) item {
            Card(fill = ocean.sand.fill, ink = ocean.sand.ink) {
                Text(stringResource(R.string.notifications_off))
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                    Button({ ask.launch(Manifest.permission.POST_NOTIFICATIONS) }) { Text(stringResource(R.string.notifications_allow)) }
                }
            }
        }
        security(attempts, end) { asking = true }
    }
}

fun LazyListScope.security(attempts: List<Attempt>, certificateEnd: Instant?, forget: () -> Unit) {
    item {
        Heading(stringResource(R.string.attempts))
        Muted(stringResource(if (attempts.isEmpty()) R.string.attempts_none else R.string.attempts_period))
    }
    items(attempts) { attempt ->
        Card(fill = ocean.coral.fill, ink = ocean.coral.ink) {
            Text(attempt.label, style = MaterialTheme.typography.titleMedium)
            Text(stringResource(R.string.attempt_line, attempt.address,
                pluralStringResource(R.plurals.attempt_count, attempt.count, attempt.count)))
            Text(Words.moment(attempt.lastAt), style = MaterialTheme.typography.bodySmall)
        }
    }
    item { Heading(stringResource(R.string.this_phone)) }
    item {
        Card {
            certificateEnd?.let {
                Text(stringResource(R.string.this_phone_until,
                    Words.day(it.atZone(ZoneId.systemDefault()).toLocalDate().toString())))
            }
            Muted(stringResource(R.string.this_phone_lost))
            TextButton(forget) { Text(stringResource(R.string.forget), color = MaterialTheme.colorScheme.error) }
        }
    }
}

@Composable
fun ForgetDialog(close: () -> Unit, forget: () -> Unit) = AlertDialog(
    onDismissRequest = close,
    title = { Text(stringResource(R.string.forget_title)) },
    text = { Text(stringResource(R.string.forget_text)) },
    confirmButton = {
        TextButton({ close(); forget() }) {
            Text(stringResource(R.string.forget_confirm), color = MaterialTheme.colorScheme.error)
        }
    },
    dismissButton = { TextButton(close) { Text(stringResource(R.string.cancel)) } },
)
