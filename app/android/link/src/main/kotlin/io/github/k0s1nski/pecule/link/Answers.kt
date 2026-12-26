package io.github.k0s1nski.pecule.link

import java.math.BigDecimal
import kotlinx.serialization.KSerializer
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.descriptors.PrimitiveKind
import kotlinx.serialization.descriptors.PrimitiveSerialDescriptor
import kotlinx.serialization.encoding.Decoder
import kotlinx.serialization.encoding.Encoder

/** Amounts travel as exact decimal strings and are never turned into floating point numbers. */
object AmountSerializer : KSerializer<BigDecimal> {
    override val descriptor = PrimitiveSerialDescriptor("Amount", PrimitiveKind.STRING)

    override fun deserialize(decoder: Decoder): BigDecimal = BigDecimal(decoder.decodeString())

    override fun serialize(encoder: Encoder, value: BigDecimal) = encoder.encodeString(value.toPlainString())
}

typealias Amount = @Serializable(with = AmountSerializer::class) BigDecimal

@Serializable
internal class Collected(val state: String, @SerialName("device_id") val deviceId: Long?, val certificate: String?)

@Serializable
class Challenge(val challenge: String, @SerialName("device_id") val deviceId: Long)

@Serializable
internal class Access(@SerialName("access_token") val token: String)

@Serializable
internal class Renewed(val certificate: String)

@Serializable
internal class Attempts(val items: List<Attempt>)

@Serializable
data class Attempt(
    val id: Long, val address: String, val kind: String, val label: String, val count: Int,
    @SerialName("first_at") val firstAt: String, @SerialName("last_at") val lastAt: String,
)

@Serializable
data class Portfolio(
    val positions: List<Position>, val totals: Totals, val groups: List<Group>,
    @SerialName("net_worth") val netWorth: Amount,
    @SerialName("net_worth_incomplete") val netWorthIncomplete: Boolean,
)

@Serializable
data class Totals(val value: Amount, val invested: Amount, val unrealised: Amount, val dividends: Amount, val incomplete: Boolean)

@Serializable
data class Group(
    val id: Long?, val name: String, @SerialName("in_net_worth") val inNetWorth: Boolean, val amount: Amount,
    val incomplete: Boolean,
)

@Serializable
data class Position(
    @SerialName("account_id") val accountId: Long, @SerialName("instrument_id") val instrumentId: Long,
    val symbol: String, val name: String, val quantity: Amount, val pmp: Amount?, val price: Amount?,
    @SerialName("price_date") val priceDate: String?, val value: Amount?,
    @SerialName("value_is_estimate") val estimate: Boolean, val unrealised: Amount?, val missing: String?,
)

@Serializable
data class History(@SerialName("net_worth") val netWorth: List<Point>, val incomplete: Boolean)

@Serializable
data class Point(val date: String, val amount: Amount, val estimated: Boolean)

@Serializable
data class Account(
    val id: Long, val name: String, val kind: String, val broker: String,
    @SerialName("asset_group_id") val groupId: Long?, @SerialName("parent_account_id") val parentId: Long?,
    @SerialName("closed_on") val closedOn: String?,
)

@Serializable
data class Balance(@SerialName("account_id") val accountId: Long, val amount: Amount?,
                   @SerialName("reported_on") val reportedOn: String?)

@Serializable
data class Category(val id: Long, val name: String)

@Serializable
data class Movement(
    val id: Long, @SerialName("account_id") val accountId: Long, @SerialName("booking_date") val date: String,
    val amount: Amount, val currency: String, val label: String?, val counterparty: String?,
    @SerialName("category_id") val categoryId: Long?,
)

@Serializable
data class MonthSummary(val month: String, val income: Amount, val spending: Amount, val categories: List<CategoryLine>)

@Serializable
data class CategoryLine(@SerialName("category_id") val id: Long?, val name: String?,
                        @SerialName("is_transfer") val isTransfer: Boolean, val amount: Amount, val limit: Amount?)

@Serializable
data class Todo(val freshness: Freshness, val items: List<TodoItem>)

@Serializable
data class Freshness(@SerialName("collected_at") val collectedAt: String?, val stale: Boolean)

@Serializable
data class TodoItem(val code: String, val severity: String, val title: String, val detail: String)
