package io.github.k0s1nski.pecule.link

import java.net.ServerSocket
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test

class ServerLinkTest {
    private val owner = Authority("owner")
    private val stranger = Authority("stranger")
    private val key = newKey()
    private val open = mutableListOf<AutoCloseable>()

    @After
    fun close() = open.forEach { it.close() }

    private fun server(authority: Authority = owner, protocol: String = "TLSv1.3", name: String? = ServerIdentity.SERVER_NAME,
                       days: Long = 30, forClient: Boolean = false,
                       answer: (String) -> String? = { FakeServer.json(ALERTS) }) =
        FakeServer(listOf(authority.issue(key.public, name, days, forClient), authority.certificate), key, protocol, answer = answer)
            .also { open += it }

    private fun link(vararg urls: String, identity: PhoneIdentity? = null) =
        ServerLink(urls.toList(), owner.fingerprint, identity)

    private fun alerts(link: ServerLink) = LockedServer(link).alerts()

    @Test
    fun `the owner's server is read, and sees the phone's certificate`() {
        val phone = newKey()
        val certificate = owner.issue(phone.public, server = null, forClient = true)
        val server = server()
        assertEquals("203.0.113.7", alerts(link(server.url, identity = PhoneIdentity(phone.private, certificate))).single().address)
        assertEquals(listOf(certificate), server.clients)
    }

    @Test
    fun `an impostor receives nothing`() {
        val impostors = listOf(
            server(stranger), server(name = "mpp.example.com"), server(name = null), server(days = -1),
            server(forClient = true),
            // The real authority is shown, but it did not sign this server.
            FakeServer(listOf(stranger.issue(key.public), owner.certificate), key) { FakeServer.json(ALERTS) }.also { open += it },
            // The authority itself is public: showing it alone proves nothing.
            FakeServer(listOf(owner.certificate), key) { FakeServer.json(ALERTS) }.also { open += it },
        )
        impostors.forEachIndexed { index, server ->
            assertThrows("impostor $index", LinkException.Impostor::class.java) { alerts(link(server.url)) }
            assertTrue(server.requests.isEmpty())
            assertTrue(server.clients.isEmpty())
        }
    }

    @Test
    fun `nothing below TLS 1_3`() {
        val old = server(protocol = "TLSv1.2")
        assertThrows(LinkException.Unreachable::class.java) { alerts(link(old.url)) }
        assertTrue(old.requests.isEmpty())
    }

    @Test
    fun `the outside address is used when home does not answer or is somebody else's`() {
        val closed = ServerSocket(0).use { "https://127.0.0.1:${it.localPort}" }
        val foreign = server(stranger)
        val outside = server()
        assertEquals(1, alerts(link(closed, outside.url)).size)
        val away = link(foreign.url, outside.url)
        assertEquals(1, alerts(away).size)
        assertEquals(1, alerts(away).size)
        assertEquals(3, outside.requests.size)
    }

    @Test
    fun `home first again after a change of network`() {
        val port = ServerSocket(0).use { it.localPort }
        val outside = server()
        val link = link("https://127.0.0.1:$port", outside.url)
        alerts(link)
        val home = FakeServer(listOf(owner.issue(key.public), owner.certificate), key, port = port) { FakeServer.json(ALERTS) }
            .also { open += it }
        alerts(link)
        assertEquals(0 to 2, home.requests.size to outside.requests.size)
        link.networkMayHaveChanged()
        alerts(link)
        assertEquals(1 to 2, home.requests.size to outside.requests.size)
    }

    @Test
    fun `a closed door is not tried again elsewhere`() {
        val closed = server(answer = { null })
        val outside = server()
        assertThrows(LinkException.Refused::class.java) { alerts(link(closed.url, outside.url)) }
        assertTrue(outside.requests.isEmpty())
    }

    @Test
    fun `an unreachable server is said so`() {
        val closed = ServerSocket(0).use { "https://127.0.0.1:${it.localPort}" }
        assertThrows(LinkException.Unreachable::class.java) { alerts(link(closed)) }
    }

    @Test
    fun `errors keep the server's words`() {
        val body = """{"detail":{"code":"pairing_closed","message":"Cet appairage est terminé."}}"""
        val refused = server(answer = { FakeServer.json(body, "409 Conflict") })
        val error = assertThrows(LinkException.Answer::class.java) { alerts(link(refused.url)) }
        assertEquals(Triple(409, "pairing_closed", "Cet appairage est terminé."), Triple(error.status, error.code, error.text))
        val busy = server(answer = { FakeServer.json("<html>", "429 Too Many Requests") })
        assertEquals(429, assertThrows(LinkException.Answer::class.java) { alerts(link(busy.url)) }.status)
        val odd = server(answer = { FakeServer.json("""{"items":[{"id":"x"}]}""") })
        assertEquals("unreadable", assertThrows(LinkException.Answer::class.java) { alerts(link(odd.url)) }.code)
    }

    @Test
    fun `a redirection is not followed`() {
        val target = server()
        val redirecting = server(answer = { "HTTP/1.1 302 Found\r\nLocation: ${target.url}/\r\nContent-Length: 0\r\n\r\n" })
        assertEquals(302, assertThrows(LinkException.Answer::class.java) { alerts(link(redirecting.url)) }.status)
        assertTrue(target.requests.isEmpty())
    }

    @Test
    fun `an answer without end is given up`() {
        val huge = server(answer = { FakeServer.json("x".repeat(9 * 1024 * 1024)) })
        assertEquals("too_large", assertThrows(LinkException.Answer::class.java) { alerts(link(huge.url)) }.code)
    }

    @Test
    fun `the token goes with each read and its end locks the app`() {
        val server = server(answer = { request ->
            when {
                "device/unlock" in request -> FakeServer.json("""{"access_token":"t0ken","expires_in":900}""")
                "device/challenge" in request -> FakeServer.json("""{"challenge":"abc","device_id":7}""")
                else -> FakeServer.json("""{"detail":{"code":"unauthenticated","message":"Connexion requise."}}""", "401 Unauthorized")
            }
        })
        val locked = LockedServer(link(server.url))
        val opened = locked.unlock(locked.challenge(), ByteArray(70))
        assertThrows(LinkException.Locked::class.java) { opened.portfolio() }
        assertTrue("Authorization: Bearer t0ken" in server.requests.last())
        assertFalse("t0ken" in opened.toString())
    }

    private companion object {
        const val ALERTS = """{"items":[{"id":1,"address":"203.0.113.7","kind":"no_certificate","label":"Scan","zone":"edge",
            "count":3,"first_at":"2026-12-26T10:00:00+00:00","last_at":"2026-12-26T10:05:00+00:00","new_field":1}]}"""
    }
}
