package lab.vision

import org.junit.Assert.*
import org.junit.Test

class AssistantTest {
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
