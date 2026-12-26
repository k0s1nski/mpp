package io.github.k0s1nski.pecule.link

import java.net.URI
import java.util.Base64
import kotlinx.serialization.Serializable
import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.Json

/** What the QR code of the internal page says. The secret lives in memory only, until the phone is accepted. */
class PairingOffer private constructor(
    val id: String,
    private val secret: ByteArray,
    val authority: String,
    val urls: List<String>,
) {
    internal fun secret(): ByteArray = secret.copyOf()

    override fun toString(): String = "PairingOffer(…)"

    @Serializable
    private class Payload(val v: Int, val id: String, val secret: String, val ca: String, val urls: List<String>)

    companion object {
        private const val VERSION = 1
        private const val SECRET_BYTES = 32
        private const val MAX_URLS = 4
        private const val MAX_TEXT = 2048
        private val ID = Regex("[0-9a-f]{32}")
        private val FINGERPRINT = Regex("[0-9a-f]{64}")

        /** The offer, or null for any other QR code: nothing is ever sent to an address that is not well formed. */
        fun parse(text: String): PairingOffer? {
            if (text.length > MAX_TEXT) return null
            return try {
                val payload = Json.decodeFromString(Payload.serializer(), text)
                val secret = Base64.getUrlDecoder().decode(payload.secret)
                val urls = payload.urls.map { it.trimEnd('/') }
                val valid = payload.v == VERSION && ID.matches(payload.id) && secret.size == SECRET_BYTES &&
                    FINGERPRINT.matches(payload.ca) && urls.size in 1..MAX_URLS && urls.all(::isServerAddress)
                if (valid) PairingOffer(payload.id, secret, payload.ca, urls) else null
            } catch (_: SerializationException) {
                null
            } catch (_: IllegalArgumentException) {
                null
            }
        }

        private fun isServerAddress(url: String): Boolean {
            val uri = URI.create(url)
            return uri.scheme == "https" && !uri.host.isNullOrEmpty() && uri.rawUserInfo == null &&
                uri.rawPath.isNullOrEmpty() && uri.rawQuery == null && uri.rawFragment == null
        }
    }
}
