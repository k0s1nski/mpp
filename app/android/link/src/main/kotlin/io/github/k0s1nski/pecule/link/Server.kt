package io.github.k0s1nski.pecule.link

import kotlinx.serialization.builtins.ListSerializer
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/** What the phone may ask, by moment of its life: before it is accepted, locked, then unlocked. */
class PairingServer(private val offer: PairingOffer) {
    // At home only: the outside address refuses pairings and counts them as attempts.
    private val link = ServerLink(offer.urls.take(1), offer.authority, null)

    fun enrol(name: String, transcript: ByteArray, transportKey: ByteArray, unlockKey: ByteArray,
              transportSignature: ByteArray, unlockSignature: ByteArray) {
        link.post("pairing/enrol", buildJsonObject {
            put("pairing_id", offer.id)
            put("device_name", name)
            put("transport_key", Proofs.base64(transportKey))
            put("unlock_key", Proofs.base64(unlockKey))
            put("proof", Proofs.enrolment(offer, transcript))
            put("transport_signature", Proofs.base64(transportSignature))
            put("unlock_signature", Proofs.base64(unlockSignature))
        })
    }

    /** Null until the owner accepts the phone on the internal page. */
    fun collect(): Acceptance? {
        val answer = link.post("pairing/collect", buildJsonObject {
            put("pairing_id", offer.id)
            put("proof", Proofs.collection(offer))
        }, Collected.serializer())
        val device = answer.deviceId
        val certificate = answer.certificate
        return if (answer.state == "accepted" && device != null && certificate != null) Acceptance(device, certificate) else null
    }
}

class Acceptance(val deviceId: Long, val certificate: String)

class LockedServer(private val link: ServerLink) {
    fun challenge(): Challenge = link.post("device/challenge", EMPTY, Challenge.serializer())

    fun unlock(challenge: Challenge, signature: ByteArray): OpenServer {
        val access = link.post("device/unlock", buildJsonObject {
            put("challenge", challenge.challenge)
            put("signature", Proofs.base64(signature))
        }, Access.serializer())
        return OpenServer(link, access.token)
    }

    /** Refused attempts of the last week; no amount, so a locked phone may read them. */
    fun alerts(): List<Attempt> = link.get("device/alerts", Attempts.serializer()).items

    /** A new certificate for the same key. The server refuses until 60 days before the end. */
    fun renew(transportKey: ByteArray): String =
        link.post("device/renew", buildJsonObject { put("transport_key", Proofs.base64(transportKey)) },
            Renewed.serializer()).certificate

    fun lock() = link.post("device/lock", EMPTY)

    fun networkMayHaveChanged() = link.networkMayHaveChanged()

    private companion object {
        val EMPTY = buildJsonObject {}
    }
}

/** Reads the owner's data. The token stays in memory and is worth nothing on another phone. */
class OpenServer internal constructor(private val link: ServerLink, private val token: String) {
    fun portfolio(): Portfolio = link.get("portfolio", Portfolio.serializer(), token = token)

    fun history(days: Int): History =
        link.get("accounts/history", History.serializer(), mapOf("days" to days.toString()), token)

    fun accounts(): List<Account> = link.get("accounts", ListSerializer(Account.serializer()), token = token)

    fun balances(): List<Balance> = link.get("accounts/balances", ListSerializer(Balance.serializer()), token = token)

    fun categories(): List<Category> = link.get("categories", ListSerializer(Category.serializer()), token = token)

    fun movements(from: String, to: String): List<Movement> = link.get("cash-movements",
        ListSerializer(Movement.serializer()), mapOf("date_from" to from, "date_to" to to, "limit" to "1000"), token)

    fun month(month: String): MonthSummary =
        link.get("cash-movements/summary", MonthSummary.serializer(), mapOf("month" to month), token)

    fun todo(): Todo = link.get("todo", Todo.serializer(), token = token)

    override fun toString(): String = "OpenServer(…)"
}
