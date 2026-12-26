package io.github.k0s1nski.pecule

import android.view.WindowManager
import androidx.test.ext.junit.rules.ActivityScenarioRule
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import io.github.k0s1nski.pecule.link.LinkException
import io.github.k0s1nski.pecule.link.PairingOffer
import java.net.Socket
import java.security.KeyPairGenerator
import java.security.Signature
import java.security.spec.ECGenParameterSpec
import java.time.LocalDate
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith

/** The connection key is the real Android Keystore one. A virtual phone has no finger to unlock the other. */
private class EmulatorKeys(private val hardware: HardwareKeys) : Keys by hardware {
    private val unlock = KeyPairGenerator.getInstance("EC")
        .apply { initialize(ECGenParameterSpec("secp256r1")) }.generateKeyPair()

    override fun create(): Boolean {
        hardware.forget()
        hardware.createTransport()
        return true
    }

    override fun unlockPublic(): ByteArray = unlock.public.encoded
    override fun unlockSignature(): Signature = Signature.getInstance("SHA256withECDSA").apply { initSign(unlock.private) }
}

/** On a virtual phone, against the chart's nginx and the real API: `make android-device-test`. */
@RunWith(AndroidJUnit4::class)
class OnAndroidTest {
    @get:Rule val screen = ActivityScenarioRule(MainActivity::class.java)

    private val context = InstrumentationRegistry.getInstrumentation().targetContext
    private val harness = checkNotNull(InstrumentationRegistry.getArguments().getString("harness"))

    private fun ask(command: String): String = Socket(harness.substringBefore(":"), harness.substringAfter(":").toInt()).use {
        it.outputStream.write("$command\n".toByteArray())
        it.inputStream.bufferedReader().readLine()
    }

    @Test
    fun aPhoneLivesItsWholeLife() = runBlocking {
        screen.scenario.onActivity {
            assertNotEquals(0, it.window.attributes.flags and WindowManager.LayoutParams.FLAG_SECURE)
        }
        val store = LinkStore(context)
        val phone = Phone(EmulatorKeys(HardwareKeys(allowSoftware = true)), store, Dispatchers.IO)
        val offer = PairingOffer.parse(ask("qr"))!!
        val enrolment = phone.enrol(offer, "Virtual phone") { it }!!
        val accepted = async { enrolment.accepted() }
        assertEquals("ok", ask("accept ${enrolment.number}"))
        accepted.await()

        val open = phone.unlock { it }!!
        assertTrue(open.portfolio().netWorth.signum() > 0)
        val today = LocalDate.now()
        assertEquals("Boulangerie", open.movements(today.withDayOfMonth(1).toString(), today.toString()).single().label)
        phone.server().alerts()
        phone.server().lock()
        assertThrows(LinkException.Locked::class.java) { open.portfolio() }

        assertEquals("ok", ask("revoke ${store.read()!!.deviceId}"))
        assertThrows(LinkException.Refused::class.java) { phone.server().alerts() }
        phone.forget()
        assertFalse(phone.linked)
        assertEquals("ok", ask("finished"))
    }
}
