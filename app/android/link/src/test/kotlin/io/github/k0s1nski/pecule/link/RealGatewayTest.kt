package io.github.k0s1nski.pecule.link

import java.net.Socket
import java.security.KeyPair
import java.security.Signature
import java.time.LocalDate
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Test

/**
 * The whole life of a phone against the chart's nginx and the real API. Run by `make android-link-test`, which
 * starts them (app/backend/tests/android_harness.py) and fails if this test did not reach its end.
 */
class RealGatewayTest {
    private val harness = System.getenv("PECULE_HARNESS").orEmpty()

    private fun ask(command: String): String = Socket(harness.substringBefore(":"), harness.substringAfter(":").toInt()).use {
        it.outputStream.write("$command\n".toByteArray())
        it.inputStream.bufferedReader().readLine()
    }

    private fun KeyPair.sign(message: ByteArray): ByteArray = Signature.getInstance("SHA256withECDSA").run {
        initSign(private)
        update(message)
        sign()
    }

    @Test
    fun `a phone is linked, unlocked, read, renewed and revoked`() {
        assumeTrue(harness.isNotEmpty())
        val transport = newKey()
        val unlocker = newKey()
        val offer = PairingOffer.parse(ask("qr"))!!
        assertEquals(2, offer.urls.size)
        val pairing = PairingServer(offer)
        val transcript = Proofs.transcript(offer, "Pixel de test", transport.public.encoded, unlocker.public.encoded)
        pairing.enrol("Pixel de test", transcript, transport.public.encoded, unlocker.public.encoded,
            transport.sign(transcript), unlocker.sign(transcript))
        assertNull(pairing.collect())
        assertEquals("ok", ask("accept ${Proofs.comparisonNumber(offer, transcript)}"))
        val accepted = pairing.collect()!!
        val identity = PhoneIdentity(transport.private, PhoneIdentity.certificate(accepted.certificate))

        // At home, then outside through the edge's relay of encrypted bytes.
        listOf(offer.urls, offer.urls.drop(1)).forEach { urls ->
            val locked = LockedServer(ServerLink(urls, offer.authority, identity))
            val challenge = locked.challenge()
            assertEquals(accepted.deviceId, challenge.deviceId)
            val open = locked.unlock(challenge, unlocker.sign(Proofs.unlock(challenge.deviceId, challenge.challenge)))
            read(open)
            locked.lock()
            assertThrows(LinkException.Locked::class.java) { open.portfolio() }
            val early = assertThrows(LinkException.Answer::class.java) { locked.renew(transport.public.encoded) }
            assertEquals("too_early", early.code)
        }

        val stranger = LockedServer(ServerLink(offer.urls, offer.authority, null))
        assertThrows(LinkException.Refused::class.java) { stranger.challenge() }
        val locked = LockedServer(ServerLink(offer.urls, offer.authority, identity))
        assertTrue(locked.alerts().any { it.kind == "no_certificate" })
        val wrong = assertThrows(LinkException.Answer::class.java) {
            locked.unlock(locked.challenge(), transport.sign("anything".toByteArray()))
        }
        assertEquals("invalid_proof", wrong.code)

        assertEquals("ok", ask("near_end"))
        val renewed = PhoneIdentity.certificate(locked.renew(transport.public.encoded))
        assertTrue(renewed.serialNumber != identity.certificate.serialNumber)
        assertTrue(LockedServer(ServerLink(offer.urls, offer.authority, PhoneIdentity(transport.private, renewed)))
            .alerts().isNotEmpty())

        assertEquals("ok", ask("revoke ${accepted.deviceId}"))
        assertThrows(LinkException.Refused::class.java) { locked.challenge() }
        assertEquals("ok", ask("finished"))
    }

    private fun read(open: OpenServer) {
        val today = LocalDate.now()
        assertTrue(open.accounts().isNotEmpty())
        assertTrue(open.portfolio().netWorth.signum() > 0)
        assertTrue(open.balances().isNotEmpty())
        assertTrue(open.history(30).netWorth.isNotEmpty())
        assertTrue(open.categories().isNotEmpty())
        assertEquals("Boulangerie", open.movements(today.withDayOfMonth(1).toString(), today.toString()).single().label)
        assertTrue(open.month(today.toString().take(7)).spending.signum() < 0)
        open.todo()
    }
}
