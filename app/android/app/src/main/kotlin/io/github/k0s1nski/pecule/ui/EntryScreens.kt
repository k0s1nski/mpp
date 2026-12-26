package io.github.k0s1nski.pecule.ui

import android.hardware.biometrics.BiometricManager
import android.os.Build
import android.security.keystore.KeyPermanentlyInvalidatedException
import androidx.annotation.StringRes
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import io.github.k0s1nski.pecule.Biometrics
import io.github.k0s1nski.pecule.BiometricsFailed
import io.github.k0s1nski.pecule.NoHardwareVault
import io.github.k0s1nski.pecule.Phone
import io.github.k0s1nski.pecule.R
import io.github.k0s1nski.pecule.link.LinkException
import io.github.k0s1nski.pecule.link.OpenServer
import io.github.k0s1nski.pecule.link.PairingOffer
import io.github.k0s1nski.pecule.trouble
import java.security.GeneralSecurityException
import java.security.ProviderException
import kotlinx.coroutines.launch

sealed interface LinkStep {
    data class Welcome(@param:StringRes val problem: Int? = null) : LinkStep
    data object Scanning : LinkStep
    data object Sending : LinkStep
    data class Comparing(val number: String) : LinkStep
}

/** What to tell the owner, or null to say nothing more (they gave up themselves). */
@StringRes
fun explain(error: Exception): Int = when (error) {
    is NoHardwareVault -> R.string.link_no_vault
    is LinkException.Answer -> if (error.code in ENDED) R.string.link_ended else R.string.trouble_other
    is LinkException -> error.trouble().words
    else -> R.string.biometrics_failed
}

private val ENDED = setOf("pairing_closed", "pairing_used", "invalid_proof")

@Composable
fun LinkScreen(phone: Phone, biometrics: (String) -> Biometrics, linked: () -> Unit) {
    var step by remember { mutableStateOf<LinkStep>(LinkStep.Welcome()) }
    val scope = rememberCoroutineScope()
    val title = stringResource(R.string.link_prompt)

    fun enrol(offer: PairingOffer) = scope.launch {
        step = LinkStep.Sending
        step = try {
            val enrolment = phone.enrol(offer, Phone.name(Build.MANUFACTURER, Build.MODEL), biometrics(title))
            if (enrolment == null) LinkStep.Welcome() else {
                step = LinkStep.Comparing(enrolment.number)
                enrolment.accepted()
                linked()
                return@launch
            }
        } catch (error: NoHardwareVault) {
            LinkStep.Welcome(explain(error))
        } catch (error: BiometricsFailed) {
            LinkStep.Welcome(explain(error))
        } catch (error: LinkException) {
            LinkStep.Welcome(explain(error))
        } catch (error: GeneralSecurityException) {
            LinkStep.Welcome(explain(error))
        } catch (error: ProviderException) {
            LinkStep.Welcome(explain(error))
        }
    }

    val manager = LocalContext.current.getSystemService(BiometricManager::class.java)
    when (val now = step) {
        is LinkStep.Welcome -> Welcome(now.problem) {
            val ready = manager.canAuthenticate(BiometricManager.Authenticators.BIOMETRIC_STRONG)
            step = if (ready == BiometricManager.BIOMETRIC_SUCCESS) LinkStep.Scanning
            else LinkStep.Welcome(R.string.link_no_biometrics)
        }
        LinkStep.Scanning -> Scanner(cancel = { step = LinkStep.Welcome() }, found = ::enrol)
        LinkStep.Sending -> Waiting(stringResource(R.string.link_sending))
        is LinkStep.Comparing -> Comparing(now.number)
    }
}

@Composable
fun Welcome(@StringRes problem: Int?, scan: () -> Unit) = Entry(stringResource(R.string.link_title)) {
    Muted(stringResource(R.string.link_steps), align = TextAlign.Center)
    Problem(problem)
    Button(scan) { Text(stringResource(R.string.link_scan)) }
}

@Composable
fun Comparing(number: String) = Entry(stringResource(R.string.link_compare_title)) {
    val spaced = number.chunked(3).joinToString("\u00A0")
    val description = stringResource(R.string.link_number, number.toList().joinToString(" "))
    Text(spaced, Modifier.semantics { contentDescription = description }, style = MaterialTheme.typography.displayLarge)
    Text(stringResource(R.string.link_compare), textAlign = TextAlign.Center)
    CircularProgressIndicator()
    Muted(stringResource(R.string.link_waiting), align = TextAlign.Center)
}

@Composable
private fun Waiting(text: String) = Entry(stringResource(R.string.link_title)) {
    CircularProgressIndicator()
    Muted(text)
}

@Composable
fun UnlockScreen(phone: Phone, biometrics: (String) -> Biometrics, opened: (OpenServer) -> Unit, forget: () -> Unit) {
    var busy by remember { mutableStateOf(false) }
    var problem by remember { mutableStateOf<Int?>(null) }
    val scope = rememberCoroutineScope()
    val title = stringResource(R.string.unlock_prompt)

    fun unlock() {
        if (busy) return
        busy = true
        problem = null
        scope.launch {
            try {
                phone.unlock(biometrics(title))?.let(opened)
            } catch (_: KeyPermanentlyInvalidatedException) {
                problem = R.string.unlock_keys_changed
            } catch (error: LinkException) {
                problem = if (error is LinkException.Answer) R.string.unlock_refused else explain(error)
            } catch (error: BiometricsFailed) {
                problem = explain(error)
            } catch (error: GeneralSecurityException) {
                problem = explain(error)
            } catch (error: ProviderException) {
                problem = explain(error)
            } finally {
                busy = false
            }
        }
    }

    LaunchedEffect(Unit) { unlock() }
    Unlock(busy, problem, ::unlock, forget)
}

@Composable
fun Unlock(busy: Boolean, @StringRes problem: Int?, unlock: () -> Unit, forget: () -> Unit) {
    var asking by remember { mutableStateOf(false) }
    if (asking) ForgetDialog({ asking = false }, forget)
    Entry(stringResource(R.string.unlock_title)) {
        Problem(problem)
        if (problem == R.string.unlock_keys_changed) Button({ asking = true }) { Text(stringResource(R.string.forget)) }
        else {
            Button(unlock, enabled = !busy) { Text(stringResource(R.string.unlock_action)) }
            if (problem != null) TextButton({ asking = true }) { Text(stringResource(R.string.forget)) }
        }
    }
}

@Composable
private fun Problem(@StringRes text: Int?) {
    if (text != null) Card(fill = ocean.coral.fill, ink = ocean.coral.ink) { Text(stringResource(text)) }
}

@Composable
fun Entry(title: String, content: @Composable ColumnScope.() -> Unit) {
    Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
        Column(Modifier.safeDrawingPadding().verticalScroll(rememberScrollState()).fillMaxWidth().padding(28.dp),
            Arrangement.spacedBy(20.dp, Alignment.CenterVertically), Alignment.CenterHorizontally) {
            Image(painterResource(R.drawable.ic_launcher_foreground), null, Modifier.size(140.dp))
            Text(title, Modifier.semantics { heading() }, style = MaterialTheme.typography.headlineLarge, textAlign = TextAlign.Center)
            content()
        }
    }
}
