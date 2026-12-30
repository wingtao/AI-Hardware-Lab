@file:Suppress("DEPRECATION")
package lab.vision

import android.Manifest.permission.*
import android.app.Activity
import android.content.pm.PackageManager
import android.graphics.*
import android.hardware.Camera
import android.media.AudioDeviceInfo
import android.media.AudioManager
import android.os.*
import android.text.InputType
import android.view.*
import android.widget.*
import okhttp3.*
import okio.ByteString
import java.io.ByteArrayOutputStream
import java.io.IOException
import java.util.concurrent.TimeUnit
import kotlin.concurrent.thread

class MainActivity : Activity() {
    private val loop = Handler(Looper.getMainLooper())
    private val http = OkHttpClient.Builder().followRedirects(false)
        .pingInterval(10, TimeUnit.SECONDS).build()
    private lateinit var source: Switch
    private lateinit var ip: EditText
    private lateinit var endpoint: EditText
    private lateinit var token: EditText
    private lateinit var image: ImageView
    private lateinit var texture: TextureView
    private lateinit var status: TextView
    private lateinit var stats: TextView
    private val controls = mutableListOf<View>()
    private var active: Run? = null
    private var pending: String? = null
    private val audio by lazy { getSystemService(AudioManager::class.java) }
    private fun dp(n: Int) = (n * resources.displayMetrics.density).toInt()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(18),dp(36),dp(18),dp(40))
        }
        setContentView(ScrollView(this).apply { addView(root) })
        fun label(s: String, size: Float = 15f) = TextView(this).apply {
            text = s; textSize = size; setTextColor(0xff153e43.toInt())
            root.addView(this)
        }
        fun field(title: String) = EditText(this).apply {
            hint = title; setSingleLine(); controls.add(this); root.addView(this)
        }
        label("随身视觉实验", 24f)
        source = Switch(this).apply {
            text = "使用 ESP32 外接摄像头"; controls.add(this); root.addView(this)
        }
        ip = field("开发板 IP，例如 192.168.1.25")
        ip.visibility = View.GONE
        source.setOnCheckedChangeListener { _, on -> ip.visibility = if(on) View.VISIBLE else View.GONE }
        texture = TextureView(this)
        image = ImageView(this)
        root.addView(FrameLayout(this).apply {
            setBackgroundColor(0xff11292c.toInt())
            addView(texture); addView(image)
        }, -1, dp(210))
        status = label("未采集 · 可先仅预览", 17f)
        stats = label("")
        endpoint = field("网关地址 wss://…").apply { setText(R.string.gateway_default) }
        token = field("网关口令，非模型密钥").apply {
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_PASSWORD
            isSaveEnabled = false
            importantForAutofill = View.IMPORTANT_FOR_AUTOFILL_NO
        }
        val check = Button(this).apply {
            text = "检查连接 · 不开相机和麦克风"
            setOnClickListener { begin("check") }
        }
        controls.add(check)
        root.addView(check)
        val local = Button(this).apply {
            text = "本机自检 · 录音 2 秒后回放"
            setOnClickListener { begin("local") }
        }
        controls.add(local)
        root.addView(local)
        val buttons = LinearLayout(this)
        root.addView(buttons)
        for ((title, mode) in listOf("仅预览" to "", "回声" to "echo", "AI 对话" to "live")) {
            val button = Button(this).apply {
                text = title; setOnClickListener { begin(mode) }
            }
            controls.add(button)
            buttons.addView(button, LinearLayout.LayoutParams(0,-2,1f))
        }
        root.addView(Button(this).apply {
            text = "停止采集"; setOnClickListener { active?.stop("已停止") }
        })
        label("预览不收音。回声和对话向网关上传画面与语音，对话会调用付费模型。请先征得同意，切到后台自动停止。")
    }

    private fun begin(mode: String) {
        if (active != null) return
        val missing = if (mode == "check") emptyList() else listOfNotNull(if (!source.isChecked) CAMERA else null,
            if (mode.isNotEmpty()) RECORD_AUDIO else null)
            .filter { checkSelfPermission(it) != PackageManager.PERMISSION_GRANTED }
        if (missing.isNotEmpty()) {
            pending = mode
            requestPermissions(missing.toTypedArray(), 1)
            return
        }
        val run = Run(mode)
        active = run
        controls.forEach { it.isEnabled = false }
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        status.text = if (mode == "check") "正在检查网关和口令…" else "等待第一帧…"
        try { run.start() } catch (_: Exception) { run.stop("启动失败，请检查地址、权限和相机") }
    }

    override fun onRequestPermissionsResult(code: Int, names: Array<out String>, results: IntArray) {
        super.onRequestPermissionsResult(code,names,results)
        val mode = pending ?: return
        pending = null
        if (results.isNotEmpty() && results.all { it == PackageManager.PERMISSION_GRANTED }) begin(mode)
        else status.text = "缺少采集权限"
    }

    override fun onPause() {
        active?.stop("页面离开，采集已停止")
        super.onPause()
    }

    private inner class Run(val mode: String) : WebSocketListener() {
        private var board: Board? = null
        private var camera: Camera? = null
        private var ws: WebSocket? = null
        private var probe: Call? = null
        private var report = ""
        private var voice: Voice? = null
        private var ready = false
        private var last = SystemClock.elapsedRealtime()
        private var frames = 0
        private var sent = 0
        private var previousMode = AudioManager.MODE_NORMAL
        private var bluetooth = false
        @Volatile private var closed = false

        fun stop(reason: String) {
            if (active !== this) return
            closed = true
            active = null
            loop.removeCallbacksAndMessages(null)
            board?.cancel()
            probe?.cancel()
            ws?.cancel()
            camera?.release()
            texture.alpha = 0f
            image.setImageDrawable(null)
            voice?.close()
            if (voice != null) {
                if (Build.VERSION.SDK_INT >= 31 && bluetooth) audio.clearCommunicationDevice()
                audio.mode = previousMode
            }
            controls.forEach { it.isEnabled = true }
            window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
            status.text = report + reason
            stats.text = ""
        }

        private fun fail(message: String) { loop.post { stop(message) } }

        private fun connectGateway(): Boolean {
            val request = try {
                gatewayRequest(endpoint.text.toString(), token.text.toString(), mode)
            } catch (_: IllegalArgumentException) {
                stop("检查地址和口令，口令至少 24 字符且不含空格")
                return false
            }
            ws = http.newWebSocket(request, this)
            loop.postDelayed({ if (!ready) stop("网关或模型连接超时") }, 16000)
            return true
        }

        private fun checkHttps(request: Request, h1: Boolean) {
            val label = if (h1) "HTTP/1.1" else "默认协议"
            status.text = report + "正在检查 $label…"
            val stage = ProbeStage()
            val call = probeCall(http, request, stage, h1)
            probe = call
            call.enqueue(object : Callback {
                override fun onResponse(call: Call, response: Response) {
                    try {
                        finish(response.use { landingResult(it) })
                    } catch (e: IOException) {
                        onFailure(call, e)
                    }
                }
                override fun onFailure(call: Call, e: IOException) = finish(ProbeResult(stage.failure(e)))

                private fun finish(result: ProbeResult) {
                    loop.post {
                        if (closed) return@post
                        probe = null
                        report += "$label · ${result.message}\n"
                        if (h1 && !result.verified) {
                            checkHttps(request, false)
                        } else if (token.text.isBlank()) {
                            stop("未检查 WSS · 填入口令可继续检查")
                        } else {
                            status.text = report + "正在检查 WSS…"
                            report += "WSS · "
                            connectGateway()
                        }
                    }
                }
            })
        }

        fun start() {
            if (mode == "check") {
                val request = landingRequest(endpoint.text.toString())
                if (request != null) checkHttps(request, true) else connectGateway()
                return
            }
            val external = source.isChecked
            texture.alpha = if (external) 0f else 1f
            if (external) {
                val cam = Board(ip.text.toString().trim())
                board = cam
                poll(cam)
            } else {
                val cam = Camera.open()
                camera = cam
                val info = Camera.CameraInfo()
                Camera.getCameraInfo((0 until Camera.getNumberOfCameras()).first {
                    Camera.getCameraInfo(it, info)
                    info.facing == Camera.CameraInfo.CAMERA_FACING_BACK
                }, info)
                cam.setDisplayOrientation(info.orientation)
                cam.setPreviewTexture(requireNotNull(texture.surfaceTexture))
                cam.startPreview()
                phone()
            }
            if ((mode == "echo" || mode == "live") && !connectGateway()) return
            watchdog()
        }

        private fun watchdog() {
            if (closed) return
            if (SystemClock.elapsedRealtime()-last > 3000) return stop("画面中断，已停止")
            loop.postDelayed({ watchdog() }, 500)
        }

        private fun poll(cam: Board) {
            if (closed) return
            thread {
                try {
                    val stamp = SystemClock.elapsedRealtime()
                    val (bitmap, bytes) = cam.read()
                    loop.post {
                        if (!closed) {
                            image.setImageBitmap(bitmap)
                            frame(stamp, bytes)
                            loop.postDelayed({ poll(cam) }, 500)
                        }
                    }
                } catch (_: Exception) { fail("取图失败，检查 Wi-Fi、IP 和 /capture") }
            }
        }

        private var prior = -1L
        private fun phone() {
            if (closed) return
            val stamp = SystemClock.elapsedRealtime()
            val ts = texture.surfaceTexture?.timestamp ?: 0L
            if (ts != 0L && ts != prior) {
                prior = ts
                val bitmap = texture.getBitmap(480,640)
                if (bitmap != null) {
                    val bytes = ByteArrayOutputStream()
                    bitmap.compress(Bitmap.CompressFormat.JPEG, 75, bytes)
                    bitmap.recycle()
                    frame(stamp, bytes.toByteArray())
                }
            }
            loop.postDelayed({ phone() },500)
        }

        private fun frame(stamp: Long, bytes: ByteArray) {
            last = stamp
            frames++
            val socket = ws
            if (mode == "local") {
                if (voice == null) startVoice(null)
            } else if (socket == null) status.text = "本地预览 · 未收音"
            else if (ready && socket.queueSize() < 64000) {
                if (!socket.send(packet('J', stamp, bytes))) return stop("上传失败")
                sent++
                if (voice == null) startVoice(socket)
            }
            stats.text = "采集 $frames · 发送 $sent · ${bytes.size/1024} KB"
        }

        private fun startVoice(socket: WebSocket?) {
            try {
                previousMode = audio.mode
                val v = Voice(this@MainActivity)
                voice = v
                audio.mode = AudioManager.MODE_IN_COMMUNICATION
                if (Build.VERSION.SDK_INT >= 31) {
                    val device = audio.availableCommunicationDevices.firstOrNull {
                        it.type == AudioDeviceInfo.TYPE_BLUETOOTH_SCO || it.type == AudioDeviceInfo.TYPE_BLE_HEADSET
                    }
                    if (device != null) bluetooth = audio.setCommunicationDevice(device)
                }
                v.start(socket, { fail("音频或网络异常") }) {
                    loop.post {
                        if (!closed) {
                            status.text = "正在回放，确认声音来自耳机"
                            loop.postDelayed({ stop("自检结束 · 请确认画面和声音") }, 2700)
                        }
                    }
                }
                status.text = if(socket == null) "开始录音，请说话" else if(mode=="echo") "请说话，回放前两秒" else "对话中 · 请提问"
            } catch (_: Exception) { stop("无法启动音频，请检查耳机与录音权限"); return }
        }

        override fun onMessage(webSocket: WebSocket, bytes: okio.ByteString) {
            loop.post { if (!closed && voice?.play(bytes) == false) stop("播放积压") }
        }
        override fun onMessage(webSocket: WebSocket, text: String) {
            loop.post {
                if (!closed) when (text) {
                    "ready" -> {
                        ready = true
                        if (mode == "check") stop("连接成功 · 网关和口令有效，可以测试回声")
                    }
                    "interrupt" -> voice?.interrupt()
                    "no_key" -> stop("网关未配置模型密钥")
                    "model_error" -> stop("模型拒绝请求，请检查账户和模型权限")
                    "stale" -> stop("画面过期，请检查网络")
                    else -> if (text.startsWith("frame:")) status.text = "回声测试 · 网关收到 ${text.substringAfter(':')} 帧"
                }
            }
        }
        override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
            fail(gatewayFailure(t, response?.code))
        }
        override fun onClosing(webSocket: WebSocket, code: Int, reason: String) {
            fail("会话已关闭 ($code)")
        }
    }
}
