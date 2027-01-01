package lab.vision

import android.app.Activity
import android.app.AlertDialog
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

internal fun consentFlags(memory: Boolean, observe: Boolean, tips: Boolean = false, low: Boolean = false) =
    1 + (if(memory) 2 else 0) + (if(observe) 4 else 0) + (if(tips) 8 else 0) + (if(low) 16 else 0)

internal fun insightMode(flags: Int) = when {
    flags and 8 == 0 -> "off"
    flags and 16 != 0 -> "low"
    else -> "normal"
}

internal fun timelineFlag(flags: Int) = memoryFlag(flags >= 0 && flags and 3 == 3)

internal fun goalFlag(flags: Int) = memoryFlag(flags >= 0 && flags and 5 == 5)

internal fun acceptAction(flags: Int, id: String, pending: String, expires: Long, now: Long) =
    goalFlag(flags) == "1" && pending.isEmpty() && id.matches(Regex("[0-9a-f]{32}")) && expires > now

internal fun soundFlag(flags: Int) = memoryFlag(flags >= 0 && flags and 9 == 9)

private fun nonce() = UUID.randomUUID().toString().replace("-", "")

internal class Assistant(private val ctx: Activity, root: LinearLayout) {
    private val prefs = ctx.getSharedPreferences("vision_pa", Context.MODE_PRIVATE)
    private val agenda = LocalAgenda(ctx)
    private var scheduledIds = emptySet<String>()
    private var afterPermission: (() -> Unit)? = null
    private val loop = Handler(Looper.getMainLooper())
    private val playback = Handler(Looper.getMainLooper())
    private val heartbeat = object : Runnable {
        override fun run() {
            if (send == null) return
            if (pending.isNotEmpty() || runCatching { busy() }.getOrDefault(false)) transmit("playing")
            playback.postDelayed(this, 600)
        }
    }
    private val note = TextView(ctx).apply {
        textSize = 16f
        setTextColor(0xff15564b.toInt())
        accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE
        isSaveEnabled = false
        root.addView(this)
    }
    private val memories = TextView(ctx).apply { isSaveEnabled = false }
    private val debug = TextView(ctx).apply { isSaveEnabled=false }
    private var offset = 0
    private var send: ((String) -> Boolean)? = null
    private var task = ""
    private var engine: TextToSpeech? = null
    private var pending = ""
    private var busy: () -> Boolean = { false }
    private var headset: () -> Boolean = { false }
    private var mute: (Boolean) -> Unit = {}
    private var identity = ""
    private var flags = 0
    val enabled get() = flags and 1 != 0
    private fun save(value: Int) {
        if (value and 2 == 0) clearAgenda()
        prefs.edit().putInt(identity,value).apply()
        flags = value
    }

    fun clearAgenda() {
        scheduledIds = emptySet()
        runCatching { agenda.revoke() }
    }

    fun restoreAgenda() {
        runCatching { agenda.reconcile() }.onFailure { note.text="本地提醒恢复失败，请检查助理权限" }
    }

    fun notificationResult() {
        val next=afterPermission ?: return
        afterPermission=null
        next()
    }

    private fun requestAgenda(done: () -> Unit) {
        fun finish() {
            val ok = runCatching { agenda.enable(identity) }.getOrDefault(false)
            val status = when {
                !ok -> "系统通知未启用，本地提醒未开启"
                !agenda.precise() -> "已开启本地提醒。系统可能延迟，可在系统设置的闹钟和提醒中允许准时提醒"
                else -> "已开启本地提醒，仅跟进之后新增的明确承诺"
            }
            Toast.makeText(ctx,status,Toast.LENGTH_LONG).show()
            done()
        }
        if (android.os.Build.VERSION.SDK_INT>=33 && ctx.checkSelfPermission(android.Manifest.permission.POST_NOTIFICATIONS)!=android.content.pm.PackageManager.PERMISSION_GRANTED) {
            afterPermission = { finish() }
            ctx.requestPermissions(arrayOf(android.Manifest.permission.POST_NOTIFICATIONS),16)
        } else finish()
    }

    fun ready(address: String): Boolean {
        identity = "voice15:" + address.trim().trimEnd('/')
        flags = prefs.getInt(identity,-1)
        return flags >= 0
    }

    fun permissions(address: String, done: () -> Unit) {
        val known = ready(address)
        val choices = booleanArrayOf(known && flags and 2 != 0, known && flags and 4 != 0,
            known && flags and 8 != 0, known && flags and 16 != 0, known && agenda.grant(identity)!=null)
        val title = TextView(ctx).apply {
            text = "对话期间音视频传至东京，百炼处理实时问答及最长 2.4 秒的语音判断。DeepSeek 接收转写、相关资料、关键画面与声音类别。会计费，无法认证说话人，请先征得在场者同意。\n\n开启记忆后，个人摘录、会议分工与已授权委托结果可在东京合并检索，按来源删除。全员同意后可说“开始记录工作讨论”。离开页面即停止采集。"
            setPadding(48,42,48,18)
        }
        AlertDialog.Builder(ctx).setCustomTitle(title)
            .setMultiChoiceItems(arrayOf("自动记忆与时间线 · 整理承诺、纪要和待办",
                "多项委托 · 最多 6 项，30 分钟或 300 次采样，断线暂停。声音委托需开主动建议",
                "主动建议 · 环境声、场景和临期承诺。最多 60 次判断，声音分类另计",
                "节省用量 · 通常每 22 秒检查，明显变化时每 3 分钟最多提前一次",
                "本机定时提醒 · 需开启记忆。仅新承诺，按北京时间到点通知。加密保存在手机，退出后不采集，取消勾选即清除"),choices) { dialog,i,on ->
                    choices[i]=on
                    if (i==0 && !on) {
                        choices[4]=false
                        (dialog as AlertDialog).listView.setItemChecked(4,false)
                    }
                    if (i==4 && on && !choices[0]) {
                        choices[4]=false
                        (dialog as AlertDialog).listView.setItemChecked(4,false)
                        Toast.makeText(ctx,"请先明确勾选自动记忆",Toast.LENGTH_SHORT).show()
                    }
                }
            .setPositiveButton("启用助理") { _,_ ->
                save(consentFlags(choices[0],choices[1],choices[2],choices[3]))
                if (choices[0] && choices[4]) requestAgenda(done)
                else { clearAgenda(); done() }
            }
            .setNegativeButton("仅普通问答") { _,_ -> save(0); done() }
            .setNeutralButton("返回",null).show()
    }

    fun settings(panel: LinearLayout, address: () -> String, stop: () -> Unit) {
        fun action(title: String, run: () -> Unit) {
            panel.addView(Button(ctx).apply { text=title; setOnClickListener { run() } })
        }
        action("助理权限与隐私") {
            stop()
            permissions(address()) { note.text="授权已更新，下次对话生效" }
        }
        var timeline = false
        fun list() {
            if (send==null) { memories.text="请在已开启助理的 AI 对话中查看"; return }
            transmit(if(timeline) "timeline" else "list") { put("offset",offset) }
        }
        action("查看时间线") { timeline=true; offset=0; list() }
        action("查看记忆") { timeline=false; offset=0; list() }
        panel.addView(memories)
        action("下一页") { offset+=12; list() }
        action("删除记忆") {
            val input=EditText(ctx).apply {
                hint="输入编号，或输入「全部」"
                isSaveEnabled=false
            }
            AlertDialog.Builder(ctx).setTitle("永久删除本机身份的记录").setView(input)
                .setPositiveButton("确认删除") { _,_ ->
                    val id=input.text.toString().trim().removePrefix("#")
                    if (id=="全部" || id.matches(Regex("[0-9]{1,16}")))
                        transmit("delete") { put("id",if(id=="全部") "all" else id) }
                }.setNegativeButton("返回",null).show()
        }
        var page=0
        action("查看委托和记录") { page=0; transmit("results") }
        action("下一页委托记录") { page+=12; transmit("results"){ put("offset",page) } }
        action("删除委托和记录") {
            val input=EditText(ctx).apply { hint="委托编号，或输入「全部」"; isSaveEnabled=false }
            AlertDialog.Builder(ctx).setTitle("删除委托及其全部记录").setView(input)
                .setPositiveButton("确认删除") { _,_ ->
                    val id=input.text.toString().trim().removePrefix("#")
                    if (id=="全部" || id.matches(Regex("[0-9]{1,12}")))
                        transmit("erase_goals") { put("id",if(id=="全部") "all" else id) }
                }.setNegativeButton("返回",null).show()
        }
        panel.addView(debug)
        action("停止全部观察") { stopAudio(); transmit("cancel") }
    }

    fun request(original: Request): Request {
        require(original.url.isHttps)
        val key = "device:" + original.url.host + ":" + original.url.port
        val id = prefs.getString(key,null) ?: nonce().also { check(prefs.edit().putString(key,it).commit()) }
        val request=original.newBuilder().removeHeader("X-Vision-Local")
        if (timelineFlag(flags)=="1") agenda.grant(identity)?.let { request.header("X-Vision-Local",it) }
        return request.header("X-Vision-PA","1").header("X-Vision-Device",id)
            .header("X-Vision-Voice","1").header("X-Vision-Notes-Offer","1")
            .header("X-Vision-Multimodal","1").header("X-Vision-Goals",goalFlag(flags))
            .header("X-Vision-Insight",insightMode(flags))
            .header("X-Vision-Acoustic",soundFlag(flags))
            .header("X-Vision-Observe",memoryFlag(flags and 4 != 0))
            .header("X-Vision-Memory",timelineFlag(flags))
            .header("X-Vision-Timeline",timelineFlag(flags)).build()
    }

    fun connect(sender: (String) -> Boolean, playing: () -> Boolean, silencer: (Boolean) -> Unit, isolated: () -> Boolean) {
        scheduledIds = emptySet()
        headset = isolated
        send = sender
        busy = playing
        mute = silencer
        playback.post(heartbeat)
        note.text = ""
    }

    private fun transmit(op: String, extra: JSONObject.() -> Unit = {}) {
        val msg = JSONObject().put("op",op).put("task",task).apply(extra)
        if (send?.invoke("pa:$msg") != true) debug.text = "请先连接助理"
    }

    fun receive(msg: JSONObject) {
        if (send == null) return
        val id = msg.optString("event")
        when (msg.optString("type")) {
            "status" -> {
                task = msg.optString("task")
                val state = msg.optString("state")
                debug.text = "观察状态 · $state"
                if (state == "pending" && delivery(id,prefs.getString("receipt",null)) == Delivery.ACK) {
                    transmit("ack") { put("event",id) }
                    return
                }
                if (state=="active") note.text="正在按你的委托留意画面"
                if (state=="cancelled") note.text="已停止观察"
                if (state=="expired") note.text="观察已结束"
                if (state=="paused") note.text="观察已暂停。想继续时直接告诉我。"
                if (state=="pending") note.text="还有一条提醒，想听时请说继续。"
                if (state in listOf("cancelled","expired","paused")) stopAudio()
            }
            "info" -> note.text = msg.optString("text")
            "local" -> if (timelineFlag(flags)=="1" && agenda.enabled(identity)) {
                scheduledIds = emptySet()
                runCatching {
                    val rows = msg.getJSONArray("items")
                    val count = agenda.reconcile(identity, rows)
                    val now = System.currentTimeMillis()
                    val future = (0 until rows.length()).map { rows.getJSONObject(it) }
                        .filter { it.getLong("due") > now }.map { it.getString("id") }.toSet()
                    if (count == future.size) scheduledIds = future
                    count
                }
                    .onSuccess { count ->
                        if (agenda.permitted()) debug.text="本机待提醒 "+count+if(agenda.precise()) " 项" else " 项 · 系统可能延迟"
                        else note.text="系统通知已关闭，本地提醒已停用"
                    }
                    .onFailure { clearAgenda(); note.text="本机提醒同步失败，已停用，请重新授权" }
            }
            "memory" -> memories.text = msg.optString("text")
            "consent" -> {
                val mask = when (msg.optString("feature")) {
                    "memory" -> 2
                    "tips" -> 8
                    else -> 12
                }
                save(flags and mask.inv())
                memories.text=""
            }
            "goals" -> debug.text=msg.optString("text")
            "action" -> {
                val expires=msg.optLong("expires")
                if (!acceptAction(flags,id,pending,expires,System.currentTimeMillis())) return
                val text=msg.optString("text").take(80)
                note.text=text
                pending="act"+id
                speakWhenIdle(pending,text,expires)
            }
            "tip" -> {
                val expires=msg.optLong("expires")
                if (flags and 8 == 0 || !id.matches(Regex("[0-9a-f]{32}")) || pending.isNotEmpty() ||
                    System.currentTimeMillis() >= expires || runCatching { busy() }.getOrDefault(true)) return
                val text=msg.optString("text").take(46)
                note.text=text
                pending="tip"+id
                speakWhenIdle(pending,text,expires)
            }
            "say" -> {
                val required = msg.optJSONArray("requiresLocal")
                val text = if (required == null) msg.optString("text") else {
                    val ids = (0 until required.length()).map { required.optString(it) }
                    val allowed = timelineFlag(flags)=="1" && agenda.grant(identity)!=null
                    localConfirmation(msg.optString("text"), ids, scheduledIds, allowed)
                }
                if (pending.isNotEmpty() && !pending.startsWith("reply")) { note.text=text; return }
                stopAudio()
                note.text=text
                pending="reply"+nonce()
                speakWhenIdle(pending,text,System.currentTimeMillis()+25000)
            }
            "reminder" -> if (msg.optString("task") == task && id.matches(Regex("[0-9a-f]{32}"))) {
                val text = msg.optString("text").take(60)
                val expiry = msg.optLong("expires")
                if (pending.startsWith("reply")) stopAudio()
                if (pending.isNotEmpty() || System.currentTimeMillis() >= expiry) return
                when (delivery(id,prefs.getString("receipt",null))) {
                    Delivery.ACK -> transmit("ack") { put("event",id) }
                    Delivery.HOLD -> note.text = "上次播报中断，未重复播报"
                    Delivery.START -> {
                        note.text = text
                        if (msg.optString("style")=="text") {
                            if (prefs.edit().putString("receipt","done:$id").commit())
                                transmit("ack") { put("event",id) }
                            return
                        }
                        pending = id
                        speakWhenIdle(id,text,expiry)
                    }
                }
            }
        }
    }

    private fun speakWhenIdle(id: String, text: String, expiry: Long) {
        if (pending != id) return
        val reminder = id.length==32
        if (System.currentTimeMillis() >= expiry) { stopAudio(); note.text = "播报已过期"; return }
        if (runCatching { busy() }.getOrDefault(true)) {
            loop.postDelayed({ speakWhenIdle(id,text,expiry) }, 250)
            return
        }
        fun error() {
            if (id != pending) return
            stopAudio()
            note.text = "$text\n未能播报，请检查本机离线中文语音包"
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
                                    if (reminder && !prefs.edit().putString("receipt","done:$id").commit()) return@post error()
                                    stopAudio()
                                    if (id.startsWith("act")) transmit("action_ack") { put("event",id.drop(3)) }
                                    if (id.startsWith("tip")) transmit("tip_ack") { put("event",id.drop(3)) }
                                    if (reminder) transmit("ack") { put("event",id) }
                                }
                            }
                        })
                        check(System.currentTimeMillis() < expiry)
                        if (reminder) check(prefs.edit().putString("receipt","started:$id").commit())
                        // Tips can be interrupted on isolated headset routes.
                        mute(!id.startsWith("tip") || !headset())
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

    fun speaking() {
        if (pending.startsWith("act") || pending.startsWith("tip") || pending.startsWith("reply")) stopAudio()
    }

    fun close() {
        playback.removeCallbacksAndMessages(null)
        memories.text = ""
        note.text = ""
        debug.text = ""
        stopAudio()
        send = null
        busy = { false }
        mute = {}
        headset = { false }
        task = ""
    }
}
