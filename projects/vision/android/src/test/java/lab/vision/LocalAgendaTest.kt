package lab.vision

import org.junit.Assert.*
import org.junit.Test

class LocalAgendaTest {
    @Test fun confirmOnlyCurrentSchedule() {
        val ids = listOf("9","10")
        assertEquals("ok", localConfirmation("ok",ids,ids.toSet(),true))
        assertNotEquals("ok", localConfirmation("ok",ids,setOf("9"),true))
        assertNotEquals("ok", localConfirmation("ok",ids,ids.toSet(),false))
        assertNotEquals("ok", localConfirmation("ok",emptyList(),ids.toSet(),true))
    }

    private val now=200000000L
    private val a=Appointment("1",now,"整理报告")
    private val b=Appointment("2",now+60000,"交设计稿")

    @Test fun retriesAndRebootPostAtMostOnce() {
        val first=agendaPlan(emptyList(),listOf(a,b),now)
        assertEquals(listOf(a),first.post)
        assertEquals(b.due,first.next)
        assertEquals(emptyList<Appointment>(),agendaPlan(first.keep,listOf(a,b),now+1).post)
        val restart=agendaPlan(first.keep,first.keep,now+70000)
        assertEquals(listOf(b),restart.post)
        assertNull(restart.next)
    }
    @Test fun revokeAndCompletionCancelPreviousAlarms() {
        val empty=agendaPlan(listOf(a,b),emptyList(),now)
        assertTrue(empty.post.isEmpty() && empty.keep.isEmpty())
        assertNull(empty.next)
    }
    @Test fun rescheduleDoesNotFireOldAlarm() {
        val moved=a.copy(due=now+90000)
        val change=agendaPlan(listOf(a),listOf(moved),now)
        assertTrue(change.post.isEmpty())
        assertEquals(moved.due,change.next)
    }
    @Test fun offlineGraceAndStale() {
        assertEquals(1,agendaPlan(listOf(a),listOf(a),now+GRACE_MS-1).post.size)
        assertTrue(agendaPlan(listOf(a),listOf(a),now+GRACE_MS).post.isEmpty())
    }
    @Test fun invalidSnapshotIsRejected() {
        for (items in listOf(listOf(a,a),listOf(a.copy(id="bad")),listOf(a.copy(due=0)))) {
            assertTrue(runCatching { agendaPlan(emptyList(),items,now) }.isFailure)
        }
    }
    @Test fun networkCannotClaimPosted() {
        assertEquals(listOf(a),agendaPlan(emptyList(),listOf(a.copy(posted=true)),now).post)
    }
}
