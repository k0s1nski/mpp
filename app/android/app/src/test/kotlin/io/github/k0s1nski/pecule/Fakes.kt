package io.github.k0s1nski.pecule

import io.github.k0s1nski.pecule.link.Authority
import io.github.k0s1nski.pecule.link.FakeServer
import io.github.k0s1nski.pecule.link.newKey
import java.security.KeyPair
import java.security.PrivateKey
import java.security.Signature
import java.util.Base64

/** The Android Keystore does not exist on a plain JVM; the emulator tests use the real one. */
class FakeKeys(private val vault: Boolean = true) : Keys {
    var transport: KeyPair = newKey()
    var unlock: KeyPair = newKey()
    var forgotten = 0

    override fun create(): Boolean {
        transport = newKey()
        unlock = newKey()
        return vault
    }

    override fun transportKey(): PrivateKey = transport.private
    override fun transportPublic(): ByteArray = transport.public.encoded
    override fun unlockPublic(): ByteArray = unlock.public.encoded
    override fun unlockSignature(): Signature = Signature.getInstance("SHA256withECDSA").apply { initSign(unlock.private) }
    override fun forget() {
        forgotten++
    }
}

class TestApp : PeculeApp() {
    val fakeKeys = FakeKeys()
    override fun keys(): Keys = fakeKeys
}

/** The owner's server as the app sees it, with the answers of [answers] by the end of their path. */
class OwnerServer(vararg answers: Pair<String, String?>) : AutoCloseable {
    val answers = mutableMapOf(*answers)
    val authority = Authority("owner")
    @Volatile var expired = false
    private val key = newKey()
    val server = FakeServer(listOf(authority.issue(key.public), authority.certificate), key) { request ->
        val path = request.lineSequence().first().substringAfter("/api/v1/").substringBefore(" ").substringBefore("?")
        if (expired) FakeServer.json("""{"detail":{"code":"unauthenticated"}}""", "401 Unauthorized")
        else if (path in this.answers) this.answers[path]?.let { FakeServer.json(it, if ("\"detail\"" in it) "409 Conflict" else "200 OK") }
        else FakeServer.json("{}", "404 Not Found")
    }

    fun certificate(keys: Keys, days: Long = 365): String {
        val certificate = authority.issue((keys as FakeKeys).transport.public, server = null, days = days, forClient = true)
        return "-----BEGIN CERTIFICATE-----\n${Base64.getMimeEncoder().encodeToString(certificate.encoded)}\n-----END CERTIFICATE-----\n"
    }

    fun link(app: TestApp, days: Long = 365) =
        app.store.save(LinkStore.Link(7, certificate(app.fakeKeys, days), authority.fingerprint, listOf(server.url)))

    fun asked(path: String) = server.requests.count { "/api/v1/$path" in it.lineSequence().first() }

    override fun close() = server.close()
}
