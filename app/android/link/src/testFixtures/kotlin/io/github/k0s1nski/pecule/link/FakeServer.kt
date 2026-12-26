package io.github.k0s1nski.pecule.link

import java.math.BigInteger
import java.net.InetAddress
import java.net.Socket
import java.security.KeyPair
import java.security.KeyPairGenerator
import java.security.Principal
import java.security.PrivateKey
import java.security.PublicKey
import java.security.cert.X509Certificate
import java.security.spec.ECGenParameterSpec
import java.time.Instant
import java.time.temporal.ChronoUnit
import java.util.Date
import java.util.concurrent.CopyOnWriteArrayList
import javax.net.ssl.SSLContext
import javax.net.ssl.SSLException
import javax.net.ssl.SSLServerSocket
import javax.net.ssl.SSLSocket
import javax.net.ssl.X509ExtendedKeyManager
import javax.net.ssl.X509TrustManager
import kotlin.concurrent.thread
import org.bouncycastle.asn1.x500.X500Name
import org.bouncycastle.asn1.x509.BasicConstraints
import org.bouncycastle.asn1.x509.ExtendedKeyUsage
import org.bouncycastle.asn1.x509.Extension
import org.bouncycastle.asn1.x509.GeneralName
import org.bouncycastle.asn1.x509.GeneralNames
import org.bouncycastle.asn1.x509.KeyPurposeId
import org.bouncycastle.cert.jcajce.JcaX509CertificateConverter
import org.bouncycastle.cert.jcajce.JcaX509v3CertificateBuilder
import org.bouncycastle.operator.jcajce.JcaContentSignerBuilder

fun newKey(): KeyPair = KeyPairGenerator.getInstance("EC").run {
    initialize(ECGenParameterSpec("secp256r1"))
    generateKeyPair()
}

/** A small certificate authority: the owner's, or somebody else's. */
class Authority(name: String) {
    private val key = newKey()
    private val subject = X500Name("CN=$name")
    val certificate: X509Certificate = build(subject, key.public, days = 3650) {
        addExtension(Extension.basicConstraints, true, BasicConstraints(0))
    }
    val fingerprint = ServerIdentity.fingerprint(certificate)

    fun issue(owner: PublicKey, server: String? = ServerIdentity.SERVER_NAME, days: Long = 30,
              forClient: Boolean = false): X509Certificate =
        build(X500Name("CN=leaf"), owner, days) {
            addExtension(Extension.extendedKeyUsage, false, ExtendedKeyUsage(if (forClient) KeyPurposeId.id_kp_clientAuth else KeyPurposeId.id_kp_serverAuth))
            if (server != null) {
                addExtension(Extension.subjectAlternativeName, false, GeneralNames(GeneralName(GeneralName.dNSName, server)))
            }
        }

    private fun build(name: X500Name, owner: PublicKey, days: Long,
                      more: JcaX509v3CertificateBuilder.() -> Unit): X509Certificate {
        val end = Instant.now().plus(days, ChronoUnit.DAYS)
        val builder = JcaX509v3CertificateBuilder(subject, BigInteger.valueOf(System.nanoTime()),
            Date.from(end.minus(4000, ChronoUnit.DAYS)), Date.from(end), name, owner)
        builder.more()
        return JcaX509CertificateConverter().getCertificate(
            builder.build(JcaContentSignerBuilder("SHA256withECDSA").build(key.private)))
    }
}

/** A TLS server that answers what the test says, or closes the door like the gateway when it says null. */
class FakeServer(
    chain: List<X509Certificate>, key: KeyPair, protocol: String = "TLSv1.3", port: Int = 0,
    private val answer: (request: String) -> String?,
) : AutoCloseable {
    val requests = CopyOnWriteArrayList<String>()
    val clients = CopyOnWriteArrayList<X509Certificate>()
    private val socket: SSLServerSocket
    val url get() = "https://127.0.0.1:${socket.localPort}"

    init {
        val context = SSLContext.getInstance("TLS").apply { init(arrayOf(Shown(chain, key)), arrayOf(Anyone), null) }
        socket = context.serverSocketFactory.createServerSocket(port, 50, InetAddress.getLoopbackAddress()) as SSLServerSocket
        socket.enabledProtocols = arrayOf(protocol)
        socket.wantClientAuth = true
        thread(isDaemon = true) {
            while (!socket.isClosed) {
                val client = runCatching { socket.accept() as SSLSocket }.getOrNull() ?: break
                thread(isDaemon = true) { client.use { runCatching { serve(it) } } }
            }
        }
    }

    private fun serve(client: SSLSocket) {
        val input = client.inputStream.bufferedReader()
        runCatching { client.session.peerCertificates }.onSuccess { clients += it.first() as X509Certificate }
        while (true) {
            val head = generateSequence { input.readLine() }.takeWhile { it.isNotEmpty() }.toList()
            if (head.isEmpty()) return
            val length = head.firstOrNull { it.startsWith("Content-Length:") }?.substringAfter(":")?.trim()?.toInt() ?: 0
            val body = CharArray(length).also { var read = 0; while (read < length) read += input.read(it, read, length - read) }
            val request = head.joinToString("\n") + "\n\n" + String(body)
            requests += request
            val answer = answer(request) ?: return
            client.outputStream.write(answer.toByteArray())
        }
    }

    override fun close() = socket.close()

    /** Shows any chain, even one that a key store would refuse as inconsistent. */
    private class Shown(private val chain: List<X509Certificate>, private val key: KeyPair) : X509ExtendedKeyManager() {
        override fun getClientAliases(type: String?, issuers: Array<Principal>?): Array<String>? = null
        override fun chooseClientAlias(types: Array<String>?, issuers: Array<Principal>?, socket: Socket?): String? = null
        override fun getServerAliases(type: String?, issuers: Array<Principal>?) = arrayOf("server")
        override fun chooseServerAlias(type: String?, issuers: Array<Principal>?, socket: Socket?) = "server"
        override fun getCertificateChain(alias: String?) = chain.toTypedArray()
        override fun getPrivateKey(alias: String?): PrivateKey = key.private
    }

    private object Anyone : X509TrustManager {
        override fun checkClientTrusted(chain: Array<X509Certificate>, authType: String) = Unit
        override fun checkServerTrusted(chain: Array<X509Certificate>, authType: String) = throw SSLException("server only")
        override fun getAcceptedIssuers(): Array<X509Certificate> = emptyArray()
    }

    companion object {
        fun json(body: String, status: String = "200 OK") =
            "HTTP/1.1 $status\r\nContent-Type: application/json\r\nContent-Length: ${body.toByteArray().size}\r\n\r\n$body"
    }
}
