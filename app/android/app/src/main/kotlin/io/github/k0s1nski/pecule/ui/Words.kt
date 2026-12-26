package io.github.k0s1nski.pecule.ui

import java.math.BigDecimal
import java.math.RoundingMode
import java.text.NumberFormat
import java.time.LocalDate
import java.time.OffsetDateTime
import java.time.YearMonth
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Currency
import java.util.Locale

/** Amounts and dates as French readers write them. */
object Words {
    private const val NARROW_SPACE = '\u202F'
    private const val SPACE = '\u00A0'
    private const val MINUS = '\u2212'
    private const val QUANTITY_DIGITS = 4
    private val DAY = DateTimeFormatter.ofPattern("d MMM yyyy", Locale.FRANCE)
    private val WEEKDAY = DateTimeFormatter.ofPattern("EEEE d MMMM", Locale.FRANCE)
    private val MOMENT = DateTimeFormatter.ofPattern("d MMM 'à' HH:mm", Locale.FRANCE)
    private val MONTH = DateTimeFormatter.ofPattern("MMMM yyyy", Locale.FRANCE)

    fun amount(value: BigDecimal, currency: String = "EUR"): String =
        NumberFormat.getCurrencyInstance(Locale.FRANCE).apply { this.currency = known(currency) }.format(value).readable()

    /** No cents: for the large figures. */
    fun rounded(value: BigDecimal): String = NumberFormat.getCurrencyInstance(Locale.FRANCE).apply {
        maximumFractionDigits = 0
        roundingMode = RoundingMode.HALF_UP
    }.format(value).readable()

    fun signed(value: BigDecimal, currency: String = "EUR"): String =
        (if (value.signum() > 0) "+" else "") + amount(value, currency)

    fun quantity(value: BigDecimal): String = NumberFormat.getNumberInstance(Locale.FRANCE).apply {
        maximumFractionDigits = QUANTITY_DIGITS
    }.format(value).readable()

    fun day(iso: String): String = LocalDate.parse(iso).format(DAY)

    fun weekday(iso: String): String = LocalDate.parse(iso).format(WEEKDAY).replaceFirstChar(Char::uppercase)

    fun moment(iso: String, zone: ZoneId = ZoneId.systemDefault()): String =
        OffsetDateTime.parse(iso).atZoneSameInstant(zone).format(MOMENT)

    fun month(month: YearMonth): String = month.format(MONTH).replaceFirstChar(Char::uppercase)

    private fun known(code: String): Currency = try {
        Currency.getInstance(code)
    } catch (_: IllegalArgumentException) {
        Currency.getInstance("EUR")
    }

    // The font of the app has no narrow space; the real minus sign lines up with the digits.
    private fun String.readable() = replace(NARROW_SPACE, SPACE).replace('-', MINUS)
}
