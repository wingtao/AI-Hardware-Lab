package lab.vision

import java.net.ServerSocket
import java.net.SocketException
import okhttp3.OkHttpClient
import okio.Buffer
import org.junit.Assert.*
import org.junit.Test
import java.io.IOException
import java.net.InetSocketAddress
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import kotlin.concurrent.thread

class BoardTest {
    private val image = byteArrayOf(-1, -40, 1, 2, -1, -39)

    private fun part(data: ByteArray, length: Long = data.size.toLong()) = Buffer()
        .writeUtf8("--visionframe\r\nContent-Type: image/jpeg\r\nContent-Length: $length\r\n\r\n")
        .write(data).writeUtf8("\r\n")

    @Test fun boundedPartsAndTruncatedFrames() {
        val input = part(image)
        input.writeAll(part(image))
        repeat(2) { assertArrayEquals(image, nextJpeg(input)) }
        assertTrue(input.exhausted())
        for (length in listOf(-1L, 0L, 3L, 524289L, 9L)) {
            assertThrows(IOException::class.java) { nextJpeg(part(image, length)) }
        }
        assertThrows(IOException::class.java) { nextJpeg(part(ByteArray(16))) }
        assertThrows(IOException::class.java) { nextJpeg(Buffer().writeUtf8("x".repeat(1000))) }
    }

    @Test fun previewRateAndGatewayRateAreIndependent() {
        val pacer = ImagePacer()
        val preview = PreviewRate()
        val uploads = mutableListOf<Long>()
        for (t in 0L..2000L step 100) {
            preview.displayed(t)
            if (pacer.allow(t, 0)) uploads.add(t)
        }
        assertEquals("10.0 帧/秒",preview.label)
        assertEquals(listOf(0L,500L,1000L,1500L,2000L),uploads)
        assertFalse(pacer.allow(2500, 64000))
        assertTrue(pacer.allow(2800, 0))
        assertFalse(pacer.allow(3000, 0))
        assertEquals(40L, pollDelayMs(60))
        assertEquals(0L, pollDelayMs(150))
    }

    private fun simulatedBoard(advertise: Boolean, frames: Int, hold: CountDownLatch? = null,
                               run: (Board, List<String>) -> Unit) {
        val requests = java.util.concurrent.CopyOnWriteArrayList<String>()
        val server = ServerSocket().apply { bind(InetSocketAddress("127.0.0.1",0)) }
        val responder = thread(isDaemon = true) {
            try {
                while (!server.isClosed) server.accept().use { connection ->
                    val reader = connection.getInputStream().bufferedReader()
                    val path = reader.readLine().split(' ')[1]
                    while (!reader.readLine().isNullOrEmpty()) { /* consume request headers */ }
                    requests.add(path)
                    val output = connection.getOutputStream()
                    fun line(text: String) = output.write((text + "\r\n").toByteArray())
                    line("HTTP/1.1 200 OK")
                    line("Connection: close")
                    if (path == "/capture") {
                        line("Content-Type: image/jpeg")
                        if (advertise) line("X-Vision-Stream: mjpeg-v1")
                        line("Content-Length: ${image.size}")
                        line("")
                        output.write(image)
                    } else {
                        line("Content-Type: multipart/x-mixed-replace; boundary=visionframe")
                        line("")
                        repeat(frames) {
                            val bytes = part(image).readByteArray()
                            output.write(bytes,0,10)
                            output.flush()
                            output.write(bytes,10,bytes.size-10)
                            output.flush()
                        }
                        hold?.await(3,TimeUnit.SECONDS)
                    }
                }
            } catch (e: SocketException) { if (!server.isClosed) throw e }
        }
        val local = OkHttpClient.Builder().proxy(java.net.Proxy.NO_PROXY).addInterceptor { chain ->
            val req = chain.request()
            chain.proceed(req.newBuilder().url("http://127.0.0.1:${server.localPort}${req.url.encodedPath}").build())
        }.build()
        val board = Board("192.168.1.2", local)
        try { run(board,requests) }
        finally {
            board.cancel()
            hold?.countDown()
            server.close()
            responder.join(1000)
            local.connectionPool.evictAll()
            local.dispatcher.executorService.shutdown()
        }
    }

    @Test(timeout=5000) fun oldFirmwareNeverRequestsStream() {
        simulatedBoard(false,0) { board, requests ->
            var count = 0
            board.receive(System::currentTimeMillis) { _, bytes, streaming ->
                assertFalse(streaming)
                assertArrayEquals(image, bytes)
                if (++count == 4) board.cancel()
            }
            assertEquals(List(4) { "/capture" }, requests)
        }
    }

    @Test(timeout=5000) fun streamReusesOneConnectionThenFallsBack() {
        simulatedBoard(true,24) { board, requests ->
            val seen = mutableListOf<Boolean>()
            board.receive(System::currentTimeMillis) { _, bytes, streaming ->
                assertArrayEquals(image, bytes)
                seen.add(streaming)
                if (seen.size == 27) board.cancel()
            }
            assertEquals(listOf(false)+List(24){true}+listOf(false,false),seen)
            assertEquals(listOf("/capture","/stream","/capture","/capture"),requests)
        }
    }

    @Test(timeout=5000) fun cancelInterruptsBlockedStreamWithoutReopening() {
        simulatedBoard(true,1, CountDownLatch(1)) { board, requests ->
            val seen = CountDownLatch(1)
            val worker = thread {
                board.receive(System::currentTimeMillis) { _, _, stream -> if (stream) seen.countDown() }
            }
            assertTrue(seen.await(2,TimeUnit.SECONDS))
            board.cancel()
            worker.join(1000)
            assertFalse(worker.isAlive)
            assertEquals(listOf("/capture","/stream"), requests)
        }
    }
}
