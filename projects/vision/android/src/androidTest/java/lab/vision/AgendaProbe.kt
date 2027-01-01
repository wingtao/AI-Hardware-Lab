package lab.vision

import android.app.Instrumentation
import android.os.Bundle
import org.json.JSONArray
import org.json.JSONObject

/** Isolated emulator only. This test replaces the test install's reminder grant. */
class AgendaProbe: Instrumentation() {
    private lateinit var args: Bundle
    override fun onCreate(arguments: Bundle) {
        args=arguments
        start()
    }
    override fun onStart() {
        val result=Bundle()
        try {
            check(android.os.Build.HARDWARE in setOf("ranchu","goldfish"))
            val agenda=LocalAgenda(targetContext)
            val owner="synthetic-owner"
            val mode=args.getString("mode")
            when(mode) {
                "clear" -> agenda.revoke()
                "denied" -> check(!agenda.enable(owner))
                "check" -> {
                    check(agenda.enabled(owner))
                    result.putInt("left",agenda.reconcile())
                }
                "cancel" -> {
                    check(agenda.enabled(owner))
                    check(agenda.reconcile(owner,JSONArray())==0)
                }
                "snapshot" -> {
                    // Host supplies only a synthetic local event, never a credential or a recording.
                    val raw=android.util.Base64.decode(args.getString("payload"),android.util.Base64.DEFAULT)
                    val rows=JSONArray(String(raw,Charsets.UTF_8))
                    check(agenda.enable(owner))
                    val count=agenda.reconcile(owner,rows)
                    check(agenda.reconcile(owner,rows)==count)
                    result.putInt("left",count)
                    result.putBoolean("exact",agenda.precise())
                }
                "reschedule" -> {
                    check(agenda.enable(owner))
                    val now=System.currentTimeMillis()
                    fun item(id:String,seconds:Int)=JSONObject().put("id",id).put("text","模拟报告")
                        .put("due",now+seconds*1000L)
                    check(agenda.reconcile(owner,JSONArray().put(item("72",35)).put(item("73",40)))==2)
                    val next=JSONArray().put(item("74",95))
                    check(agenda.reconcile(owner,next)==1)
                    check(agenda.reconcile(owner,next)==1)
                    result.putLong("due",now+95000)
                }
                "schedule" -> {
                    check(agenda.enable(owner))
                    val due=System.currentTimeMillis()+args.getString("delay","30").toLong()*1000
                    val row=JSONObject().put("id","71").put("text","模拟报告").put("due",due)
                    check(agenda.reconcile(owner,JSONArray().put(row)) == 1)
                    result.putLong("due",due)
                    result.putBoolean("exact",agenda.precise())
                }
                else -> error("Pass mode")
            }
            result.putString("outcome","ok")
            finish(0,result)
        } catch (e: Throwable) {
            result.putString("outcome",e.javaClass.simpleName+" at "+e.stackTrace.firstOrNull()?.lineNumber)
            finish(1,result)
        }
    }
}
