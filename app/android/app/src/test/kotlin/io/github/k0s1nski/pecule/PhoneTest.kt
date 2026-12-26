package io.github.k0s1nski.pecule

import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import io.github.k0s1nski.pecule.link.LinkException
import io.github.k0s1nski.pecule.link.PairingOffer
import java.time.Instant
import java.time.temporal.ChronoUnit
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.test.runTest
import kotlinx.serialization.json.JsonPrimitive
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class PhoneTest {
    private val app = ApplicationProvider.getApplicationContext<TestApp>()
    private val owner = OwnerServer()

    @After
    fun close() = owner.close()

    private fun offer() = PairingOffer.parse("""{"v":1,"id":"${"0123456789abcdef".repeat(2)}",
        "secret":"AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8=","ca":"${owner.authority.fingerprint}",
        "urls":["${owner.server.url}","https://mpp.example.com:8444"]}""")!!

    @Test
    fun `a phone is linked once accepted, then unlocked`() = runTest {
        owner.answers["pairing/enrol"] = """{"state":"enrolled"}"""
        owner.answers["pairing/collect"] = """{"state":"enrolled","device_id":null,"certificate":null}"""
        val enrolment = app.phone.enrol(offer(), "Pixel 9", { it })!!
        assertTrue(Regex("\\d{6}").matches(enrolment.number))
        assertFalse(app.phone.linked)
        owner.answers["pairing/collect"] =
            """{"state":"accepted","device_id":7,"certificate":${JsonPrimitive(owner.certificate(app.fakeKeys))}}"""
        enrolment.accepted()
        assertTrue(app.phone.linked)
        assertEquals(listOf(owner.server.url, "https://mpp.example.com:8444"), app.store.read()!!.urls)

        owner.answers["device/challenge"] = """{"challenge":"abc","device_id":7}"""
        owner.answers["device/unlock"] = """{"access_token":"token","expires_in":900}"""
        assertNotNull(app.phone.unlock { it })
        assertEquals(app.fakeKeys.transport.public, owner.server.clients.last().publicKey)
    }

    @Test
    fun `giving up the fingerprint sends nothing more`() = runTest {
        assertNull(app.phone.enrol(offer(), "Pixel 9") { null })
        assertTrue(owner.server.requests.isEmpty())
        owner.link(app)
        owner.answers["device/challenge"] = """{"challenge":"abc","device_id":7}"""
        assertNull(app.phone.unlock { null })
        assertEquals(0, owner.asked("device/unlock"))
    }

    @Test
    fun `a phone without a hardware vault is not linked`() {
        val phone = Phone(FakeKeys(vault = false), app.store, Dispatchers.IO)
        assertThrows(NoHardwareVault::class.java) { runBlocking { phone.enrol(offer(), "Pixel 9") { it } } }
        assertTrue(owner.server.requests.isEmpty())
    }

    @Test
    fun `a refused pairing ends the wait`() {
        owner.answers["pairing/enrol"] = """{"state":"enrolled"}"""
        owner.answers["pairing/collect"] = """{"detail":{"code":"pairing_closed","message":"Fini."}}"""
        val error = assertThrows(LinkException.Answer::class.java) {
            runBlocking { app.phone.enrol(offer(), "Pixel 9") { it }!!.accepted() }
        }
        assertEquals("pairing_closed", error.code)
        assertFalse(app.phone.linked)
    }

    @Test
    fun `the certificate renews itself near its end only, and only for this phone's key`() {
        owner.link(app, days = 50)
        app.phone.renewIfNeeded(Instant.now().minus(10, ChronoUnit.DAYS))
        assertEquals(0, owner.asked("device/renew"))
        val before = app.store.read()!!.certificate
        owner.answers["device/renew"] = """{"certificate":${JsonPrimitive(owner.certificate(FakeKeys()))},"expires_at":""}"""
        assertThrows(IllegalStateException::class.java) { app.phone.renewIfNeeded(Instant.now()) }
        assertEquals(before, app.store.read()!!.certificate)
        val next = owner.certificate(app.fakeKeys)
        owner.answers["device/renew"] = """{"certificate":${JsonPrimitive(next)},"expires_at":""}"""
        app.phone.renewIfNeeded(Instant.now())
        assertEquals(next, app.store.read()!!.certificate)
        app.phone.renewIfNeeded(Instant.now())
        assertEquals(2, owner.asked("device/renew"))
    }

    @Test
    fun `forgetting leaves nothing`() {
        owner.link(app)
        app.phone.forget()
        assertNull(app.store.read())
        assertEquals(1, app.fakeKeys.forgotten)
    }

    @Test
    fun `names keep the characters that the server accepts`() {
        assertEquals("Google Pixel 9", Phone.name("Google", "Pixel 9"))
        assertEquals("Samsung SM-S921B", Phone.name("samsung", "SM-S921B"))
        assertEquals("Nothing Phone (2)", Phone.name("Nothing", "Nothing Phone (2)"))
        assertEquals("X ab", Phone.name("x", "a<b\n"))
        assertEquals(64, Phone.name("x", "y".repeat(100)).length)
        assertEquals("Android", Phone.name("", "<>"))
    }
}
