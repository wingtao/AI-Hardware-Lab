package lab.vision

import okhttp3.Call
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okio.BufferedSource
import java.io.IOException
import java.net.ProtocolException
import java.net.Proxy
import java.util.concurrent.TimeUnit

private const val MAX_JPEG = 524288L
internal fun pollDelayMs(elapsed: Long, compatible: Boolean = false) =
    ((if (compatible) 350L else 100L) - elapsed).coerceAtLeast(0L)

internal enum class FrameState { ACTIVE, RETRYING, STOP }

// Only local board preview may wait longer. Never extend microphone sessions.
internal fun frameState(ageMs: Long, boardPreview: Boolean) = when {
    ageMs >= (if (boardPreview) 8000 else 3000) -> FrameState.STOP
    boardPreview && ageMs >= 1500 -> FrameState.RETRYING
    else -> FrameState.ACTIVE
}

internal fun boardIssue(error: IOException) = when (error) {
    is java.io.InterruptedIOException -> "取图超时"
    is java.net.NoRouteToHostException -> "无法到达开发板"
    is java.net.ConnectException -> "无法连接开发板"
    is ProtocolException -> "画面格式异常"
    else -> "取图连接中断"
}

// The preview and microphone share the uplink. Never send a burst to catch up.
internal class ImagePacer {
    private var next = 0L
    fun allow(now: Long, queueSize: Long): Boolean {
        if (now < next || queueSize >= 64000) return false
        next = now + 500
        return true
    }
}

internal class PreviewRate {
    private var start = -1L
    private var intervals = 0
    var label = "测量中"
        private set

    fun displayed(now: Long) {
        if (start < 0) { start = now; return }
        intervals++
        if (now - start >= 1000) {
            val tenths = (10000L * intervals + (now - start)/2) / (now - start)
            label = "${tenths/10}.${tenths%10} 帧/秒"
            start = now
            intervals = 0
        }
    }
}

private fun expect(valid: Boolean) {
    if (!valid) throw ProtocolException("Invalid camera response")
}

private fun jpeg(bytes: ByteArray): ByteArray {
    expect(bytes.size in 4..MAX_JPEG.toInt() && bytes[0] == (-1).toByte() && bytes[1] == 0xd8.toByte() &&
        bytes[bytes.lastIndex-1] == (-1).toByte() && bytes.last() == 0xd9.toByte())
    return bytes
}

// Only negotiate our own fixed, length-prefixed MJPEG format. No boundary scan
// through arbitrary image data, no unbounded reads from the local network.
internal fun nextJpeg(source: BufferedSource): ByteArray {
    expect(source.readUtf8LineStrict(64) == "--visionframe")
    expect(source.readUtf8LineStrict(64) == "Content-Type: image/jpeg")
    val header = source.readUtf8LineStrict(64)
    expect(header.startsWith("Content-Length: "))
    val length = header.substringAfter(": ").toLongOrNull() ?: 0
    expect(length in 4..MAX_JPEG && source.readUtf8LineStrict(2).isEmpty())
    val image = jpeg(source.readByteArray(length))
    expect(source.readUtf8(2) == "\r\n")
    return image
}

internal class Board(
    ip: String,
    private val http: Call.Factory = OkHttpClient.Builder().followRedirects(false)
        .proxy(Proxy.NO_PROXY).connectTimeout(1500, TimeUnit.MILLISECONDS)
        .readTimeout(1500, TimeUnit.MILLISECONDS).build(),
    private val compatible: Boolean = false
) {
    private val snapshot = Request.Builder().url(cameraUrl(ip))
        .header("Connection", "close").build()
    private val stream = snapshot.newBuilder().url(snapshot.url.newBuilder().encodedPath("/stream").build()).build()
    @Volatile private var current: Call? = null
    @Volatile var cancelled = false
        private set

    @Volatile var issue: String? = null
        private set

    fun cancel() {
        cancelled = true
        current?.cancel()
    }

    private fun request(req: Request, consume: (Response) -> Unit) {
        val call = http.newCall(req)
        if (req === snapshot) call.timeout().timeout(2, TimeUnit.SECONDS)
        current = call
        try {
            if (!cancelled) call.execute().use(consume)
        } finally { current = null }
    }

    // One worker per session. Read /capture first so existing boards need no update.
    fun receive(now: () -> Long, display: (Long, ByteArray, Boolean) -> Unit) {
        var allowStream = !compatible
        var retryDelay = 250L
        while (!cancelled) {
            val start = now()
            var advertised = false
            var httpError: String? = null
            try {
                request(snapshot) { response ->
                    val body = requireNotNull(response.body)
                    if (!response.isSuccessful) {
                        httpError = "开发板返回 HTTP ${response.code}"
                        throw IOException()
                    }
                    expect(body.contentType()?.subtype == "jpeg")
                    val source = body.source()
                    expect(!source.request(MAX_JPEG + 1))
                    val bytes = jpeg(source.readByteArray())
                    advertised = response.header("X-Vision-Stream") == "mjpeg-v1"
                    if (!cancelled) display(start, bytes, false)
                }
                issue = null
                retryDelay = 250L
            } catch (e: IOException) {
                if (cancelled) return
                issue = httpError ?: boardIssue(e)
                // The UI watchdog bounds the total outage, including blocked reads.
                Thread.sleep(retryDelay)
                retryDelay = 500L
                continue
            }
            if (advertised && allowStream && !cancelled) {
                // Fall back to snapshots for the rest of this session if streaming fails.
                allowStream = false
                try {
                    request(stream) { response ->
                        expect(response.isSuccessful && response.header("Content-Type") ==
                            "multipart/x-mixed-replace; boundary=visionframe")
                        val source = requireNotNull(response.body).source()
                        while (!cancelled) {
                            if (!source.request(1)) break
                            val stamp = now()
                            val data = nextJpeg(source)
                            if (!cancelled) display(stamp, data, true)
                        }
                    }
                } catch (e: IOException) {
                    if (cancelled) return
                    issue = boardIssue(e)
                }
            }
            val wait = pollDelayMs(now()-start, compatible)
            if (wait > 0 && !cancelled) Thread.sleep(wait)
        }
    }
}
