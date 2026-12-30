package lab.vision

import org.junit.Assert.*
import org.junit.Test
import java.net.SocketException
import java.net.SocketTimeoutException
import java.net.UnknownHostException
import java.security.cert.CertificateException
import javax.net.ssl.SSLHandshakeException

class GatewayTest {
    private val token = "a".repeat(48)

    @Test fun checkOnlyUsesEcho() {
        val request = gatewayRequest(" wss://example.org/ ", " $token ", "check")
        assertEquals("https://example.org/ws/echo", request.url.toString())
        assertEquals("Bearer $token", request.header("Authorization"))
        assertFalse(request.url.toString().contains(token))
        assertEquals("/ws/live", gatewayRequest("wss://example.org", token, "live").url.encodedPath)
        for (invalid in listOf("short", "$token bad", "$token\nheader")) {
            assertThrows(IllegalArgumentException::class.java) {
                gatewayRequest("wss://example.org", invalid, "check")
            }
        }
    }

    @Test fun errorsAreSpecificAndRedacted() {
        val error = SocketException(token)
        for (code in listOf(403, 404, 407, 429, 503, 200)) {
            val hint = gatewayFailure(error, code)
            assertTrue(hint.contains(code.toString()))
            assertFalse(hint.contains(token))
        }
        assertTrue(gatewayFailure(error, null).contains("重置"))
        assertTrue(gatewayFailure(UnknownHostException(), null).contains("DNS"))
        assertTrue(gatewayFailure(SocketTimeoutException(), null).contains("超时"))
        val tls = SSLHandshakeException(token)
        assertTrue(gatewayFailure(tls, null).contains("TLS"))
        tls.initCause(CertificateException(token))
        assertTrue(gatewayFailure(tls, null).contains("证书"))
        assertFalse(gatewayFailure(tls, null).contains(token))
    }
}
