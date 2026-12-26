package io.github.k0s1nski.pecule.link

import java.io.ByteArrayInputStream
import java.net.Socket
import java.security.Principal
import java.security.PrivateKey
import java.security.cert.CertificateFactory
import java.security.cert.X509Certificate
import javax.net.ssl.SSLEngine
import javax.net.ssl.X509ExtendedKeyManager

/** The certificate given by the server when the phone was accepted, with the key that never leaves the phone. */
class PhoneIdentity(private val key: PrivateKey, val certificate: X509Certificate) : X509ExtendedKeyManager() {

    override fun chooseClientAlias(types: Array<out String>?, issuers: Array<out Principal>?, socket: Socket?) = ALIAS

    override fun chooseEngineClientAlias(types: Array<out String>?, issuers: Array<out Principal>?, engine: SSLEngine?) =
        ALIAS

    override fun getClientAliases(type: String?, issuers: Array<out Principal>?): Array<String> = arrayOf(ALIAS)

    override fun getCertificateChain(alias: String?): Array<X509Certificate> = arrayOf(certificate)

    override fun getPrivateKey(alias: String?): PrivateKey = key

    override fun getServerAliases(type: String?, issuers: Array<out Principal>?): Array<String>? = null

    override fun chooseServerAlias(type: String?, issuers: Array<out Principal>?, socket: Socket?): String? = null

    companion object {
        private const val ALIAS = "phone"

        fun certificate(pem: String): X509Certificate =
            CertificateFactory.getInstance("X.509").generateCertificate(ByteArrayInputStream(pem.toByteArray()))
                as X509Certificate
    }
}
