package lab.vision

/** One timeline per session. Frame acknowledgements belong in the counter, never the prompt. */
internal class Feedback(private val mode: String, private val started: Long) {
    private var recordingDone = false
    private var heardAt: Long? = null
    private var lastReply: Long? = null
    private var lastSignal: Long? = null
    val receivedAudio get() = lastReply != null
    val single get() = mode != "live"
    val finishedCapture get() = single && (recordingDone || receivedAudio)

    fun recorded() { recordingDone = true }
    fun heard(now: Long) { heardAt = now; lastReply = null }
    fun reply(now: Long) { lastReply = now; heardAt = null }

    fun prompt(now: Long, level: Int, playing: Boolean): String {
        if (level > 100) lastSignal = now
        val reply = lastReply
        val question = heardAt
        return when {
            single && reply != null -> "正在回放刚才的 2 秒录音，播完自动结束"
            single && recordingDone -> "录音已结束，等待网关回放…"
            single -> "现在说「一二三」 · 录音 2 秒后自动回放"
            reply != null && (playing || now - reply < 700) -> "AI 正在回答 · 可以说话打断"
            question != null && now - question > 12000 -> "还没收到回答，请再问一次或检查网络"
            question != null -> "AI 听到了 · 说完请稍停，等待回答"
            now - (lastSignal ?: started) >= 8000L -> "麦克风声音很小，请靠近说话或检查耳机"
            reply != null -> "可以继续提问 · 结束时点「停止采集」"
            now - started >= 8000L -> "还没识别到提问，请清楚地说「我面前是什么？」"
            else -> "AI 已就绪 · 对准物品，问「我面前是什么？」"
        }
    }

    fun endReason(now: Long, playing: Boolean): String? {
        val reply = lastReply
        return when {
            !single -> null
            reply != null && !playing && lastSignal == null ->
                "录音几乎无声 · 请靠近麦克风再试，或断开蓝牙重试"
            reply != null && !playing -> if (mode == "echo")
                "回声结束 · 听到自己说话后，点「AI 对话」" else "自检结束 · 请确认画面和声音"
            reply != null && now - reply > 6000 -> "播放超时，请检查耳机和通话音量"
            !recordingDone && now - started > 6000 -> "录音超时，请检查麦克风权限和占用情况"
            recordingDone && now - started > 12000 -> "未收到回声，请检查网络后重试"
            else -> null
        }
    }
}
