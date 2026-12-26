package io.github.k0s1nski.pecule

import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyInfo
import android.security.keystore.KeyProperties
import android.security.keystore.StrongBoxUnavailableException
import java.security.KeyFactory
import java.security.KeyPairGenerator
import java.security.KeyStore
import java.security.PrivateKey
import java.security.Signature
import java.security.spec.ECGenParameterSpec

/** The phone's two private keys. Nothing here can read them: only ask for signatures. */
interface Keys {
    /** Replaces any earlier keys. False when this phone cannot keep them in hardware. */
    fun create(): Boolean
    fun transportKey(): PrivateKey
    fun transportPublic(): ByteArray
    fun unlockPublic(): ByteArray
    /** Waits for a fingerprint or a face before it can sign, once. */
    fun unlockSignature(): Signature
    fun forget()
}

fun PrivateKey.sign(message: ByteArray): ByteArray = Signature.getInstance(SIGNATURE).run {
    initSign(this@sign)
    update(message)
    sign()
}

private const val SIGNATURE = "SHA256withECDSA"

class HardwareKeys(private val allowSoftware: Boolean) : Keys {
    private val store by lazy { KeyStore.getInstance(PROVIDER).apply { load(null) } }

    override fun create(): Boolean {
        forget()
        createTransport()
        val unlock: KeyGenParameterSpec.Builder.() -> Unit = {
            setDigests(KeyProperties.DIGEST_SHA256)
            setUserAuthenticationRequired(true)
            setUserAuthenticationParameters(0, KeyProperties.AUTH_BIOMETRIC_STRONG)
            setInvalidatedByBiometricEnrollment(true)
        }
        try {
            generate(UNLOCK) { unlock(); setIsStrongBoxBacked(true) }
        } catch (_: StrongBoxUnavailableException) {
            generate(UNLOCK, unlock)
        }
        val safe = allowSoftware || (inHardware(TRANSPORT) && inHardware(UNLOCK))
        if (!safe) forget()
        return safe
    }

    /** TLS signs a digest that it computed itself, hence DIGEST_NONE. Usable while the phone is locked: alerts. */
    internal fun createTransport() =
        generate(TRANSPORT) { setDigests(KeyProperties.DIGEST_NONE, KeyProperties.DIGEST_SHA256) }

    override fun transportKey(): PrivateKey = key(TRANSPORT)

    override fun transportPublic(): ByteArray = store.getCertificate(TRANSPORT).publicKey.encoded

    override fun unlockPublic(): ByteArray = store.getCertificate(UNLOCK).publicKey.encoded

    override fun unlockSignature(): Signature = Signature.getInstance(SIGNATURE).apply { initSign(key(UNLOCK)) }

    override fun forget() = listOf(TRANSPORT, UNLOCK).forEach { if (store.containsAlias(it)) store.deleteEntry(it) }

    private fun key(alias: String) = store.getKey(alias, null) as PrivateKey

    private fun generate(alias: String, more: KeyGenParameterSpec.Builder.() -> Unit) {
        val spec = KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_SIGN)
            .setAlgorithmParameterSpec(ECGenParameterSpec("secp256r1")).apply(more).build()
        KeyPairGenerator.getInstance(KeyProperties.KEY_ALGORITHM_EC, PROVIDER).apply { initialize(spec) }.generateKeyPair()
    }

    private fun inHardware(alias: String): Boolean {
        val key = key(alias)
        val info = KeyFactory.getInstance(key.algorithm, PROVIDER).getKeySpec(key, KeyInfo::class.java)
        return info.securityLevel == KeyProperties.SECURITY_LEVEL_TRUSTED_ENVIRONMENT ||
            info.securityLevel == KeyProperties.SECURITY_LEVEL_STRONGBOX
    }

    private companion object {
        const val PROVIDER = "AndroidKeyStore"
        const val TRANSPORT = "transport"
        const val UNLOCK = "unlock"
    }
}
