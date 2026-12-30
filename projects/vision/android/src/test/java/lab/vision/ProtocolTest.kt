package lab.vision

import org.junit.Assert.*
import org.junit.Test

class ProtocolTest {
    @Test fun mediaEnvelope() {
        assertEquals("4100000000000003e80102", packet('A',1000,byteArrayOf(1,2,3),2).hex())
        assertEquals("4a0000000000000000ffd8", packet('J',0,byteArrayOf(-1,-40)).hex())
    }
    @Test fun privateCameras() {
        assertEquals("http://192.168.1.7/capture", cameraUrl("192.168.1.7"))
        listOf("127.0.0.1","172.32.0.2","10.0.0.1/a","192.168.001.1","10.2.3.256").forEach {
            assertThrows(IllegalArgumentException::class.java) { cameraUrl(it) }
        }
    }
    @Test fun secureGateway() {
        assertEquals("wss://example.org/ws/live", gatewayUrl("wss://example.org/", "live"))
        assertEquals("ws://127.0.0.1:8766/ws/echo", gatewayUrl("ws://127.0.0.1:8766", "echo"))
        listOf("ws://example.org","ws://127.0.0.1:80@evil.com", "http://127.0.0.1").forEach {
            assertThrows(IllegalArgumentException::class.java) { gatewayUrl(it, "echo") }
        }
    }
}
