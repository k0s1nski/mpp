package io.github.k0s1nski.pecule.link

import java.nio.ByteBuffer
import java.util.Base64
import javax.crypto.Mac
import javax.crypto.spec.SecretKeySpec

/** The bytes that both sides sign and check. Must match app/backend/src/auth/devices.py. */
object Proofs {
    /** Length-prefixed parts under a label, so no two different inputs give the same bytes. */
    fun pack(label: String, vararg parts: ByteArray): ByteArray {
        val all = listOf(label.toByteArray(Charsets.US_ASCII), *parts)
        val buffer = ByteBuffer.allocate(all.sumOf { it.size + Int.SIZE_BYTES })
        all.forEach { buffer.putInt(it.size).put(it) }
        return buffer.array()
    }

    fun transcript(offer: PairingOffer, name: String, transportKey: ByteArray, unlockKey: ByteArray): ByteArray =
        pack("mpp-enrol-v1", offer.id.toByteArray(), name.toByteArray(), transportKey, unlockKey)

    fun enrolment(offer: PairingOffer, transcript: ByteArray): String = base64(mac(offer, transcript))

    fun collection(offer: PairingOffer): String = base64(mac(offer, pack("mpp-collect-v1", offer.id.toByteArray())))

    /** The six digits that the phone and the internal page both show. */
    fun comparisonNumber(offer: PairingOffer, transcript: ByteArray): String {
        val digest = mac(offer, pack("mpp-compare-v1", transcript))
        val number = java.lang.Long.remainderUnsigned(ByteBuffer.wrap(digest).long, COMPARISON_RANGE)
        return number.toString().padStart(COMPARISON_DIGITS, '0')
    }

    fun unlock(deviceId: Long, challenge: String): ByteArray =
        pack("mpp-unlock-v1", deviceId.toString().toByteArray(), challenge.toByteArray())

    fun base64(bytes: ByteArray): String = Base64.getEncoder().encodeToString(bytes)

    private fun mac(offer: PairingOffer, message: ByteArray): ByteArray =
        Mac.getInstance("HmacSHA256").run {
            init(SecretKeySpec(offer.secret(), "HmacSHA256"))
            doFinal(message)
        }

    private const val COMPARISON_RANGE = 1_000_000L
    private const val COMPARISON_DIGITS = 6
}
