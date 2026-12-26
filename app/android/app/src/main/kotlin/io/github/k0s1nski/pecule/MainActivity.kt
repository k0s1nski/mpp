package io.github.k0s1nski.pecule

import android.hardware.biometrics.BiometricManager
import android.hardware.biometrics.BiometricPrompt
import android.os.Build
import android.os.Bundle
import android.os.CancellationSignal
import android.view.WindowManager
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import io.github.k0s1nski.pecule.ui.PeculeTheme
import io.github.k0s1nski.pecule.ui.PeculeScreens
import java.security.Signature
import kotlin.coroutines.resume
import kotlin.coroutines.resumeWithException
import kotlinx.coroutines.suspendCancellableCoroutine

class BiometricsFailed(message: String) : Exception(message)

class MainActivity : ComponentActivity() {
    private val app get() = application as PeculeApp

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        // No screenshot, no recording, no preview in the recent apps, nothing drawn on top by another app.
        window.setFlags(WindowManager.LayoutParams.FLAG_SECURE, WindowManager.LayoutParams.FLAG_SECURE)
        window.setHideOverlayWindows(true)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) setRecentsScreenshotEnabled(false)
        enableEdgeToEdge()
        setContent {
            PeculeTheme { PeculeScreens(app, ::biometrics) }
        }
    }

    override fun onStart() {
        super.onStart()
        app.session.returned()
    }

    override fun onStop() {
        super.onStop()
        app.session.left()
    }

    private fun biometrics(title: String) = Biometrics { signature -> confirm(title, signature) }

    private suspend fun confirm(title: String, signature: Signature): Signature? =
        suspendCancellableCoroutine { waiting ->
            val cancel = CancellationSignal()
            waiting.invokeOnCancellation { cancel.cancel() }
            BiometricPrompt.Builder(this).setTitle(title)
                .setAllowedAuthenticators(BiometricManager.Authenticators.BIOMETRIC_STRONG)
                .setNegativeButton(getString(R.string.cancel), mainExecutor) { _, _ ->
                    if (waiting.isActive) waiting.resume(null)
                }
                .build()
                .authenticate(BiometricPrompt.CryptoObject(signature), cancel, mainExecutor,
                    object : BiometricPrompt.AuthenticationCallback() {
                        override fun onAuthenticationSucceeded(result: BiometricPrompt.AuthenticationResult) {
                            if (waiting.isActive) waiting.resume(result.cryptoObject?.signature)
                        }

                        override fun onAuthenticationError(code: Int, message: CharSequence) {
                            if (!waiting.isActive) return
                            if (code == BiometricPrompt.BIOMETRIC_ERROR_USER_CANCELED ||
                                code == BiometricPrompt.BIOMETRIC_ERROR_CANCELED) waiting.resume(null)
                            else waiting.resumeWithException(BiometricsFailed(message.toString()))
                        }
                    })
        }
}
