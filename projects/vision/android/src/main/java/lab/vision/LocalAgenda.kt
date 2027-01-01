package lab.vision

import android.app.*
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.os.Build
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import org.json.JSONArray
import org.json.JSONObject
import java.security.KeyStore
import java.util.UUID
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey

internal fun localConfirmation(reply: String, required: List<String>, scheduled: Set<String>, allowed: Boolean): String =
    if (allowed && required.isNotEmpty() && scheduled.containsAll(required)) reply
    else "这次没有确认本机提醒，请检查通知权限和待提醒数量。"

internal const val GRACE_MS = 3600000L
internal data class Appointment(val id: String, val due: Long, val text: String, val posted: Boolean = false)
internal data class AgendaPlan(val keep: List<Appointment>, val post: List<Appointment>, val next: Long?)

// Reconcile a full snapshot. Ignore the posted flag supplied by the network.
internal fun agendaPlan(previous: List<Appointment>, incoming: List<Appointment>, now: Long): AgendaPlan {
    require(incoming.size <= 256 && incoming.map { it.id }.distinct().size == incoming.size)
    val old = previous.associateBy { it.id }
    val keep = incoming.mapNotNull { item ->
        require(item.id.matches(Regex("[1-9][0-9]{0,15}")) && item.text.length in 1..160 &&
            item.due in 1..(now + 4 * 86400000L))
        if (item.due <= now - GRACE_MS) return@mapNotNull null
        val prior = old[item.id]
        item.copy(posted = prior?.due == item.due && prior.posted)
    }
    val post = keep.filter { !it.posted && it.due <= now }
    return AgendaPlan(keep.map { if (it in post) it.copy(posted=true) else it }, post,
        keep.filter { !it.posted && it.due > now }.minOfOrNull { it.due })
}

internal class LocalAgenda(private val ctx: Context) {
    private val prefs = ctx.getSharedPreferences("local_agenda", Context.MODE_PRIVATE)
    private val alarms = ctx.getSystemService(AlarmManager::class.java)
    private val notes = ctx.getSystemService(NotificationManager::class.java)
    private val alias = "vision.agenda.v1"
    private val channel = "vision.private.due"
    private fun signal(code: Int) = PendingIntent.getBroadcast(ctx,code,
        Intent(ctx,DueReceiver::class.java),PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
    fun enabled(owner: String) = prefs.getString("owner",null)==owner && prefs.contains("grant")
    fun permitted() = notes.areNotificationsEnabled() && notes.getNotificationChannel(channel)?.importance != NotificationManager.IMPORTANCE_NONE
    fun precise() = Build.VERSION.SDK_INT < 31 || alarms.canScheduleExactAlarms()
    private fun store() = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
    private fun key(): SecretKey = store().getKey(alias,null) as? SecretKey ?: KeyGenerator.getInstance(
        KeyProperties.KEY_ALGORITHM_AES,"AndroidKeyStore").run {
        init(KeyGenParameterSpec.Builder(alias,KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
            .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
            .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build())
        generateKey()
    }

    fun revoke() {
        prefs.edit().clear().commit()
        alarms.cancel(signal(0))
        alarms.cancel(signal(1))
        notes.activeNotifications.filter { it.notification.channelId==channel }.forEach { notes.cancel(it.tag,it.id) }
        runCatching { store().deleteEntry(alias) }
    }

    fun enable(owner: String): Boolean {
        notes.createNotificationChannel(NotificationChannel(channel,"私人定时提醒",NotificationManager.IMPORTANCE_DEFAULT).apply {
            lockscreenVisibility=Notification.VISIBILITY_SECRET
        })
        if (!permitted()) { revoke(); return false }
        if (enabled(owner)) return true
        revoke()
        return prefs.edit().putString("owner",owner)
            .putString("grant",UUID.randomUUID().toString().replace("-","")).commit()
    }

    fun grant(owner: String): String? =
        if (enabled(owner) && permitted()) prefs.getString("grant",null) else null

    private fun read(items: JSONArray, disk: Boolean) = List(items.length()) { i ->
        val row = items.getJSONObject(i)
        Appointment(row.getString("id"),row.getLong("due"),row.getString("text"),disk && row.optBoolean("posted"))
    }

    // Runs on the main thread both for the receiver and the WebSocket UI callbacks.
    fun reconcile(owner: String? = null, snapshot: JSONArray? = null): Int {
        val token=prefs.getString("grant",null) ?: return 0
        if (owner!=null && !enabled(owner)) return 0
        if (!permitted()) { revoke();return 0 }
        val old = prefs.getString("items",null)?.let { read(JSONArray(unseal(key(),token,it)),true) } ?: emptyList()
        val now=System.currentTimeMillis()
        val plan=agendaPlan(old, snapshot?.let { read(it,false) } ?: old, now)
        val saved=JSONArray()
        for (row in plan.keep) saved.put(JSONObject().put("id",row.id).put("due",row.due)
            .put("text",row.text).put("posted",row.posted))
        // Claim before notifying. A crash in this window can lose one alert, never duplicate it.
        check(prefs.edit().putString("items",seal(key(),token,saved.toString())).commit())
        old.filter { it.posted && it !in plan.keep }.forEach { notes.cancel(it.id,1) }
        alarms.cancel(signal(0))
        alarms.cancel(signal(1))
        plan.next?.let { at ->
            // Keep an inexact fallback even if Android later revokes exact alarm access.
            alarms.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP,at,signal(0))
            if (precise()) runCatching { alarms.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP,at,signal(1)) }
        }
        val open=PendingIntent.getActivity(ctx,0,Intent(ctx,MainActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP),PendingIntent.FLAG_IMMUTABLE)
        for (item in plan.post) {
            val notification=Notification.Builder(ctx,channel)
                .setContentTitle(if (now-item.due>60000) "稍早的个人提醒" else "个人提醒")
                .setContentText(item.text).setSmallIcon(android.R.drawable.ic_dialog_info)
                .setVisibility(Notification.VISIBILITY_SECRET).setOnlyAlertOnce(true)
                .setTimeoutAfter(GRACE_MS).setAutoCancel(true).setContentIntent(open).build()
            notes.notify(item.id,1,notification)
        }
        return plan.keep.count { !it.posted }
    }
}

class DueReceiver: BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        // No network, wakeful service or media access. Read only the last authorised snapshot.
        runCatching { LocalAgenda(context).reconcile() }
    }
}
