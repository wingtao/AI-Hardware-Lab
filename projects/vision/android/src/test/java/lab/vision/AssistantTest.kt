package lab.vision

import org.junit.Assert.*
import org.junit.Test

class AssistantTest {
    @Test fun timelineRequiresNewMemoryGrant() {
        listOf(-1,0,1,2,consentFlags(false,true,true)).forEach { assertEquals("0",timelineFlag(it)) }
        assertEquals("1", timelineFlag(consentFlags(true,false)))
        assertEquals("1", timelineFlag(consentFlags(true,true,true)))
    }

    @Test fun onlyExplicitDelegationPermitsAction() {
        val id="c".repeat(32)
        listOf(-1,0,4,consentFlags(true,false,true)).forEach {
            assertEquals("0",goalFlag(it))
            assertFalse(acceptAction(it,id,"",21,20))
        }
        val flags=consentFlags(false,true)
        assertEquals("1",goalFlag(flags))
        assertTrue(acceptAction(flags,id,"",21,20))
        assertFalse(acceptAction(flags,id,"",20,20))
        assertFalse(acceptAction(flags,"invalid","",21,20))
        assertFalse(acceptAction(flags,id,"busy",21,20))
    }

    @Test fun privateFolderAndAudioStates() {
        assertTrue(validFolder("项目-A_1"))
        assertFalse(validFolder("../共享"))
        assertFalse(validFolder(""))
        assertTrue(wantsMic("control"))
        assertTrue(wantsMic("active"))
        listOf("paused","finishing","discarded","saved","ready","list","retry").forEach { assertFalse(wantsMic(it)) }
    }
    @Test fun ambientAnalysisRequiresNewOptIn() {
        assertEquals("0",soundFlag(-1))
        assertEquals("0",soundFlag(0))
        assertEquals("0",soundFlag(consentFlags(true,true)))
        assertEquals("1",soundFlag(consentFlags(false,false,true)))
        assertEquals("1",soundFlag(consentFlags(false,false,true,true)))
    }
    @Test fun noImplicitTipsFromPreviousConsent() {
        assertEquals("off",insightMode(consentFlags(true,true)))
        assertEquals("off",insightMode(consentFlags(false,false,false,true)))
        assertEquals("low",insightMode(consentFlags(false,false,true,true)))
        assertEquals("normal",insightMode(consentFlags(true,false,true)))
    }

    @Test fun grantsAreIndependent() {
        assertEquals(1, consentFlags(false,false))
        assertEquals(3, consentFlags(true,false))
        assertEquals(5, consentFlags(false,true))
        assertEquals(7, consentFlags(true,true))
    }
    @Test fun memoryRequiresDeliberateConsent() {
        assertEquals("0", memoryFlag(false))
        assertEquals("1", memoryFlag(true))
    }

    @Test fun onlyFinishedPlaybackAllowsAck() {
        assertEquals(Delivery.START, delivery("a", null))
        assertEquals(Delivery.HOLD, delivery("a", "started:a"))
        assertEquals(Delivery.ACK, delivery("a", "done:a"))
        assertEquals(Delivery.START, delivery("b", "done:a"))
    }
}
