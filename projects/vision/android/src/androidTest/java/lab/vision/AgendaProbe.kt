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
