package io.github.k0s1nski.pecule.link

import org.junit.Assert.assertEquals
import org.junit.Test

/** Values computed by the server's own code (app/backend/tests/phone_helpers.py). */
class ProofsTest {
    private val offer = PairingOffer.parse(offerText())!!
    private val transcript = Proofs.transcript(offer, "Pixel é 9", "transport-key".toByteArray(), "unlock-key".toByteArray())

    @Test
    fun `the phone and the server sign the same bytes`() {
        assertEquals(
            "0000000c6d70702d656e726f6c2d76310000002030313233343536373839616263646566303132333435363738396162636465" +
                "660000000a506978656c20c3a920390000000d7472616e73706f72742d6b65790000000a756e6c6f636b2d6b6579",
            transcript.hex(),
        )
        assertEquals("0000000d6d70702d756e6c6f636b2d7631000000013700000003616263", Proofs.unlock(7, "abc").hex())
    }

    @Test
    fun `the proofs are the ones the server expects`() {
        assertEquals("45vs0cb7yvmDw+3NMahJNlJTUjOVRlA7LxhuekW00bc=", Proofs.enrolment(offer, transcript))
        assertEquals("C047dBrc8aFfgW66R62NyO1CnCCUEMPnu6wzBkRWPSY=", Proofs.collection(offer))
    }

    @Test
    fun `the number to compare keeps its leading zeros and reads the digest as unsigned`() {
        assertEquals("996257", Proofs.comparisonNumber(offer, transcript))
        val other = Proofs.transcript(offer, "P5", "transport-key".toByteArray(), "unlock-key".toByteArray())
        assertEquals("015312", Proofs.comparisonNumber(offer, other))
    }

    private fun ByteArray.hex() = joinToString("") { "%02x".format(it) }
}
