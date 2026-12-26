package io.github.k0s1nski.pecule

import io.github.k0s1nski.pecule.link.Acceptance
import io.github.k0s1nski.pecule.link.LockedServer
import io.github.k0s1nski.pecule.link.OpenServer
import io.github.k0s1nski.pecule.link.PairingOffer
import io.github.k0s1nski.pecule.link.PairingServer
import io.github.k0s1nski.pecule.link.PhoneIdentity
import io.github.k0s1nski.pecule.link.Proofs
import io.github.k0s1nski.pecule.link.ServerLink
import java.security.Signature
import java.time.Instant
import java.time.temporal.ChronoUnit
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext

/** Asks for a fingerprint or a face; null when the owner gives up. */
fun interface Biometrics {
    suspend fun confirm(signature: Signature): Signature?
}

class NoHardwareVault : Exception()

/** This phone's link with the server, from the QR code to its end. */
class Phone(private val keys: Keys, private val store: LinkStore, private val io: CoroutineDispatcher) {
    private var server: LockedServer? = null

    val linked: Boolean get() = store.read() != null

    val certificateEnd: Instant?
        get() = store.read()?.let { PhoneIdentity.certificate(it.certificate).notAfter.toInstant() }

    /** Null when the owner gave up. Otherwise the number to compare, then [Enrolment.accepted] waits for the page. */
    suspend fun enrol(offer: PairingOffer, name: String, biometrics: Biometrics): Enrolment? {
        withContext(io) { if (!keys.create()) throw NoHardwareVault() }
        val transcript = withContext(io) { Proofs.transcript(offer, name, keys.transportPublic(), keys.unlockPublic()) }
        val confirmed = biometrics.confirm(withContext(io) { keys.unlockSignature() }) ?: return null
        val pairing = PairingServer(offer)
        withContext(io) {
            pairing.enrol(name, transcript, keys.transportPublic(), keys.unlockPublic(),
                keys.transportKey().sign(transcript), confirmed.apply { update(transcript) }.sign())
        }
        return Enrolment(Proofs.comparisonNumber(offer, transcript), offer, pairing)
    }

    inner class Enrolment(val number: String, private val offer: PairingOffer, private val pairing: PairingServer) {
        suspend fun accepted() {
            var acceptance: Acceptance? = null
            while (acceptance == null) {
                delay(POLL_MILLIS)
                acceptance = withContext(io) { pairing.collect() }
            }
            withContext(io) {
                store.save(LinkStore.Link(acceptance.deviceId, acceptance.certificate, offer.authority, offer.urls))
            }
            forgetConnections()
        }
    }

    /** Null when the owner gave up. */
    suspend fun unlock(biometrics: Biometrics): OpenServer? {
        val server = server()
        val challenge = withContext(io) { server.challenge() }
        val confirmed = biometrics.confirm(withContext(io) { keys.unlockSignature() }) ?: return null
        return withContext(io) {
            confirmed.update(Proofs.unlock(challenge.deviceId, challenge.challenge))
            server.unlock(challenge, confirmed.sign())
        }
    }

    /** Works while the phone is locked: the certificate alone is enough for alerts and for its own renewal. */
    fun server(): LockedServer = synchronized(this) {
        server ?: run {
            val link = checkNotNull(store.read())
            val identity = PhoneIdentity(keys.transportKey(), PhoneIdentity.certificate(link.certificate))
            LockedServer(ServerLink(link.urls, link.authority, identity)).also { server = it }
        }
    }

    /** Called by the regular check: a phone switched on once in two months stays linked. */
    fun renewIfNeeded(now: Instant) {
        val end = certificateEnd ?: return
        if (now.isBefore(end.minus(RENEW_DAYS, ChronoUnit.DAYS))) return
        val certificate = server().renew(keys.transportPublic())
        // Kept only if it is for this phone's key: a bad answer must not cut the link.
        check(PhoneIdentity.certificate(certificate).publicKey.encoded.contentEquals(keys.transportPublic()))
        store.save(checkNotNull(store.read()).copy(certificate = certificate))
        forgetConnections()
    }

    fun networkMayHaveChanged() {
        synchronized(this) { server }?.networkMayHaveChanged()
    }

    fun forget() {
        forgetConnections()
        store.clear()
        keys.forget()
    }

    private fun forgetConnections() = synchronized(this) { server = null }

    companion object {
        const val POLL_MILLIS = 2_000L
        // Just under the server's 60 days, so that the two clocks need not agree.
        const val RENEW_DAYS = 58L
        private const val MAX_NAME = 64

        /** The characters that the server accepts in a phone's name. */
        fun name(manufacturer: String, model: String): String {
            val full = if (model.startsWith(manufacturer, ignoreCase = true)) model else "$manufacturer $model"
            val clean = full.replaceFirstChar(Char::uppercase).filter { it.isLetterOrDigit() || it in " .()+'-_" }
            return clean.trim().take(MAX_NAME).ifEmpty { "Android" }
        }
    }
}
