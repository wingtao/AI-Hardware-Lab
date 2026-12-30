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

// AudioRecord and AudioTrack are native handles. Keep only non-blocking hardware
// calls inside this lock, so a stop can release them even during active capture.
internal class AudioGate {
    @Volatile var closed = false
        private set

    @Synchronized fun <T> use(block: () -> T): T? = if (closed) null else block()

    @Synchronized fun close(vararg steps: () -> Unit) {
        if (closed) return
        closed = true
        for (step in steps) runCatching { step() }
    }
}

internal const val TEST_BYTES = 96000 // Two seconds, PCM16 mono at 24 kHz

internal fun pcmPeak(data: ByteArray, size: Int): Int {
    var peak = 0
    for (i in 0 until size - 1 step 2) {
        val sample = (data[i].toInt() and 255) or (data[i+1].toInt() shl 8)
        peak = maxOf(peak, kotlin.math.abs(sample))
    }
    return peak
}

internal class Voice(private val context: android.content.Context) {
    private val rate = 24000
    private val pcm = AudioFormat.ENCODING_PCM_16BIT
    private val mono = AudioFormat.CHANNEL_IN_MONO
    private var mic: AudioRecord? = null
    private var speaker: AudioTrack? = null
    private var aec: AcousticEchoCanceler? = null
    private class Chunk(val epoch: Int, val data: ByteString)
    private val queue = ArrayBlockingQueue<Chunk>(128)
    private val gate = AudioGate()
    private var generation = 0
    private var writtenFrames = 0L
    private val peak = java.util.concurrent.atomic.AtomicInteger()

    fun level() = peak.getAndSet(0)
    fun playing() = gate.use {
        queue.isNotEmpty() || writtenFrames > ((speaker?.playbackHeadPosition ?: 0).toLong() and 0xffffffffL)
    } == true

    fun route(): String = when (speaker?.routedDevice?.type) {
        AudioDeviceInfo.TYPE_BLUETOOTH_SCO, AudioDeviceInfo.TYPE_BLE_HEADSET,
        AudioDeviceInfo.TYPE_BLUETOOTH_A2DP -> "蓝牙耳机"
        AudioDeviceInfo.TYPE_BUILTIN_EARPIECE -> "手机听筒"
        AudioDeviceInfo.TYPE_BUILTIN_SPEAKER -> "扬声器"
        AudioDeviceInfo.TYPE_WIRED_HEADPHONES, AudioDeviceInfo.TYPE_WIRED_HEADSET,
        AudioDeviceInfo.TYPE_USB_HEADSET -> "有线耳机"
        else -> "系统音频"
    }

    fun start(socket: WebSocket?, single: Boolean, fail: (String) -> Unit, recorded: () -> Unit) {
        if (context.checkSelfPermission(android.Manifest.permission.RECORD_AUDIO) != android.content.pm.PackageManager.PERMISSION_GRANTED) {
            throw SecurityException("Microphone permission revoked")
        }
        val input = AudioRecord(MediaRecorder.AudioSource.VOICE_COMMUNICATION, rate, mono, pcm,
            maxOf(9600, AudioRecord.getMinBufferSize(rate, mono, pcm)))
        mic = input
        check(input.state == AudioRecord.STATE_INITIALIZED)
        runCatching {
            if (AcousticEchoCanceler.isAvailable()) {
                aec = AcousticEchoCanceler.create(input.audioSessionId)
                aec?.enabled = true
            }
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
                while (!gate.closed) {
                    val chunk = queue.poll(50, TimeUnit.MILLISECONDS) ?: continue
                    val data = chunk.data.toByteArray()
                    var offset = 0
                    while (offset < data.size) {
                        val n = gate.use {
                            if (chunk.epoch != generation) return@use null
                            output.write(data, offset, minOf(1920, data.size-offset), AudioTrack.WRITE_NON_BLOCKING)
                        } ?: break
                        check(n >= 0)
                        if (n == 0) Thread.sleep(8) else offset += n
                    }
                }
            } catch (_: Exception) { if (!gate.closed) fail("播放失败，请检查耳机或断开蓝牙后重试") }
        }
        thread(name = "pcm-in") {
            val data = ByteArray(1920)
            val recording = if (socket == null) ByteBuffer.allocate(TEST_BYTES) else null
            var remaining = TEST_BYTES
            try {
                while (!gate.closed) {
                    // Preserve the 40 ms packet size even when a driver returns partial reads.
                    var n = 0
                    while (n < data.size) {
                        val count = gate.use {
                            input.read(data, n, data.size - n, AudioRecord.READ_NON_BLOCKING)
                        } ?: return@thread
                        check(count >= 0)
                        if (count == 0) Thread.sleep(10) else n += count
                    }
                    if (gate.closed) break
                    val value = pcmPeak(data, n)
                    peak.updateAndGet { maxOf(it, value) }
                    if (socket != null) {
                        if (socket.queueSize() >= 600000 ||
                            !socket.send(packet('A', SystemClock.elapsedRealtime(), data, n))) {
                            if (!gate.closed) fail("音频上传失败，请检查网络")
                            break
                        }
                    } else requireNotNull(recording).put(data, 0, n)
                    if (!single) continue
                    remaining -= n
                    if (remaining == 0) {
                        gate.use { input.stop() } ?: break
                        if (recording != null) {
                            recording.flip()
                            check(play(recording.toByteString()))
                        }
                        recorded()
                        break
                    }
                }
            } catch (_: Exception) { if (!gate.closed) fail("录音失败，请检查麦克风权限和占用情况") }
        }
    }

    fun play(bytes: ByteString) = gate.use {
        if (bytes.size % 2 != 0 || !queue.offer(Chunk(generation, bytes))) return@use false
        writtenFrames += bytes.size / 2
        true
    } == true

    fun interrupt() {
        gate.use {
            generation++
            queue.clear()
            speaker?.run { pause(); flush(); play() }
            writtenFrames = 0
        }
    }

    fun close() = gate.close(
        { queue.clear() },
        { mic?.takeIf { it.recordingState == AudioRecord.RECORDSTATE_RECORDING }?.stop() },
        { speaker?.pause() }, { speaker?.flush() },
        { aec?.release() }, { mic?.release() }, { speaker?.release() }
    )
}
