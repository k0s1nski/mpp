package io.github.k0s1nski.pecule.ui

import com.google.zxing.BarcodeFormat
import com.google.zxing.qrcode.QRCodeWriter
import java.math.BigDecimal
import java.time.YearMonth
import java.time.ZoneId
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class WordsTest {
    @Test
    fun `amounts read like in France`() {
        assertEquals("1 234,50 €".replace(' ', '\u00A0'), Words.amount(BigDecimal("1234.5")))
        assertEquals("−1 235 €".replace(' ', '\u00A0'), Words.rounded(BigDecimal("-1234.5")))
        assertEquals("+3,00\u00A0€", Words.signed(BigDecimal("3")))
        assertEquals("0,00\u00A0€", Words.signed(BigDecimal.ZERO))
        assertEquals("12,3457", Words.quantity(BigDecimal("12.345678")))
        assertEquals("1,00\u00A0€", Words.amount(BigDecimal.ONE, "???"))
        // Exact decimals: a float would show …992,00.
        assertEquals("90 071 992 547 409 931,07 €".replace(' ', '\u00A0'), Words.amount(BigDecimal("90071992547409931.07")))
    }

    @Test
    fun `dates read like in France`() {
        assertEquals("Samedi 26 décembre", Words.weekday("2026-12-26"))
        assertEquals("26 déc. 2026", Words.day("2026-12-26"))
        assertEquals("Décembre 2026", Words.month(YearMonth.of(2026, 12)))
        assertEquals("26 déc. à 18:45", Words.moment("2026-12-26T17:45:00.123+00:00", ZoneId.of("Europe/Paris")))
    }

    @Test
    fun `the scanner reads a QR code with a padded row, and nothing in noise`() {
        val text = "x".repeat(300)
        val size = 400
        val stride = 448
        val code = QRCodeWriter().encode(text, BarcodeFormat.QR_CODE, size, size)
        val frame = ByteArray(stride * size) { if (it % stride < size && code[it % stride, it / stride]) 20 else 230.toByte() }
        val reader = QrReader {}
        assertEquals(text, reader.read(frame, stride, size, size))
        assertNull(reader.read(ByteArray(stride * size) { (it * 31 % 251).toByte() }, stride, size, size))
    }
}
