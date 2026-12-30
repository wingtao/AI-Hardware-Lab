package lab.vision

import okhttp3.*
import okhttp3.ResponseBody.Companion.toResponseBody
import org.junit.Assert.*
import org.junit.Test
import java.net.SocketException
import java.net.Proxy
import java.net.InetSocketAddress

class ConnectionCheckTest {
    private val landing = requireNotNull(landingRequest(" wss://vision.wingtao.com/ "))

    @Test fun anonymousAndOnlyForVision() {
        assertEquals("https://vision.wingtao.com/", landing.url.toString())
        assertNull(landing.header("Authorization"))
        for (url in listOf("ws://127.0.0.1:8766", "wss://example.org",
                "wss://vision.wingtao.com.evil.org", "wss://vision.wingtao.com/ws/live")) {
            assertNull(landingRequest(url))
        }
    }

    @Test fun distinguishTlsAndHttpWithoutExposingErrors() {
        val stage = ProbeStage()
        val call = probeCall(OkHttpClient(), landing, stage, true)
        val error = SocketException("sensitive data")
        stage.connectStart(call, InetSocketAddress.createUnresolved("localhost", 443), Proxy.NO_PROXY)
        assertTrue(stage.failure(error).contains("TCP"))
        stage.secureConnectStart(call)
        assertEquals("TLS 握手 · 连接被重置或提前关闭", stage.failure(error))
        stage.requestHeadersEnd(call, landing)
        assertTrue(stage.failure(error).contains("等待响应"))
        assertFalse(stage.failure(error).contains("sensitive"))
    }

    @Test fun requireExpectedLandingPage() {
        fun result(code: Int, body: String) = Response.Builder().request(landing)
            .code(code).message("").protocol(Protocol.HTTP_1_1)
            .body(body.toResponseBody()).build().use { landingResult(it) }
        assertTrue(result(200, "Vision HTTPS 已连接。").verified)
        assertTrue(result(200, "unexpected").message.contains("页面不匹配"))
        assertFalse(result(200, "unexpected").message.contains("unexpected"))
        assertTrue(result(503, "Vision HTTPS 已连接").message.contains("503"))
    }
}
