package lab.vision

import okhttp3.*
import okio.ByteString
import org.junit.Assert.*
import org.junit.Assume.assumeTrue
import org.junit.Test
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.TimeUnit

class BridgeTest {
    @Test fun echoWithLocalPythonGateway() {
        val token = System.getenv("VISION_TEST_TOKEN")
        assumeTrue(!token.isNullOrEmpty())
        val messages = LinkedBlockingQueue<Any>()
        val url = gatewayUrl("ws://127.0.0.1:8766", "echo")
        val client = OkHttpClient()
        val request = Request.Builder().url(url).header("Authorization","Bearer $token").build()
        val ws = client.newWebSocket(request, object : WebSocketListener() {
            override fun onMessage(webSocket: WebSocket, text: String) { messages.add(text) }
            override fun onMessage(webSocket: WebSocket, bytes: ByteString) { messages.add(bytes) }
            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) { messages.add(t) }
        })
        try {
            assertEquals("ready", messages.poll(5,TimeUnit.SECONDS))
            assertTrue(ws.send(packet('J',1000,byteArrayOf(-1,-40,0,-1,-39))))
            assertEquals("frame:1", messages.poll(5,TimeUnit.SECONDS))
            val pcm = ByteArray(96000) { it.toByte() }
            repeat(50) {
                val pos = it * 1920
                assertTrue(ws.send(packet('A',1000L+40*it,pcm.copyOfRange(pos,pos+1920))))
            }
            assertArrayEquals(pcm,(messages.poll(5,TimeUnit.SECONDS) as ByteString).toByteArray())
        } finally {
            ws.cancel()
            client.dispatcher.executorService.shutdown()
        }
    }
}
