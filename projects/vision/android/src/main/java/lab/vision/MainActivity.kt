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
    private lateinit var home: LinearLayout
    private lateinit var settings: LinearLayout
    private lateinit var modeLabel: TextView
    private lateinit var previewLabel: TextView
    private lateinit var secondary: LinearLayout
    private lateinit var forget: Button
    private lateinit var retryButton: Button
    private lateinit var stopButton: Button
    private lateinit var settingsStop: Button
    private val modes = mutableMapOf<String, Button>()
    private val http = OkHttpClient.Builder().followRedirects(false)
        .pingInterval(10, TimeUnit.SECONDS).build()
    private lateinit var source: Switch
    private lateinit var ip: EditText
    private lateinit var compatible: Switch
    private lateinit var recentButton: Button
    private val cameraPrefs by lazy { getSharedPreferences("cameras", MODE_PRIVATE) }
    private lateinit var history: CameraHistory
    private lateinit var endpoint: String
    private var localToken = "" // Loopback development only. Never persist a non-TLS pairing.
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
        endpoint = pairing.address ?: getString(R.string.gateway_default)
        val content = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(18),dp(38),dp(18),dp(36))
            setBackgroundColor(0xfff5f9f8.toInt())
        }
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            content.addView(this)
        }
        home = root
        scroll = ScrollView(this).apply { isFillViewport = true; addView(content) }
        setContentView(scroll)
        fun label(s: String, size: Float = 15f) = TextView(this).apply {
            text = s; textSize = size; setTextColor(0xff153e43.toInt())
            root.addView(this)
        }
        fun LinearLayout.action(title: String, run: () -> Unit): Button {
            val button = Button(this@MainActivity).apply {
                text = title
                isAllCaps = false
                setOnClickListener { run() }
            }
            addView(button, if (orientation==LinearLayout.HORIZONTAL)
                LinearLayout.LayoutParams(0,dp(52),1f) else LinearLayout.LayoutParams(-1,dp(52)))
            return button
        }
        fun LinearLayout.heading(title: String) {
            addView(TextView(this@MainActivity).apply {
                text=title; textSize=17f
                setPadding(dp(4),dp(16),0,dp(6))
                setTextColor(0xff15564b.toInt())
                setTypeface(null,Typeface.BOLD)
            })
        }
        val header=LinearLayout(this)
        root.addView(header)
        header.addView(TextView(this).apply {
            text="随身视觉助理"; textSize=22f; setTextColor(0xff123d3a.toInt())
            setTypeface(null,Typeface.BOLD)
        },LinearLayout.LayoutParams(0,-2,1f))
        header.addView(Button(this, null, android.R.attr.borderlessButtonStyle).apply {
            text="设置与隐私";setTextColor(0xff126459.toInt())
            setOnClickListener { showSettings(true) }
        })
        modeLabel=label("",14f).apply { setPadding(0,0,0,dp(16)) }
        settings=LinearLayout(this).apply {
            orientation=LinearLayout.VERTICAL;visibility=View.GONE;content.addView(this)
        }
        settings.action("返回对话") { showSettings(false) }
        settings.heading("助理与隐私")
        val advanced = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        advanced.heading("摄像头与调试")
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
        texture = TextureView(this).apply { alpha=0f }
        image = ImageView(this)
        previewLabel = TextView(this).apply {
            gravity = Gravity.CENTER; textSize=16f;setTextColor(0xffceebe5.toInt())
            text="相机和麦克风已关闭"
        }
        root.addView(FrameLayout(this).apply {
            background = android.graphics.drawable.GradientDrawable().apply {
                cornerRadius=dp(18).toFloat();setColor(0xff123b3b.toInt())
            }
            clipToOutline=true
            addView(texture);addView(image);addView(previewLabel)
        }, -1, dp(218))
        status = label("", 16f).apply {
            setPadding(0,dp(14),0,dp(10))
            minLines = 2
            accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE
        }
        stats = TextView(this).apply { textSize=14f }
        retryButton = root.action("重试") {}.apply { visibility = View.GONE }
        modes["live"] = root.action("AI 对话") { begin("live") }.apply {
            textSize=19f;setTextColor(Color.WHITE)
            backgroundTintList=android.content.res.ColorStateList.valueOf(0xff11655c.toInt())
            layoutParams.height=dp(64)
        }
        stopButton = root.action("停止采集") { active?.stop("已停止 · 可以重新开始对话") }.apply {
            visibility=View.GONE; textSize=18f;setTextColor(Color.WHITE)
            backgroundTintList=android.content.res.ColorStateList.valueOf(0xffa23630.toInt())
            layoutParams.height=dp(64)
        }
        secondary=LinearLayout(this)
        root.addView(secondary)
        secondary.action("本次私密问答") {
            if (!paired()) { pair(); return@action }
            AlertDialog.Builder(this)
                .setTitle("本次不使用个人记忆")
                .setMessage("音视频仍会发送至东京和百炼进行付费问答。请先征得在场者同意。本次不读取或写入个人记忆，不执行新委托。既有定时提醒不变。")
                .setPositiveButton("开始私密问答") { _,_ -> begin("private") }
                .setNegativeButton("返回",null).show()
        }
        secondary.action("工作纪要") { openMinutes() }
        assistant = Assistant(this, root)
        settingsStop=settings.action("停止采集并返回") { active?.stop("已停止采集");showSettings(false) }
        settings.action("对话模式与隐私") {
            active?.stop("已停止对话")
            assistant.privacy(endpoint) {
                idle();showSettings(false)
            }
        }
        settings.heading("连接")
        controls.add(settings.action("配对网关 / 检查连接") { pair() })
        forget = settings.action("忘记口令") {
            AlertDialog.Builder(this).setTitle("忘记网关口令？")
                .setMessage("将清除本机配对和定时提醒。云端历史记录不会删除。")
                .setPositiveButton("确认忘记") { _,_ ->
                    try {
                        pairing.forget()
                        assistant.clearAgenda()
                        localToken=""
                        endpoint=getString(R.string.gateway_default)
                        idle()
                    } catch (_: Exception) { status.text="未能清除配对" }
                    showSettings(false)
                }.setNegativeButton("返回",null).show()
        }
        controls.add(forget)
        val tools=LinearLayout(this)
        advanced.addView(tools)
        for ((title, mode) in listOf("仅预览" to "", "回声" to "echo")) {
            modes[mode] = tools.action(title) { begin(mode) }
        }
        advanced.action("本机自检 · 录音 2 秒后回放") { begin("local") }
        advanced.addView(stats)
        settings.addView(advanced)
        settings.heading("记录管理")
        assistant.settings(settings)
        settings.addView(TextView(this).apply {
            text="随身视觉助理  "+packageManager.getPackageInfo(packageName,0).versionName
            gravity=Gravity.CENTER;setPadding(0,dp(24),0,0)
        })
        idle()
    }

    private fun paired() = pairing.matches(endpoint) || localToken.isNotEmpty()

    private fun idle() {
        retryButton.visibility = View.GONE
        retryButton.setOnClickListener(null)
        settingsStop.visibility=View.GONE
        val linked=paired()
        forget.visibility=if (linked) View.VISIBLE else View.GONE
        modes.getValue("live").text=if (linked) "AI 对话" else "配对网关"
        modeLabel.text=if (linked) "已配对  ·  "+assistant.mode(endpoint) else "首次连接"
        status.text=when {
            !linked -> "先配对网关。检查连接时不会开启摄像头和麦克风。"
            assistant.enabled -> "可以问“我面前是什么”，或说“看到台灯提醒我”。"
            else -> "点「AI 对话」，问问眼前的东西。"
        }
    }

    private fun showSettings(open: Boolean) {
        home.visibility=if (open) View.GONE else View.VISIBLE
        settings.visibility=if (open) View.VISIBLE else View.GONE
        scroll.scrollTo(0,0)
    }

    @Deprecated("Legacy Android back navigation")
    override fun onBackPressed() {
        if (settings.visibility==View.VISIBLE) showSettings(false) else super.onBackPressed()
    }

    private fun pair() {
        if (active!=null) return
        val fields=LinearLayout(this).apply {
            orientation=LinearLayout.VERTICAL;setPadding(dp(22),dp(4),dp(22),0)
        }
        fun field(title: String)=EditText(this).apply {
            hint=title; setSingleLine(); isSaveEnabled=false
            importantForAutofill=View.IMPORTANT_FOR_AUTOFILL_NO
            imeOptions=android.view.inputmethod.EditorInfo.IME_FLAG_NO_PERSONALIZED_LEARNING
            fields.addView(this)
        }
        val address=field("网关地址").apply { setText(endpoint) }
        val secret=field(if (paired()) "留空使用已配对口令" else "输入网关口令").apply {
            inputType=InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_PASSWORD
        }
        address.addTextChangedListener(object: android.text.TextWatcher {
            override fun beforeTextChanged(s: CharSequence?, start: Int, count: Int, after: Int) {}
            override fun onTextChanged(s: CharSequence?, start: Int, before: Int, count: Int) {}
            override fun afterTextChanged(s: android.text.Editable?) { secret.text.clear() }
        })
        val dialog=AlertDialog.Builder(this).setTitle("配对网关")
            .setMessage("仅输入网关口令，不要填写模型密钥。验证通过后加密保存在本机。")
            .setView(fields)
            .setPositiveButton("检查连接") { _,_ ->
                val base=address.text.toString().trim()
                val key=secret.text.toString().trim()
                secret.text.clear()
                begin("check",base,key)
            }.setNegativeButton("取消",null).create()
        dialog.window!!.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
        dialog.setOnDismissListener { secret.text.clear() }
        dialog.show()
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

    private fun begin(selection: String, base: String=endpoint, key: String="", recovering: Boolean=false) {
        val privateSession=selection=="private"
        val mode=if (privateSession) "live" else selection
        if (active?.mode == mode || pending != null) return
        active?.stop("正在切换模式…")
        getSystemService(InputMethodManager::class.java)?.hideSoftInputFromWindow(scroll.windowToken, 0)
        currentFocus?.clearFocus()
        showSettings(false)
        if ((mode=="echo" || mode=="live") && !paired()) { pair();return }
        if (selection=="live" && !assistant.ready(endpoint)) {
            assistant.permissions(endpoint) { idle(); begin("live") }
            return
        }
        val missing = if (mode == "check") emptyList() else listOfNotNull(if (!source.isChecked) CAMERA else null,
            if (mode.isNotEmpty()) RECORD_AUDIO else null)
            .filter { checkSelfPermission(it) != PackageManager.PERMISSION_GRANTED }
        if (missing.isNotEmpty()) {
            pending = selection
            requestPermissions(missing.toTypedArray(), 1)
            return
        }
        retryButton.visibility = View.GONE
        retryButton.setOnClickListener(null)
        val run = Run(mode,privateSession,base,key,recovering)
        modeLabel.text=when {
            privateSession -> "私密问答  ·  本次不使用个人记忆"
            mode=="live" -> assistant.mode(endpoint)+"  ·  前台音视频"
            mode=="check" -> "网关连接"
            mode.isEmpty() -> "本地预览"
            else -> "音视频测试"
        }
        modes.getValue("live").visibility=View.GONE
        secondary.visibility=View.GONE
        stopButton.visibility=View.VISIBLE
        settingsStop.visibility=View.VISIBLE
        previewLabel.visibility=if (mode=="check") View.VISIBLE else View.GONE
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

    private fun openMinutes() {
        if (!pairing.matches(endpoint)) {
            pair()
            return
        }
        active?.stop("已停止对话")
        startActivity(android.content.Intent(this,MinutesActivity::class.java))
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

    private inner class Run(val mode: String, private val privateSession: Boolean, val base: String, var key: String, val recovering: Boolean) : WebSocketListener() {
        private val useAgent = usesAssistant(mode,privateSession,assistant.enabled)
        private val loop = Handler(Looper.getMainLooper())
        private var feedback: Feedback? = null
        private var preparingVoice = false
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
        private var slowFrame = false
        private val audioWindow = AudioWindow()
        private var readyAt: Long? = null
        private val waitingGateway = "已有画面 · 等待网关和模型就绪 · 未收音"
        private var frames = 0
        private var sent = 0
        private var previousMode = AudioManager.MODE_NORMAL
        private var bluetooth = false
        @Volatile private var closed = false

        fun stop(reason: String, offerRetry: Boolean = false) {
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
            if (preparingVoice || voice != null) {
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
            key=""
            previewLabel.text = "相机和麦克风已关闭"
            previewLabel.visibility=View.VISIBLE
            secondary.visibility=View.VISIBLE
            modes.getValue("live").visibility=View.VISIBLE
            stopButton.visibility=View.GONE
            idle()
            stopButton.isEnabled = false
            stopButton.text = "停止采集"
            window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
            status.text = reason
            stats.text = report
            if (offerRetry && mode != "check") {
                retryButton.text = when {
                    privateSession -> "重试本次私密问答"
                    mode == "live" -> "重试 AI 对话"
                    mode == "echo" -> "重试回声"
                    mode == "local" -> "重试本机自检"
                    else -> "重试预览"
                }
                val selection = if (privateSession) "private" else mode
                retryButton.setOnClickListener { begin(selection) }
                retryButton.visibility = View.VISIBLE
                if (mode == "live" && !privateSession) modes.getValue("live").visibility = View.GONE
                showSettings(false)
            }
        }

        private fun fail(message: String) { loop.post { stop(message, true) } }

        private fun connectGateway(): Boolean {
            val request = try {
                val secret = key.ifEmpty { if (base == endpoint) localToken else "" }.ifEmpty {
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
            loop.postDelayed({ if (!ready) stop("网关或模型未就绪 · 请检查手机上网和网关连接", true) }, 16000)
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
                        } else if (key.isBlank() && !pairing.matches(base) && !(base==endpoint && localToken.isNotBlank())) {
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
                val request = landingRequest(base)
                if (request != null) checkHttps(request, true) else connectGateway()
                return
            }
            val external = source.isChecked
            texture.alpha = if (external) 0f else 1f
            if (external) {
                val selected = try { BoardSetting(ip.text.toString().trim(), compatible.isChecked) }
                catch (_: IllegalArgumentException) { return stop("请输入开发板的局域网 IP，只填数字和点") }
                selectedBoard = selected
                val cam = Board(selected.ip, compatible = selected.compatible,
                    snapshotsOnly = selected.compatible || recovering)
                previewLabel.text = if (recovering) "画面中断 · 已停麦" else "正在连接开发板"
                previewLabel.visibility = View.VISIBLE
                status.text = "正在读取开发板画面 · 未收音"
                board = cam
                last = SystemClock.elapsedRealtime()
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
            if (!external && (mode == "echo" || mode == "live") && !connectGateway()) return
            watchdog()
        }

        // Close the old socket as well as the recorder. A delayed reply,
        // interrupted utterance or stale frame must never enter the next turn.
        private fun lostVision() {
            if (closed) return
            if (mode == "live" && board != null && !recovering) {
                stop("画面中断 · 已停麦")
                begin(if (privateSession) "private" else mode, recovering = true)
            } else {
                stop("画面过期或上传中断，已停止采集 · 请检查网络", true)
            }
        }

        private fun watchdog() {
            if (closed || feedback?.finishedCapture == true) return
            // A delayed UI can dequeue this timer before drawLatest even
            // though the HTTP worker has already decoded a frame. Give that
            // single pending frame its normal freshness check before timing out.
            if (!startingVoice && pendingFrame.get() != null) {
                drawLatest()
                if (closed) return
            }
            val now = SystemClock.elapsedRealtime()
            if (startingVoice && !audioWindow.valid(now)) return lostVision()
            val cam = board
            val age = now - last
            val state = frameState(age, cam != null, frames == 0)
            if (state == FrameState.STOP) {
                if (cam == null) return stop("手机相机未收到新画面，已停止", true)
                val reason = cam.issue ?: if (slowFrame) "画面传输过慢，无法同步语音" else "未收到新画面"
                return stop("$reason，已停止 · 请用本机浏览器检查开发板 /capture", true)
            }
            if (!startingVoice && readyAt?.let { now - it >= BOARD_WAIT_MS } == true) {
                val reason = if (preparingVoice) "音频设备准备超时" else "没有可用于收音的新画面"
                return stop("$reason，已停止", true)
            }
            if (state == FrameState.RETRYING && !startingVoice) {
                if (!retrying) {
                    retrying = true
                    image.setImageDrawable(null)
                    previewLabel.text = "正在重新取图 · 未收音"
                    previewLabel.visibility = View.VISIBLE
                    stats.text = ""
                }
                val reason = cam?.issue ?: if (slowFrame) "画面过慢" else "等待开发板画面"
                val message = "$reason · 已等 ${age / 1000} 秒"
                if (status.text.toString() != message) status.text = message
            }
            loop.postDelayed({ watchdog() }, 200)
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
                    if (!closed && !cam.cancelled) fail("开发板取图失败，检查 Wi-Fi、IP 和 /capture")
                }
            }
        }

        private fun drawLatest() {
            val item = pendingFrame.getAndSet(null) ?: return
            if (closed || feedback?.finishedCapture == true) return
            val now = SystemClock.elapsedRealtime()
            // A slow but decodable image can help diagnose a local preview.
            // Never relabel a late HTTP response with a new capture timestamp.
            slowFrame = !freshImage(now, item.stamp)
            if (slowFrame && mode.isNotEmpty()) {
                item.bitmap.recycle()
                return
            }
            previewLabel.visibility = View.GONE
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
            val now = SystemClock.elapsedRealtime()
            if (startingVoice && !audioWindow.valid(now)) return lostVision()
            if (mode.isNotEmpty() && !freshImage(now, stamp)) return
            last = now
            frames++
            if (feedback?.finishedCapture == true) return
            // Only a fresh decoded frame can promote an address, never typing or a failed request.
            if (frames == 1) saveHistory(history.afterFrame(selectedBoard))
            // Wait for a verified board frame before opening a paid session.
            // Once ready, send a new image before starting any microphone.
            if (mode.isNotEmpty() && mode != "local" && ws == null && !connectGateway()) return
            val socket = ws
            if (mode.isNotEmpty() && !startingVoice) {
                retrying = false
                if (socket != null && !ready && (frames == 1 || status.text != waitingGateway))
                    status.text = waitingGateway
            }
            if ((mode == "local" || ready) && voice == null) {
                if (!preparingVoice) prepareDevices()
                return
            }
            if (mode == "local") {
                if (!audioWindow.update(stamp, SystemClock.elapsedRealtime())) return lostVision()
                prepareVoice(null)
            } else if (mode.isEmpty()) {
                if (frames == 1 || retrying || slowFrame) {
                    status.text = when {
                        slowFrame -> "本地预览延迟超过 2 秒 · 未收音"
                        retrying -> "画面已恢复 · 未收音"
                        board != null -> "本地预览 · IP 已记住 · 未收音"
                        else -> "本地预览 · 未收音"
                    }
                    retrying = slowFrame
                }
            } else if (socket != null && ready && upload.allow(SystemClock.elapsedRealtime(), socket.queueSize())) {
                if (!socket.send(packet('J', stamp, bytes))) return stop("网关画面上传失败", true)
                sent++
                if (!audioWindow.update(stamp, SystemClock.elapsedRealtime())) return lostVision()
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

        // AudioRecord/AudioTrack creation can block for seconds on a cold
        // device. Do not consume the JPEG freshness budget or block Stop.
        private fun prepareDevices() {
            if (readyAt == null) readyAt = SystemClock.elapsedRealtime()
            status.text = "正在准备音频设备 · 未收音"
            try {
                previousMode = audio.mode
                preparingVoice = true
                audio.mode = AudioManager.MODE_IN_COMMUNICATION
                if (Build.VERSION.SDK_INT >= 31) runCatching {
                    val device = audio.availableCommunicationDevices.firstOrNull {
                        it.type == AudioDeviceInfo.TYPE_BLUETOOTH_SCO || it.type == AudioDeviceInfo.TYPE_BLE_HEADSET
                    }
                    if (device != null) bluetooth = audio.setCommunicationDevice(device)
                }
                thread(name = "prepare-audio") {
                    val candidate = Voice(this@MainActivity, audioWindow)
                    val prepared = runCatching { candidate.prepare() }.isSuccess
                    // This cleanup must survive cancellation of the Run handler.
                    runOnUiThread {
                        if (closed || !prepared) {
                            candidate.close()
                            if (!closed) stop("无法准备音频，请检查耳机与录音权限", true)
                        } else {
                            preparingVoice = false
                            voice = candidate
                            status.text = "等待新画面 · 未收音"
                        }
                    }
                }
            } catch (_: Exception) { stop("无法准备音频，请检查耳机与录音权限", true) }
        }

        private fun startVoice(socket: WebSocket?) {
            try {
                if (!audioWindow.valid(SystemClock.elapsedRealtime())) return lostVision()
                val v = requireNotNull(voice)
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
                if (!audioWindow.valid(SystemClock.elapsedRealtime())) return lostVision()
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
                        readyAt = SystemClock.elapsedRealtime()
                        if (useAgent) assistant.connect({ ws?.send(it) == true },
                            { voice?.playing() != false }, { voice?.muteForReminder = it },
                            { voice?.route() in setOf("蓝牙耳机","有线耳机") })
                        if (mode == "check") {
                            if (key.isNotBlank()) {
                                try {
                                    if (pairingAddress(base)!=null) {
                                        pairing.remember(base,key)
                                        localToken=""
                                    } else localToken=key
                                    endpoint=base
                                } catch (_: Exception) { return@post stop("未能保存口令，请重新配对") }
                            }
                            stop("已连接 · 可以开始 AI 对话")
                        } else status.text = "网关已连接 · 等待新画面 · 未收音"
                    }
                    "interrupt" -> {
                        if (useAgent) assistant.speaking()
                        try { voice?.interrupt() } catch (_: Exception) { return@post stop("播放中断，请重新连接") }
                        feedback?.heard(SystemClock.elapsedRealtime())
                    }
                    "no_key" -> stop("网关未配置模型密钥")
                    "model_error" -> stop("模型拒绝请求，请检查账户和模型权限")
                    "stale" -> lostVision()
                    else -> if (useAgent && text.startsWith("pa:")) {
                        runCatching { val msg = org.json.JSONObject(text.drop(3))
                            if (msg.optString("type")=="minutes_enter") openMinutes()
                            else assistant.receive(msg)
                            if (msg.optString("type") == "paused") stop("自动记忆已暂停，重新点 AI 对话可继续") }
                            .onFailure { stop("助理协议异常") }
                    } else if (text.startsWith("frame:")) acknowledged = text.substringAfter(':').toIntOrNull() ?: acknowledged
                }
            }
        }
        override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
            fail("网关 · " + gatewayFailure(t, response?.code))
        }
        override fun onClosing(webSocket: WebSocket, code: Int, reason: String) {
            fail("会话已关闭 ($code)")
        }
    }
}
