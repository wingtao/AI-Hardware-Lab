package lab.vision

import android.app.Activity
import android.content.Context
import android.media.AudioAttributes
import android.os.Handler
import android.os.Looper
import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import android.view.View
import android.widget.*
import okhttp3.Request
import org.json.JSONObject
import java.util.Locale
import java.util.UUID

internal enum class Delivery { START, ACK, HOLD }

internal fun delivery(event: String, receipt: String?): Delivery = when (receipt) {
    "done:$event" -> Delivery.ACK
    "started:$event" -> Delivery.HOLD
    else -> Delivery.START
}

internal fun memoryFlag(consent: Boolean) = if (consent) "1" else "0"

private fun nonce() = UUID.randomUUID().toString().replace("-", "")

internal class Assistant(private val ctx: Activity, root: LinearLayout) {
    private val prefs = ctx.getSharedPreferences("vision_pa", Context.MODE_PRIVATE)
    private val loop = Handler(Looper.getMainLooper())
    val toggle = Switch(ctx).apply {
        text = "个人助理 · 实验版"
        root.addView(this)
    }
    private val panel = LinearLayout(ctx).apply {
        orientation = LinearLayout.VERTICAL
        visibility = View.GONE
        root.addView(this)
    }
    val memory = Switch(ctx).apply {
        text = "本次对话使用自动记忆"
        isSaveEnabled = false
        panel.addView(this)
    }
    private val memories = TextView(ctx).apply {
        textSize = 14f
        setTextColor(0xff15564b.toInt())
        isSaveEnabled = false
        panel.addView(this)
    }
    private val note = TextView(ctx).apply {
        textSize = 15f
        setTextColor(0xff15564b.toInt())
        accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE
        panel.addView(this)
    }
    private val command = EditText(ctx).apply {
        setSingleLine()
        setText("当看到宠物后提醒我")
        setSelectAllOnFocus(true)
        isSaveEnabled = false
        panel.addView(this)
    }
    private val row = LinearLayout(ctx).apply { panel.addView(this) }
    private var send: ((String) -> Boolean)? = null
    private var task = ""
    private var state = ""
    private var engine: TextToSpeech? = null
    private var pending = ""
    private var busy: () -> Boolean = { false }
    private var mute: (Boolean) -> Unit = {}
    private val hint = "先点 AI 对话，连接后提交或点说任务收音 4 秒。观察猫狗最多 5 分钟，调用付费视觉模型。"

    init {
        note.text = hint
        toggle.setOnCheckedChangeListener { _, enabled ->
            if (!enabled) memory.isChecked = false
            panel.visibility = if (enabled) View.VISIBLE else View.GONE
        }
        for ((name, op) in listOf("说任务" to "listen", "提交" to "command", "查询" to "status", "恢复" to "resume", "取消" to "cancel")) {
            val button = Button(ctx).apply {
                text = name
                minWidth = 0
                setPadding(0,0,0,0)
                setOnClickListener {
                    if (send == null) { note.text = hint; return@setOnClickListener }
                    if (op == "cancel") stopAudio()
                    if (op == "listen" && (pending.isNotEmpty() || runCatching { busy() }.getOrDefault(true))) {
                        note.text = "等语音就绪且回答结束后再说任务"
                        return@setOnClickListener
                    }
                    if (op == "resume" && state !in listOf("paused","matched","pending")) {
                        note.text = "请先查询可恢复的任务"
                        return@setOnClickListener
                    }
                    transmit(op) {
                        if (op == "command") put("text",command.text.toString())
                        if (op == "command" || op == "listen") put("request",nonce())
                    }
                }
            }
            row.addView(button, LinearLayout.LayoutParams(0,-2,1f))
        }
        panel.addView(TextView(ctx).apply {
            text = "开启后，百炼从对话转写和输入中提炼个人信息，按本机身份保存在东京，供后续对话参考。可能有误，调用会计费。停止采集即关闭。\n" +
                "提交「查询记忆」「更正 #2 我喜欢茶」「忘记 #2」「忘记全部记忆」。关闭时仍可手动提交「记住我喜欢茶」。开启后可输入「问助理 我喜欢什么饮料？」"
        })
        panel.addView(Button(ctx).apply {
            text = "查看已保存的记忆"
            setOnClickListener {
                if (send == null) memories.text = "请先连接 AI 对话"
                else transmit("command") { put("text", "查询记忆") }
            }
        })
    }

    fun request(original: Request): Request {
        require(original.url.isHttps)
        val key = "device:" + original.url.host + ":" + original.url.port
        val id = prefs.getString(key,null) ?: nonce().also { check(prefs.edit().putString(key,it).commit()) }
        return original.newBuilder().header("X-Vision-PA","1").header("X-Vision-Device",id)
            .header("X-Vision-Memory", memoryFlag(memory.isChecked)).build()
    }

    fun connect(sender: (String) -> Boolean, playing: () -> Boolean, silencer: (Boolean) -> Unit) {
        send = sender
        busy = playing
        mute = silencer
        note.text = "等待助理状态…"
    }

    private fun transmit(op: String, extra: JSONObject.() -> Unit = {}) {
        val msg = JSONObject().put("op",op).put("task",task).apply(extra)
        if (send?.invoke("pa:$msg") != true) note.text = "助理连接已断开"
    }

    fun receive(msg: JSONObject) {
        if (send == null) return
        val id = msg.optString("event")
        when (msg.optString("type")) {
            "status" -> {
                task = msg.optString("task")
                state = msg.optString("state")
                if (state == "pending" && delivery(id,prefs.getString("receipt",null)) == Delivery.ACK) {
                    transmit("ack") { put("event",id) }
                    return
                }
                note.text = when (state) {
                    "active" -> "正在留意猫或狗 · 可随时取消"
                    "paused" -> "观察已暂停 · 点恢复后才继续"
                    "matched" -> "已匹配 · 点恢复继续处理提醒"
                    "pending" -> "提醒尚未确认播报 · 点恢复核对"
                    "delivered" -> "宠物提醒已播报 · 任务完成"
                    "cancelled" -> "任务已取消"
                    "expired" -> "任务已到期"
                    else -> "助理已连接 · 暂无任务"
                }
                if (state in listOf("cancelled","expired","delivered")) stopAudio()
            }
            "memory" -> memories.text = msg.optString("text")
            "paused" -> memory.isChecked = false
            "info" -> note.text = msg.optString("text")
            "reminder" -> if (msg.optString("task") == task && id.matches(Regex("[0-9a-f]{32}"))) {
                val text = msg.optString("text").take(36)
                val expiry = msg.optLong("expires")
                if (pending.isNotEmpty() || System.currentTimeMillis() >= expiry) return
                when (delivery(id,prefs.getString("receipt",null))) {
                    Delivery.ACK -> transmit("ack") { put("event",id) }
                    Delivery.HOLD -> note.text = "播报曾中断，未确认送达。可取消后重新创建。"
                    Delivery.START -> {
                        pending = id
                        note.text = text
                        speakWhenIdle(id,text,expiry)
                    }
                }
            }
        }
    }

    private fun speakWhenIdle(id: String, text: String, expiry: Long) {
        if (pending != id) return
        if (System.currentTimeMillis() >= expiry) { stopAudio(); note.text = "提醒已到期"; return }
        if (runCatching { busy() }.getOrDefault(true)) {
            loop.postDelayed({ speakWhenIdle(id,text,expiry) }, 250)
            return
        }
        fun error() {
            if (id != pending) return
            stopAudio()
            note.text = "未确认播报，请检查本机离线中文语音包"
        }
        runCatching {
            engine = TextToSpeech(ctx.applicationContext) { code ->
                loop.post {
                    if (pending != id) return@post
                    val tts = engine ?: return@post
                    runCatching {
                        check(code == TextToSpeech.SUCCESS)
                        val local = tts.voices.first { it.locale.language == Locale.CHINESE.language &&
                            !it.isNetworkConnectionRequired && "notInstalled" !in it.features.orEmpty() }
                        check(tts.setVoice(local) == TextToSpeech.SUCCESS)
                        tts.setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_VOICE_COMMUNICATION)
                            .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build())
                        tts.setOnUtteranceProgressListener(object : UtteranceProgressListener() {
                            override fun onStart(utteranceId: String) {}
                            override fun onError(utteranceId: String) { loop.post { error() } }
                            override fun onDone(utteranceId: String) {
                                loop.post {
                                    if (utteranceId != id || pending != id || engine !== tts) return@post
                                    if (!prefs.edit().putString("receipt","done:$id").commit()) return@post error()
                                    stopAudio()
                                    transmit("ack") { put("event",id) }
                                }
                            }
                        })
                        check(System.currentTimeMillis() < expiry)
                        check(prefs.edit().putString("receipt","started:$id").commit())
                        mute(true)
                        check(tts.speak(text,TextToSpeech.QUEUE_FLUSH,null,id) == TextToSpeech.SUCCESS)
                    }.onFailure { error() }
                }
            }
            loop.postDelayed({ error() }, 20000)
        }.onFailure { error() }
    }

    private fun stopAudio() {
        pending = ""
        loop.removeCallbacksAndMessages(null)
        mute(false)
        engine?.run { stop(); shutdown() }
        engine = null
    }

    fun close() {
        memory.isChecked = false
        memories.text = ""
        command.setText("当看到宠物后提醒我")
        stopAudio()
        send = null
        busy = { false }
        mute = {}
        task = ""
        state = ""
        note.text = hint
    }
}
