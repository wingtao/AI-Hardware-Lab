@file:Suppress("DEPRECATION")
package lab.vision

import android.Manifest.permission.*
import android.app.Activity
import android.app.AlertDialog
import android.content.pm.PackageManager
import android.graphics.*
import android.hardware.Camera
import android.media.AudioDeviceInfo
import android.media.AudioManager
import android.os.*
import android.text.InputType
import android.text.Editable
import android.text.TextWatcher
import android.view.inputmethod.InputMethodManager
import android.view.*
import android.widget.*
import okhttp3.*
import okio.ByteString
import java.io.ByteArrayOutputStream
import java.io.IOException
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicReference
import kotlin.concurrent.thread

class MainActivity : Activity() {
    private val pairing by lazy { Pairing(this) }
    private lateinit var assistant: Assistant
    private lateinit var scroll: ScrollView
    private lateinit var forget: Button
    private lateinit var stopButton: Button
    private val modes = mutableMapOf<String, Button>()
    private val http = OkHttpClient.Builder().followRedirects(false)
        .pingInterval(10, TimeUnit.SECONDS).build()
    private lateinit var source: Switch
    private lateinit var ip: EditText
    private lateinit var compatible: Switch
    private lateinit var recentButton: Button
    private val cameraPrefs by lazy { getSharedPreferences("cameras", MODE_PRIVATE) }
    private lateinit var history: CameraHistory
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
        scroll = ScrollView(this).apply { addView(root) }
        setContentView(scroll)
        fun label(s: String, size: Float = 15f) = TextView(this).apply {
            text = s; textSize = size; setTextColor(0xff153e43.toInt())
            root.addView(this)
        }
        fun field(title: String) = EditText(this).apply {
            hint = title; setSingleLine(); controls.add(this); root.addView(this)
        }
        label("随身视觉助理", 25f)
        val advanced = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        val sourceStart = root.childCount
        source = Switch(this).apply {
            text = "使用 ESP32 外接摄像头"; controls.add(this); root.addView(this)
        }
        history = CameraHistory.restore(cameraPrefs.getBoolean("external", false),
            cameraPrefs.getString("recent", null).orEmpty())
        val addressRow = LinearLayout(this).apply {
            visibility = View.GONE
            root.addView(this)
        }
        ip = EditText(this).apply {
            hint = "开发板 IP，例如 192.168.1.25"
            setSingleLine()
            setSelectAllOnFocus(true)
            importantForAutofill = View.IMPORTANT_FOR_AUTOFILL_NO
            controls.add(this)
            addressRow.addView(this, LinearLayout.LayoutParams(0, -2, 1f))
        }
        recentButton = Button(this).apply {
            text = "最近 IP"
            visibility = if (history.recent.isEmpty()) View.GONE else View.VISIBLE
            setOnClickListener { showRecentBoards() }
            controls.add(this)
            addressRow.addView(this)
        }
        compatible = Switch(this).apply {
            text = "热点兼容模式 · 单帧约 3 帧/秒"
            visibility = View.GONE
            controls.add(this)
            root.addView(this)
        }
        source.setOnCheckedChangeListener { _, on ->
            addressRow.visibility = if (on) View.VISIBLE else View.GONE
            compatible.visibility = addressRow.visibility
        }
        history.recent.firstOrNull()?.let(::selectBoard)
        source.isChecked = history.external
        while(root.childCount > sourceStart) {
            val item = root.getChildAt(sourceStart)
            root.removeView(item)
            advanced.addView(item)
        }
        texture = TextureView(this)
        image = ImageView(this)
        root.addView(FrameLayout(this).apply {
            setBackgroundColor(0xff11292c.toInt())
            addView(texture); addView(image)
        }, -1, dp(210))
        status = label("首次使用请填写网关口令，点「检查连接」", 17f).apply {
            minLines = 2
            accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE
        }
        stats = label("回声只回放录音，AI 对话才会回答问题", 14f)
        root.addView(Button(this).apply {
            text="AI 对话"
            textSize=19f
            setTextColor(Color.WHITE)
            backgroundTintList=android.content.res.ColorStateList.valueOf(0xff11655c.toInt())
            setOnClickListener { begin("live") }
            modes["live"]=this
        },-1,dp(64))
        root.addView(Button(this).apply {
            text="工作旁听与纪要"
            setOnClickListener { openMinutes(false) }
        })
        val buttons = LinearLayout(this)
        advanced.addView(buttons)
        for ((title, mode) in listOf("仅预览" to "", "回声" to "echo")) {
            val button = Button(this).apply {
                text = title; setOnClickListener { begin(mode) }
            }
            modes[mode] = button
            buttons.addView(button, LinearLayout.LayoutParams(0,-2,1f))
        }
        stopButton = Button(this).apply {
            text = "停止采集"; isEnabled = false
            setOnClickListener { active?.stop("已停止 · 可重新选择模式") }
            root.addView(this)
        }
        assistant = Assistant(this, root)
        label("直接说“看到台灯叫我一声”，或者问问眼前的东西。",15f)
        advanced.addView(stats.also { root.removeView(it) })
        advanced.visibility = if(pairing.address==null) View.VISIBLE else View.GONE
        root.addView(Button(this).apply {
            text="设置与调试"
            setOnClickListener { advanced.visibility=if(advanced.visibility==View.VISIBLE) View.GONE else View.VISIBLE }
        })
        root.addView(advanced)
        val fieldsStart = root.childCount
        label("预览不收音。回声和对话会上传画面与语音，对话会调用付费模型。请先征得同意，切到后台自动停止。", 13f)
        endpoint = field("网关地址 wss://…").apply { setText(pairing.address ?: getString(R.string.gateway_default)) }
        token = field("网关口令，非模型密钥").apply {
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_PASSWORD
            isSaveEnabled = false
            importantForAutofill = View.IMPORTANT_FOR_AUTOFILL_NO
        }
        fun action(title: String, click: () -> Unit) = Button(this).apply {
            text = title
            setOnClickListener { click() }
            controls.add(this)
            root.addView(this)
        }
        action("检查连接 · 不开相机和麦克风") { begin("check") }
        forget = action("忘记口令") {
            token.text.clear()
            status.text = try {
                assistant.clearAgenda()
                pairing.forget()
                "已清除本机配对 · 重新连接需要输入口令"
            } catch (_: Exception) { "清除失败，请在系统设置中清除应用数据" }
            updateHint()
            scroll.scrollTo(0, 0)
        }
        action("本机自检 · 录音 2 秒后回放") { begin("local") }
        while(root.childCount > fieldsStart) {
            val item = root.getChildAt(fieldsStart)
            root.removeView(item)
            advanced.addView(item)
        }
        assistant.settings(advanced,{endpoint.text.toString()}) { active?.stop("已停止对话") }
        updateHint()
        if (pairing.matches(endpoint.text.toString())) status.text = "已配对 · 可直接点「AI 对话」"
        endpoint.addTextChangedListener(object : TextWatcher {
            override fun beforeTextChanged(s: CharSequence?, start: Int, count: Int, after: Int) {}
            override fun onTextChanged(s: CharSequence?, start: Int, before: Int, count: Int) {}
            override fun afterTextChanged(s: Editable?) {
                token.text.clear()
                updateHint()
                status.text = if (pairing.matches(s.toString())) "已配对 · 可直接点「AI 对话」" else "地址已变更，请输入对应网关口令"
            }
        })
    }

    private fun selectBoard(setting: BoardSetting) {
        ip.setText(setting.ip)
        compatible.isChecked = setting.compatible
    }

    private fun showRecentBoards() {
        val saved = history.recent
        val labels = saved.map { if (it.compatible) "${it.ip} · 热点兼容" else it.ip }
        AlertDialog.Builder(this)
            .setTitle("最近使用的开发板 IP")
            .setItems(labels.toTypedArray()) { _, index -> selectBoard(saved[index]) }
            .setNeutralButton("清除记录") { _, _ ->
                saveHistory(CameraHistory())
                ip.text.clear()
                compatible.isChecked = false
                status.text = "开发板 IP 已清除 · 网关配对不变"
            }
            .setNegativeButton("取消", null)
            .show()
    }

    private fun saveHistory(next: CameraHistory) {
        if (next == history) return
        history = next
        val editor = cameraPrefs.edit()
        if (next.recent.isEmpty()) editor.clear()
        else editor.putBoolean("external", next.external).putString("recent", next.encodeRecent())
        editor.apply()
        recentButton.visibility = if (next.recent.isEmpty()) View.GONE else View.VISIBLE
    }

    private fun updateHint() {
        token.hint = if (pairing.matches(endpoint.text.toString())) "已保存口令 · 留空使用，输入可更换" else "网关口令 · 云端验证后保存在本机"
        forget.visibility = if (pairing.address != null) View.VISIBLE else View.GONE
    }

    private fun begin(mode: String) {
        if (active?.mode == mode || pending != null) return
        active?.stop("正在切换模式…")
        getSystemService(InputMethodManager::class.java)?.hideSoftInputFromWindow(token.windowToken, 0)
        currentFocus?.clearFocus()
        scroll.scrollTo(0, 0)
        if ((mode == "echo" || mode == "live") && token.text.isBlank() && !pairing.matches(endpoint.text.toString())) {
            status.text = "请先在下方填入网关口令，点「检查连接」"
            return
        }
        if (mode=="live" && !assistant.ready(endpoint.text.toString())) {
            assistant.permissions(endpoint.text.toString()) { begin("live") }
            return
        }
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
        modes[mode]?.isEnabled = false
        stopButton.isEnabled = true
        stopButton.text = if (mode == "check") "取消检查" else "停止采集"
        stats.text = ""
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        status.text = when (mode) {
            "check" -> "正在检查网关和口令…"
            "live" -> "正在连接 AI · 看到「已就绪」再提问"
            "echo" -> "正在连接回声 · 准备说「一二三」"
            else -> "等待第一帧…"
        }
        try { run.start() } catch (_: Exception) { run.stop("启动失败，请检查地址、权限和相机") }
    }

    override fun onRequestPermissionsResult(code: Int, names: Array<out String>, results: IntArray) {
        super.onRequestPermissionsResult(code,names,results)
        if (code==16) return assistant.notificationResult()
        val mode = pending ?: return
        pending = null
        if (results.isNotEmpty() && results.all { it == PackageManager.PERMISSION_GRANTED }) begin(mode)
        else status.text = "缺少采集权限"
    }

    private fun openMinutes(consent: Boolean) {
        if (!pairing.matches(endpoint.text.toString())) {
            status.text="请先检查连接并配对网关"
            return
        }
        active?.stop("已停止对话")
        startActivity(android.content.Intent(this,MinutesActivity::class.java).putExtra("consent",consent))
    }

    override fun onResume() {
        super.onResume()
        assistant.restoreAgenda()
    }

    override fun onPause() {
        active?.stop("页面离开，采集已停止")
        super.onPause()
    }

    private class Preview(val stamp: Long, val bitmap: Bitmap, val bytes: ByteArray, val stream: Boolean)

    private inner class Run(val mode: String) : WebSocketListener() {
        private val useAgent = mode == "live" && assistant.enabled
        private val loop = Handler(Looper.getMainLooper())
        private var feedback: Feedback? = null
        private var startingVoice = false
        private var acknowledged = 0
        private var board: Board? = null
        private var selectedBoard: BoardSetting? = null
        private val pendingFrame = AtomicReference<Preview?>()
        private val rate = PreviewRate()
        private val upload = ImagePacer()
        private var previewInfo = ""
        private var nextStats = 0L
        private var camera: Camera? = null
        private var ws: WebSocket? = null
        private var probe: Call? = null
        private var report = ""
        private var voice: Voice? = null
        private var ready = false
        private var last = SystemClock.elapsedRealtime()
        private var retrying = false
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
            // Stop uploads before tearing down native devices. One failed release must
            // never skip the remaining devices or leave controls permanently disabled.
            runCatching { board?.cancel() }
            pendingFrame.set(null)
            runCatching { probe?.cancel() }
            runCatching { ws?.cancel() }
            if (useAgent) runCatching { assistant.close() }
            voice?.close()
            if (voice != null) {
                if (Build.VERSION.SDK_INT >= 31 && bluetooth) runCatching { audio.clearCommunicationDevice() }
                runCatching { audio.mode = previousMode }
            }
            runCatching { camera?.stopPreview() }
            runCatching { camera?.release() }
            camera = null
            texture.alpha = 0f
            image.setImageDrawable(null)
            controls.forEach { it.isEnabled = true }
            modes.values.forEach { it.isEnabled = true }
            stopButton.isEnabled = false
            stopButton.text = "停止采集"
            window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
            status.text = report + reason
            stats.text = ""
        }

        private fun fail(message: String) { loop.post { stop(message) } }

        private fun connectGateway(): Boolean {
            val request = try {
                val base = endpoint.text.toString()
                val secret = token.text.toString().trim().ifEmpty {
                    try { pairing.read(base).orEmpty() } catch (_: Exception) {
                        stop("无法读取口令，请点「忘记口令」并重新配对")
                        return false
                    }
                }
                gatewayRequest(base, secret, mode).let { if (useAgent) assistant.request(it) else it }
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
                        } else if (token.text.isBlank() && !pairing.matches(endpoint.text.toString())) {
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
                val selected = try { BoardSetting(ip.text.toString().trim(), compatible.isChecked) }
                catch (_: IllegalArgumentException) { return stop("请输入开发板的局域网 IP，只填数字和点") }
                selectedBoard = selected
                val cam = Board(selected.ip, compatible = selected.compatible)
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
                val surface = requireNotNull(texture.surfaceTexture)
                prior = surface.timestamp
                cam.setPreviewTexture(surface)
                cam.startPreview()
                loop.post { phone() }
            }
            if ((mode == "echo" || mode == "live") && !connectGateway()) return
            watchdog()
        }

        private fun watchdog() {
            if (closed) return
            if (feedback?.finishedCapture == true) return
            val cam = board
            val age = SystemClock.elapsedRealtime() - last
            when (frameState(age, cam != null && mode.isEmpty())) {
                FrameState.STOP -> {
                    if (cam == null) return stop("画面中断，已停止")
                    val reason = cam.issue ?: "未收到新画面"
                    val hint = if (compatible.isChecked) "检查热点设备和 IP" else "可试热点兼容模式"
                    return stop("$reason，已停止 · $hint")
                }
                FrameState.RETRYING -> {
                    if (!retrying) {
                        retrying = true
                        image.setImageDrawable(null)
                        stats.text = ""
                    }
                    status.text = "${cam?.issue ?: "等待新画面"} · 正在重试（${age / 1000} 秒）"
                }
                FrameState.ACTIVE -> Unit
            }
            loop.postDelayed({ watchdog() }, 500)
        }

        private fun poll(cam: Board) {
            thread(name = "board-preview") {
                try {
                    val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
                    cam.receive(SystemClock::elapsedRealtime) { stamp, bytes, stream ->
                        BitmapFactory.decodeByteArray(bytes, 0, bytes.size, bounds)
                        if (bounds.outWidth !in 1..1280 || bounds.outHeight !in 1..1280)
                            throw java.net.ProtocolException()
                        val bitmap = BitmapFactory.decodeByteArray(bytes, 0, bytes.size)
                            ?: throw java.net.ProtocolException()
                        if (closed || cam.cancelled) return@receive
                        // At most one undrawn frame. A busy UI must not replay a backlog.
                        val old = pendingFrame.getAndSet(Preview(stamp, bitmap, bytes, stream))
                        if (old == null) loop.post { drawLatest() } else old.bitmap.recycle()
                    }
                } catch (_: Exception) {
                    if (!closed && !cam.cancelled) fail("取图失败，检查 Wi-Fi、IP 和 /capture")
                }
            }
        }

        private fun drawLatest() {
            val item = pendingFrame.getAndSet(null) ?: return
            if (closed || feedback?.finishedCapture == true) return
            val now = SystemClock.elapsedRealtime()
            if (now - item.stamp >= 2000) return
            image.setImageBitmap(item.bitmap)
            rate.displayed(now)
            previewInfo = (if (item.stream) "连续流" else "单帧") + " · " + rate.label
            frame(item.stamp, item.bytes)
        }

        private var prior = -1L
        private fun phone() {
            try { samplePhone() } catch (_: Exception) { stop("手机画面读取失败，请重新预览") }
        }

        private fun samplePhone() {
            if (closed || feedback?.finishedCapture == true) return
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
            // A slow but fresh snapshot just reached the screen. Measure the local
            // preview gap from display, retaining capture time for audio sessions.
            last = if (board != null && mode.isEmpty()) SystemClock.elapsedRealtime() else stamp
            frames++
            if (feedback?.finishedCapture == true) return
            // Only a fresh decoded frame can promote an address, never typing or a failed request.
            if (frames == 1) saveHistory(history.afterFrame(selectedBoard))
            val socket = ws
            if (mode == "local") {
                prepareVoice(null)
            } else if (mode.isEmpty()) {
                if (frames == 1 || retrying) {
                    status.text = when {
                        retrying -> "画面已恢复 · 未收音"
                        board != null -> "本地预览 · IP 已记住 · 未收音"
                        else -> "本地预览 · 未收音"
                    }
                    retrying = false
                }
            } else if (socket != null && ready && upload.allow(SystemClock.elapsedRealtime(), socket.queueSize())) {
                if (!socket.send(packet('J', stamp, bytes))) return stop("上传失败")
                sent++
                prepareVoice(socket)
            }
            if (!closed && voice == null && stamp >= nextStats) {
                nextStats = stamp + 300
                stats.text = if (board == null) "采集 $frames 帧 · 发送 $sent 帧"
                    else "$previewInfo · 采集 $frames 帧"
            }
        }

        private fun prepareVoice(socket: WebSocket?) {
            if (startingVoice) return
            startingVoice = true
            if (mode == "live") startVoice(socket) else {
                status.text = "准备录音 · 1 秒后请说「一二三」"
                loop.postDelayed({ if (!closed) startVoice(socket) }, 1000)
            }
        }

        private fun startVoice(socket: WebSocket?) {
            try {
                previousMode = audio.mode
                val v = Voice(this@MainActivity)
                voice = v
                audio.mode = AudioManager.MODE_IN_COMMUNICATION
                if (Build.VERSION.SDK_INT >= 31) runCatching {
                    val device = audio.availableCommunicationDevices.firstOrNull {
                        it.type == AudioDeviceInfo.TYPE_BLUETOOTH_SCO || it.type == AudioDeviceInfo.TYPE_BLE_HEADSET
                    }
                    if (device != null) bluetooth = audio.setCommunicationDevice(device)
                }
                val state = Feedback(mode, SystemClock.elapsedRealtime())
                feedback = state
                v.start(socket, state.single, ::fail) {
                    loop.post {
                        if (!closed) {
                            board?.cancel()
                            state.recorded()
                            if (socket == null) state.reply(SystemClock.elapsedRealtime())
                        }
                    }
                }
                refresh(v, state)
            } catch (_: Exception) { stop("无法启动音频，请检查耳机与录音权限") }
        }

        private fun refresh(v: Voice, state: Feedback) {
            if (closed) return
            val now = SystemClock.elapsedRealtime()
            val playing = try { v.playing() } catch (_: Exception) { return stop("播放中断，请检查耳机") }
            val level = v.level()
            val prompt = state.prompt(now, level, playing)
            state.endReason(now, playing)?.let { return stop(it) }
            if (status.text.toString() != prompt) status.text = prompt
            val input = when {
                state.finishedCapture -> "录音已停"
                level > 2000 -> "麦克风 较强"
                level > 100 -> "麦克风 有声"
                else -> "麦克风 安静"
            }
            val counter = when (mode) {
                "echo" -> "已收 $acknowledged 帧"
                "local" -> "本机 $frames 帧"
                else -> "已发 $sent 帧"
            }
            val route = runCatching { v.route() }.getOrDefault("系统音频")
            val preview = if (board == null || state.finishedCapture) "" else "\n$previewInfo"
            stats.text = "$input · $route · $counter$preview"
            loop.postDelayed({ refresh(v, state) }, 200)
        }

        override fun onMessage(webSocket: WebSocket, bytes: ByteString) {
            loop.post {
                if (closed) return@post
                val state = feedback ?: return@post
                if (voice?.play(bytes) != true) return@post stop("播放积压，请重新连接")
                state.reply(SystemClock.elapsedRealtime())
            }
        }

        override fun onMessage(webSocket: WebSocket, text: String) {
            loop.post {
                if (!closed) when (text) {
                    "ready" -> {
                        if (ready) return@post
                        ready = true
                        if (useAgent) assistant.connect({ ws?.send(it) == true },
                            { voice?.playing() != false }, { voice?.muteForReminder = it },
                            { voice?.route() in setOf("蓝牙耳机","有线耳机") })
                        val base = endpoint.text.toString()
                        if (token.text.isNotBlank() && pairingAddress(base) != null) {
                            try {
                                pairing.remember(base, token.text.toString().trim())
                                token.text.clear()
                                updateHint()
                            } catch (_: Exception) {
                                report += "本机未能保存口令 · "
                                Toast.makeText(this@MainActivity, "本机未能保存口令，下次需重新输入", Toast.LENGTH_LONG).show()
                            }
                        }
                        status.text = "网关已连接 · 正在准备画面与麦克风…"
                        if (mode == "check") stop(if (pairing.matches(base) && token.text.isBlank())
                            "已配对并保存口令 · 可点「回声」或「AI 对话」" else "连接成功 · 可点「回声」或「AI 对话」")
                    }
                    "interrupt" -> {
                        if (useAgent) assistant.speaking()
                        try { voice?.interrupt() } catch (_: Exception) { return@post stop("播放中断，请重新连接") }
                        feedback?.heard(SystemClock.elapsedRealtime())
                    }
                    "no_key" -> stop("网关未配置模型密钥")
                    "model_error" -> stop("模型拒绝请求，请检查账户和模型权限")
                    "stale" -> stop("画面过期，请检查网络")
                    else -> if (useAgent && text.startsWith("pa:")) {
                        runCatching { val msg = org.json.JSONObject(text.drop(3))
                            if (msg.optString("type")=="minutes_enter") openMinutes(true)
                            else assistant.receive(msg)
                            if (msg.optString("type") == "paused") stop("自动记忆已暂停，重新点 AI 对话可继续") }
                            .onFailure { stop("助理协议异常") }
                    } else if (text.startsWith("frame:")) acknowledged = text.substringAfter(':').toIntOrNull() ?: acknowledged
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
