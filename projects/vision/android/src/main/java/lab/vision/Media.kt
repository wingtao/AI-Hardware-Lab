package lab.vision

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.media.*
import android.media.audiofx.AcousticEchoCanceler
import android.os.SystemClock
import okhttp3.*
import okio.ByteString
import okio.ByteString.Companion.toByteString
import java.nio.ByteBuffer
import java.util.concurrent.ArrayBlockingQueue
import java.util.concurrent.TimeUnit
import kotlin.concurrent.thread

internal fun packet(tag: Char, time: Long, bytes: ByteArray, n: Int = bytes.size): ByteString {
    val buf = ByteBuffer.allocate(9 + n).put(tag.code.toByte()).putLong(time).put(bytes, 0, n)
    buf.flip()
    return buf.toByteString()
}

internal fun cameraUrl(address: String): String {
    val parts = address.split(".")
    require(parts.size == 4)
    val ip = parts.map { it.toInt().also { n -> require(n in 0..255 && n.toString() == it) } }
    require(ip[0] == 10 || (ip[0] == 172 && ip[1] in 16..31) || (ip[0] == 192 && ip[1] == 168))
    return "http://$address/capture"
}

internal fun gatewayUrl(base: String, mode: String): String {
    require(base.startsWith("wss://") || base.matches(Regex("ws://127[.]0[.]0[.]1:[0-9]+"))) {
        "网关需使用 wss:// 或本机 ws://127.0.0.1:端口"
    }
    require(base.none { it in "?#@" })
    return base.trimEnd('/') + "/ws/" + mode
}

internal class Board(ip: String) {
    private val http = OkHttpClient.Builder().followRedirects(false)
        .proxy(java.net.Proxy.NO_PROXY).callTimeout(2, TimeUnit.SECONDS).build()
    private val request = Request.Builder().url(cameraUrl(ip)).build()
    fun cancel() = http.dispatcher.cancelAll()

    fun read(): Pair<Bitmap, ByteArray> = http.newCall(request).execute().use { response ->
        val body = requireNotNull(response.body)
        require(response.isSuccessful && body.contentType()?.subtype == "jpeg")
        val stream = body.source()
        require(!stream.request(524289))
        val bytes = stream.readByteArray()
        val info = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeByteArray(bytes, 0, bytes.size, info)
        require(info.outWidth in 1..1280 && info.outHeight in 1..1280)
        requireNotNull(BitmapFactory.decodeByteArray(bytes, 0, bytes.size)) to bytes
    }
}

internal class Voice(private val context: android.content.Context) {
    private val rate = 24000
    private val pcm = AudioFormat.ENCODING_PCM_16BIT
    private val mono = AudioFormat.CHANNEL_IN_MONO
    private var mic: AudioRecord? = null
    private var speaker: AudioTrack? = null
    private var aec: AcousticEchoCanceler? = null
    private val queue = ArrayBlockingQueue<ByteString>(128)
    @Volatile private var closed = false
    @Volatile private var generation = 0

    fun start(socket: WebSocket?, fail: () -> Unit, recorded: () -> Unit) {
        if (context.checkSelfPermission(android.Manifest.permission.RECORD_AUDIO) != android.content.pm.PackageManager.PERMISSION_GRANTED) {
            throw SecurityException("Microphone permission revoked")
        }
        val input = AudioRecord(MediaRecorder.AudioSource.VOICE_COMMUNICATION, rate, mono, pcm,
            maxOf(9600, AudioRecord.getMinBufferSize(rate, mono, pcm)))
        mic = input
        if (AcousticEchoCanceler.isAvailable()) {
            aec = AcousticEchoCanceler.create(input.audioSessionId)
            aec?.enabled = true
        }
        val output = AudioTrack.Builder()
            .setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_VOICE_COMMUNICATION)
                .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build())
            .setAudioFormat(AudioFormat.Builder().setSampleRate(rate).setEncoding(pcm)
                .setChannelMask(AudioFormat.CHANNEL_OUT_MONO).build())
            .setBufferSizeInBytes(maxOf(9600, AudioTrack.getMinBufferSize(rate, AudioFormat.CHANNEL_OUT_MONO, pcm)))
            .build()
        speaker = output
        output.play()
        input.startRecording()
        check(input.recordingState == AudioRecord.RECORDSTATE_RECORDING)
        thread(name = "pcm-out") {
            try {
                while (!closed) {
                    val epoch = generation
                    val data = queue.poll(50, TimeUnit.MILLISECONDS)?.toByteArray() ?: continue
                    var offset = 0
                    while (!closed && epoch == generation && offset < data.size) {
                        val written = output.write(data, offset, minOf(1920, data.size-offset))
                        check(written > 0)
                        offset += written
                    }
                }
            } catch (_: Exception) { if (!closed) fail() }
        }
        thread(name = "pcm-in") {
            val data = ByteArray(1920)
            val recording = if (socket == null) ByteBuffer.allocate(96000) else null
            try {
                while (!closed) {
                    val n = input.read(data, 0, data.size)
                    if (closed) break
                    check(n > 0)
                    if (socket != null) {
                        check(socket.queueSize() < 600000 &&
                            socket.send(packet('A', SystemClock.elapsedRealtime(), data, n)))
                    } else {
                        requireNotNull(recording)
                        recording.put(data, 0, minOf(n, recording.remaining()))
                        if (!recording.hasRemaining()) {
                            input.stop()
                            recording.flip()
                            play(recording.toByteString())
                            recorded()
                            break
                        }
                    }
                }
            } catch (_: Exception) { if (!closed) fail() }
        }
    }

    fun play(bytes: ByteString) = queue.offer(bytes)
    fun interrupt() {
        generation++
        queue.clear()
        speaker?.run { pause(); flush(); play() }
    }

    fun close() {
        closed = true
        queue.clear()
        runCatching { mic?.stop() }
        aec?.release()
        mic?.release()
        speaker?.release()
    }
}
