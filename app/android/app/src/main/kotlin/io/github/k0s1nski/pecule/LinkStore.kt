package io.github.k0s1nski.pecule

import android.content.Context
import androidx.core.content.edit

/** Where the server is and who this phone is. No secret, no token, no amount: the keys are in the Keystore. */
class LinkStore(context: Context) {
    private val saved = context.getSharedPreferences("link", Context.MODE_PRIVATE)

    data class Link(val deviceId: Long, val certificate: String, val authority: String, val urls: List<String>)

    fun read(): Link? {
        val certificate = saved.getString(CERTIFICATE, null) ?: return null
        val authority = saved.getString(AUTHORITY, null) ?: return null
        val urls = saved.getString(URLS, null)?.lines() ?: return null
        return Link(saved.getLong(DEVICE, 0), certificate, authority, urls)
    }

    fun save(link: Link) = saved.edit(commit = true) {
        putLong(DEVICE, link.deviceId)
        putString(CERTIFICATE, link.certificate)
        putString(AUTHORITY, link.authority)
        putString(URLS, link.urls.joinToString("\n"))
    }

    /** The end of the last attempt already announced; null until the first check. */
    var announcedUntil: String?
        get() = saved.getString(ANNOUNCED, null)
        set(value) = saved.edit(commit = true) { putString(ANNOUNCED, value) }

    fun clear() = saved.edit(commit = true) { clear() }

    private companion object {
        const val DEVICE = "device"
        const val CERTIFICATE = "certificate"
        const val AUTHORITY = "authority"
        const val URLS = "urls"
        const val ANNOUNCED = "announced_until"
    }
}
