package lab.vision

import org.junit.Assert.*
import org.junit.Test
import java.net.ServerSocket
import java.net.InetAddress
import java.net.Socket
import java.net.SocketTimeoutException
import java.net.NoRouteToHostException
import java.net.Proxy
import java.util.concurrent.TimeUnit
import java.util.concurrent.CountDownLatch
import kotlin.concurrent.thread

class BoardRecoveryTest {
    @Test fun audioExpiresIndependentlyOfSilentRecoveryAndGateway() {
        val window = AudioWindow()
        assertFalse(window.valid(0))
        assertTrue(freshImage(1999, 0))
        assertFalse(freshImage(2000, 0))
        assertFalse(freshImage(100, 101))
        // Gateway ready six seconds after a preview. Only a new upload opens audio.
        assertFalse(window.valid(6000))
        assertTrue(window.update(6200, 6250))
        assertTrue(window.valid(8199))
        assertFalse(window.valid(8200))
        assertFalse(window.update(8300, 8300))
        assertFalse(window.valid(8400))
        assertEquals(FrameState.RETRYING,frameState(8200,true))
        assertEquals(FrameState.STOP,frameState(14000,true))
        assertEquals(FrameState.ACTIVE,frameState(5000,false,true))
        assertEquals(FrameState.STOP,frameState(8000,false,true))
    }

    @Test fun transportAndBodyErrorsAreDistinct() {
        assertEquals("连接开发板超时",boardIssue(SocketTimeoutException(),false))
        assertEquals("开发板 HTTP 取图超时",boardIssue(SocketTimeoutException(),true))
        assertEquals("无法到达开发板",boardIssue(NoRouteToHostException()))
        assertTrue(boardIssue(java.io.EOFException()).contains("JPEG"))
        val client = boardClient()
        assertEquals(Proxy.NO_PROXY,client.proxy)
        assertFalse(client.followRedirects)
        assertFalse(client.retryOnConnectionFailure)
        assertEquals(3500,client.readTimeoutMillis)
    }

    // Real HTTP and production timeouts. Only the local destination is substituted.
    private fun local(server: ServerSocket) = Board("192.168.55.7", boardClient().newBuilder()
        .addInterceptor { c ->
            val req = c.request()
            c.proceed(req.newBuilder().url("http://127.0.0.1:${server.localPort}${req.url.encodedPath}").build())
        }.build(), compatible = true)

    private fun accept(server: ServerSocket): Socket {
        val socket = server.accept()
        socket.soTimeout = 2500
        val reader = socket.getInputStream().bufferedReader()
        require(reader.readLine().startsWith("GET /capture "))
        while (!reader.readLine().isNullOrEmpty()) { }
        return socket
    }
    private fun respond(socket: Socket) = socket.use {
        val bytes = byteArrayOf(-1,-40,1,2,-1,-39)
        it.getOutputStream().apply {
            write("HTTP/1.1 200 OK\r\nContent-Type: image/jpeg\r\nContent-Length: 6\r\nConnection: close\r\n\r\n".toByteArray())
            write(bytes)
            flush()
        }
    }

    @Test(timeout=18000) fun twoHttpTimeoutsThenSlowPreviewThenFreshFrame() {
        ServerSocket(0, 8, InetAddress.getByName("127.0.0.1")).use { server ->
            val board = local(server)
            val start = System.nanoTime()
            fun ms() = TimeUnit.NANOSECONDS.toMillis(System.nanoTime()-start)
            val issues = mutableListOf<String?>()
            val worker = thread(isDaemon=true) {
                // Hold both responses open until the third request arrives.
                accept(server).use {
                    accept(server).use {
                        issues.add(board.issue)
                        val third = accept(server)
                        issues.add(board.issue)
                        Thread.sleep(2300)
                        respond(third)
                    }
                }
                respond(accept(server))
            }
            val ages = mutableListOf<Long>()
            board.receive(::ms) { stamp,_,_ ->
                ages.add(ms()-stamp)
                if (ages.size==2) board.cancel()
            }
            worker.join(1000)
            assertEquals(List(2){"开发板 HTTP 取图超时"},issues)
            assertTrue(ages.first()>=2000 && ages.last()<2000)
            assertTrue(ms() in 9000 until BOARD_WAIT_MS)
            assertNull(board.issue)
        }
    }

    @Test(timeout=5000) fun unreachableThenCancelWhileWaitingForBody() {
        val server = ServerSocket(0,8,InetAddress.getByName("127.0.0.1"))
        val board = local(server)
        server.close()
        val failure = thread { board.receive(System::currentTimeMillis) { _,_,_ -> fail() } }
        val deadline = System.nanoTime()+TimeUnit.SECONDS.toNanos(2)
        while (board.issue==null && System.nanoTime()<deadline) Thread.sleep(10)
        board.cancel()
        failure.join(1000)
        assertFalse(failure.isAlive)
        assertEquals("无法连接开发板",board.issue)

        ServerSocket(0,8,InetAddress.getByName("127.0.0.1")).use { blocked ->
            val waiting = local(blocked)
            val frames = CountDownLatch(1)
            val reading = thread { waiting.receive(System::currentTimeMillis) { _,_,_ -> frames.countDown() } }
            accept(blocked).use {
                waiting.cancel()
                reading.join(1000)
                assertFalse(reading.isAlive)
                assertEquals(1L, frames.count)
            }
        }
    }
}
