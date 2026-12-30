package lab.vision

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import java.security.KeyStore
import java.util.Base64
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

internal fun pairingAddress(base: String) = base.trim().trimEnd('/').takeIf {
    it.startsWith("wss://") && it.length > 6 && it.none { ch -> ch in "?#@" || ch.isWhitespace() }
}

// Only the ciphertext leaves this class for storage. Bind it to the exact paired gateway.
internal fun seal(key: SecretKey, base: String, token: String): String {
    val cipher = Cipher.getInstance("AES/GCM/NoPadding")
    cipher.init(Cipher.ENCRYPT_MODE, key)
    require(cipher.iv.size == 12)
    cipher.updateAAD(base.toByteArray())
    return Base64.getEncoder().encodeToString(cipher.iv + cipher.doFinal(token.toByteArray()))
}

internal fun unseal(key: SecretKey, base: String, encoded: String): String {
    val bytes = Base64.getDecoder().decode(encoded)
    val cipher = Cipher.getInstance("AES/GCM/NoPadding")
    cipher.init(Cipher.DECRYPT_MODE, key, GCMParameterSpec(128, bytes, 0, 12))
    cipher.updateAAD(base.toByteArray())
    return cipher.doFinal(bytes, 12, bytes.size - 12).decodeToString()
}

internal class Pairing(context: Context) {
    private val prefs = context.getSharedPreferences("pairing", Context.MODE_PRIVATE)
    private val alias = "vision.gateway.v1"
    val address get() = prefs.getString("address", null)
    fun matches(base: String) = address?.let { it == pairingAddress(base) } == true

    private fun store() = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }

    fun read(base: String): String? {
        if (!matches(base)) return null
        val key = store().getKey(alias, null) as SecretKey
        return unseal(key, requireNotNull(pairingAddress(base)), requireNotNull(prefs.getString("value", null)))
    }

    // Called only after a ready response. Never persist a local development token.
    fun remember(base: String, token: String) {
        val target = requireNotNull(pairingAddress(base))
        val key = store().getKey(alias, null) as? SecretKey ?: KeyGenerator
            .getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore").run {
                init(KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                    .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                    .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build())
                generateKey()
            }
        val encoded = seal(key, target, token)
        check(prefs.edit().putString("address", target).putString("value", encoded).commit())
    }

    fun forget() {
        check(prefs.edit().clear().commit())
        store().deleteEntry(alias)
    }
}
