package io.github.k0s1nski.pecule.link

import java.security.GeneralSecurityException
import java.security.MessageDigest
import java.security.cert.CertPathValidator
import java.security.cert.CertificateException
import java.security.cert.CertificateFactory
import java.security.cert.CertificateParsingException
import java.security.cert.PKIXParameters
import java.security.cert.TrustAnchor
import java.security.cert.X509Certificate
import javax.net.ssl.HostnameVerifier
import javax.net.ssl.SSLPeerUnverifiedException
import javax.net.ssl.SSLSession
import javax.net.ssl.X509TrustManager

/** The connection reached something that is not the owner's cluster: a relay, another device, a false server. */
class ImpostorException(message: String, cause: Throwable? = null) : CertificateException(message, cause)

/**
 * Trusts one authority, the one whose fingerprint was in the QR code, and none of the phone's public ones.
 *
 * Only the gateway in the cluster holds a certificate from that authority, so a proxy that would open the
 * tunnel fails the handshake, even with a certificate that a browser accepts (ADR 0031).
 */
class ServerIdentity(private val authority: String) : X509TrustManager, HostnameVerifier {

    override fun checkServerTrusted(chain: Array<X509Certificate>, authType: String) {
        val anchor = chain.firstOrNull { fingerprint(it) == authority }
            ?: throw impostor("The server is not signed by the owner's authority.")
        val leaf = chain.first()
        if (leaf == anchor || SERVER_NAME !in names(leaf)) throw impostor("Not the gateway's certificate.")
        try {
            val parameters = PKIXParameters(setOf(TrustAnchor(anchor, null))).apply { isRevocationEnabled = false }
            val path = CertificateFactory.getInstance("X.509").generateCertPath(listOf(leaf))
            CertPathValidator.getInstance("PKIX").validate(path, parameters)
        } catch (error: GeneralSecurityException) {
            throw impostor("The server's certificate is not valid.", error)
        }
        if (leaf.extendedKeyUsage?.contains(SERVER_AUTH) == false) throw impostor("Not a server certificate.")
    }

    override fun checkClientTrusted(chain: Array<X509Certificate>, authType: String): Unit =
        throw CertificateException("This app never accepts clients.")

    override fun getAcceptedIssuers(): Array<X509Certificate> = emptyArray()

    /** The address may change (home, outside, another name): the certificate names the gateway, not the address. */
    override fun verify(hostname: String, session: SSLSession): Boolean = try {
        SERVER_NAME in names(session.peerCertificates.first() as X509Certificate)
    } catch (_: SSLPeerUnverifiedException) {
        false
    }

    /** Declared as what the TLS library expects, which SonarQube looks for before it accepts a trust manager. */
    private fun impostor(message: String, cause: Throwable? = null): CertificateException =
        ImpostorException(message, cause)

    private fun names(certificate: X509Certificate): List<Any?> = try {
        certificate.subjectAlternativeNames.orEmpty().filter { it[0] == DNS_NAME }.map { it[1] }
    } catch (_: CertificateParsingException) {
        emptyList()
    }

    companion object {
        const val SERVER_NAME = "gateway.mpp.internal"
        private const val DNS_NAME = 2
        private const val SERVER_AUTH = "1.3.6.1.5.5.7.3.1"

        fun fingerprint(certificate: X509Certificate): String =
            MessageDigest.getInstance("SHA-256").digest(certificate.encoded).joinToString("") { "%02x".format(it) }
    }
}
