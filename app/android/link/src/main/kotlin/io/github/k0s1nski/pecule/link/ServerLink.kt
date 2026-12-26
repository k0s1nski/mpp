package io.github.k0s1nski.pecule.link

import java.io.EOFException
import java.io.IOException
import java.net.Proxy
import java.security.SecureRandom
import java.util.concurrent.TimeUnit
import javax.net.ssl.SSLContext
import kotlinx.serialization.DeserializationStrategy
import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull
import okhttp3.Call
import okhttp3.CipherSuite
import okhttp3.ConnectionSpec
import okhttp3.CookieJar
import okhttp3.EventListener
import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Protocol
import okhttp3.Request
import okhttp3.RequestBody
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.Response
import okhttp3.TlsVersion

/**
 * The only way out of the app: TLS 1.3 to the owner's gateway, both sides proving who they are.
 *
 * [urls] are tried in order, home first. An address that does not answer, or that is not the owner's server
 * (the home address on another network), gives way to the next one.
 */
class ServerLink(private val urls: List<String>, authority: String, identity: PhoneIdentity?) {
    private val client: OkHttpClient
    @Volatile private var preferred = 0

    init {
        val server = ServerIdentity(authority)
        val tls = SSLContext.getInstance("TLSv1.3")
        tls.init(identity?.let { arrayOf(it) }, arrayOf(server), SecureRandom())
        val spec = ConnectionSpec.Builder(ConnectionSpec.RESTRICTED_TLS)
            .tlsVersions(TlsVersion.TLS_1_3)
            .cipherSuites(CipherSuite.TLS_AES_256_GCM_SHA384, CipherSuite.TLS_CHACHA20_POLY1305_SHA256,
                CipherSuite.TLS_AES_128_GCM_SHA256)
            .build()
        client = OkHttpClient.Builder()
            .sslSocketFactory(tls.socketFactory, server)
            .hostnameVerifier(server)
            .connectionSpecs(listOf(spec))
            .protocols(listOf(Protocol.HTTP_1_1))
            // No proxy of the Wi-Fi network, no redirection, no cookie, no cache: this server or nothing.
            .proxy(Proxy.NO_PROXY)
            .followRedirects(false)
            .followSslRedirects(false)
            .cookieJar(CookieJar.NO_COOKIES)
            .cache(null)
            .connectTimeout(CONNECT_SECONDS, TimeUnit.SECONDS)
            .readTimeout(READ_SECONDS, TimeUnit.SECONDS)
            .callTimeout(CALL_SECONDS, TimeUnit.SECONDS)
            .eventListenerFactory { call -> call.request().tag(Trace::class.java) ?: EventListener.NONE }
            .build()
    }

    /** Back to the home address first: the phone may have changed network. */
    fun networkMayHaveChanged() {
        preferred = 0
        client.connectionPool.evictAll()
    }

    internal fun <T> get(path: String, answer: DeserializationStrategy<T>, query: Map<String, String> = emptyMap(),
                         token: String? = null): T = decode(answer, send(path, query, null, token))

    internal fun <T> post(path: String, body: JsonObject, answer: DeserializationStrategy<T>): T =
        decode(answer, send(path, emptyMap(), body, null))

    internal fun post(path: String, body: JsonObject, token: String? = null) {
        send(path, emptyMap(), body, token)
    }

    private fun send(path: String, query: Map<String, String>, body: JsonObject?, token: String?): String {
        val payload = body?.toString()?.toRequestBody(JSON_TYPE)
        var unreachable: IOException? = null
        var impostor: IOException? = null
        val first = preferred
        for (index in urls.indices.sortedByDescending { it == first }) {
            val trace = Trace()
            try {
                val text = client.newCall(request(address(index, path, query), payload, token, trace)).execute().use(::read)
                preferred = index
                return text
            } catch (error: LinkException) {
                preferred = index
                throw error
            } catch (error: IOException) {
                when {
                    error.isImpostor() -> impostor = error
                    // The door closed on a request it received: asking again elsewhere would only repeat it.
                    trace.sent && error.isClosedDoor() -> throw LinkException.Refused(error)
                    else -> unreachable = error
                }
            }
        }
        if (impostor != null) throw LinkException.Impostor(impostor)
        throw LinkException.Unreachable(unreachable)
    }

    private fun address(index: Int, path: String, query: Map<String, String>): HttpUrl =
        "${urls[index]}/api/v1/$path".toHttpUrl().newBuilder()
            .apply { query.forEach { (name, value) -> addQueryParameter(name, value) } }.build()

    private fun request(url: HttpUrl, payload: RequestBody?, token: String?, trace: Trace): Request =
        Request.Builder().url(url).tag(Trace::class.java, trace)
            .header("Accept", "application/json").header("User-Agent", "pecule")
            .apply { if (token != null) header("Authorization", "Bearer $token") }
            .apply { if (payload != null) post(payload) }
            .build()

    private fun read(response: Response): String {
        val source = response.body.source()
        if (source.request(MAX_ANSWER + 1)) throw LinkException.Answer(response.code, "too_large", null)
        val text = source.readUtf8()
        if (response.isSuccessful) return text
        val detail = try {
            (JSON.parseToJsonElement(text) as? JsonObject)?.get("detail")
        } catch (_: SerializationException) {
            null
        }
        val fields = detail as? JsonObject
        val code = (fields?.get("code") as? JsonPrimitive)?.contentOrNull
        if (response.code == UNAUTHORIZED && code == "unauthenticated") throw LinkException.Locked()
        throw LinkException.Answer(response.code, code,
            ((fields?.get("message") ?: detail) as? JsonPrimitive)?.contentOrNull)
    }

    private fun <T> decode(answer: DeserializationStrategy<T>, text: String): T = try {
        JSON.decodeFromString(answer, text)
    } catch (error: SerializationException) {
        throw unreadable(error)
    } catch (error: IllegalArgumentException) {
        throw unreadable(error)
    }

    private fun unreadable(cause: Exception) = LinkException.Answer(OK, "unreadable", null, cause)

    private class Trace : EventListener() {
        @Volatile var sent = false

        override fun requestHeadersEnd(call: Call, request: Request) {
            sent = true
        }
    }

    private companion object {
        const val CONNECT_SECONDS = 4L
        const val READ_SECONDS = 20L
        const val CALL_SECONDS = 40L
        const val MAX_ANSWER = 8L * 1024 * 1024
        const val UNAUTHORIZED = 401
        const val OK = 200
        val JSON_TYPE = "application/json".toMediaType()
        val JSON = Json { ignoreUnknownKeys = true }

        fun Throwable.isImpostor(): Boolean = generateSequence(this) { it.cause }.take(MAX_CAUSES)
            .any { it is ImpostorException }

        fun Throwable.isClosedDoor(): Boolean = generateSequence(this) { it.cause }.take(MAX_CAUSES)
            .any { it is EOFException }

        const val MAX_CAUSES = 10
    }
}
