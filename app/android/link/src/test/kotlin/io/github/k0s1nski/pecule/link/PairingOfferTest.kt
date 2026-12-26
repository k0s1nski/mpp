package io.github.k0s1nski.pecule.link

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Test

internal const val SECRET = "AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8="

internal fun offerText(
    urls: String = "\"https://192.168.1.242:8443\"", authority: String = "a".repeat(64), secret: String = SECRET,
    id: String = "0123456789abcdef".repeat(2), version: String = "1",
) = """{"v":$version,"id":"$id","secret":"$secret","ca":"$authority","urls":[$urls]}"""

class PairingOfferTest {
    @Test
    fun `a good offer keeps the addresses in order`() {
        val offer = PairingOffer.parse(offerText("\"https://192.168.1.242:8443/\",\"https://mpp.example.com:8444\""))!!
        assertEquals(listOf("https://192.168.1.242:8443", "https://mpp.example.com:8444"), offer.urls)
        assertFalse(SECRET in offer.toString())
        assertNotNull(PairingOffer.parse(offerText("\"https://[fd00::1]:8443\"")))
    }

    @Test
    fun `anything else is not an offer`() {
        val refused = listOf(
            "", "https://example.com", "{}", "[1]", "null", "x".repeat(5000), offerText(version = "2"),
            offerText(id = "0123"), offerText(secret = "c2hvcnQ="), offerText(secret = "***"), offerText(authority = "zz"),
            offerText(urls = ""), offerText(urls = "\"http://192.168.1.242:8443\""),
            offerText(urls = "\"https://owner:pw@192.168.1.242\""), offerText(urls = "\"https://a/b\""),
            offerText(urls = "\"https://a?b=c\""), offerText(urls = "\"https://a#b\""), offerText(urls = "\"https://\""),
            offerText(urls = "\"https://a b\""), offerText(urls = List(5) { "\"https://a\"" }.joinToString(",")),
        )
        refused.forEach { assertNull(it.take(80), PairingOffer.parse(it)) }
    }
}
