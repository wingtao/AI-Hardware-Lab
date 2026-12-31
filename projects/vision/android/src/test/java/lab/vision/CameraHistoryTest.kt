package lab.vision

import org.junit.Assert.*
import org.junit.Test

class CameraHistoryTest {
    private val home = BoardSetting("192.168.1.20", false)
    private val hotspot = BoardSetting("192.168.43.11", true)
    private fun reopen(history: CameraHistory) =
        CameraHistory.restore(history.external, history.encodeRecent())

    @Test fun firstLaunchAndRestartWithHotspot() {
        assertEquals(CameraHistory(), CameraHistory.restore(false, ""))
        val saved = reopen(CameraHistory().afterFrame(hotspot))
        assertTrue(saved.external)
        assertEquals(hotspot, saved.recent.first())
        assertEquals(saved, saved.afterFrame(hotspot))
    }

    @Test fun phoneDoesNotEraseBoardsAndLastModeFollowsAddress() {
        val saved = CameraHistory().afterFrame(home).afterFrame(hotspot)
        val phone = reopen(saved.afterFrame(null))
        assertFalse(phone.external)
        assertEquals(listOf(hotspot, home), phone.recent)
        val updated = reopen(phone.afterFrame(home.copy(compatible = true)))
        assertTrue(updated.external)
        assertEquals(listOf(home.copy(compatible = true), hotspot), updated.recent)
    }

    @Test fun onlyThreeMostRecentDistinctBoards() {
        val boards = (1..5).map { BoardSetting("10.0.0.$it", false) }
        val history = boards.fold(CameraHistory()) { h, board -> h.afterFrame(board) }
        assertEquals(boards.takeLast(3).reversed(), reopen(history).recent)
        assertEquals(boards.take(3), CameraHistory.restore(true, CameraHistory(true, boards).encodeRecent()).recent)
    }

    @Test fun invalidOrEmptyRecordsCannotEnableExternalCamera() {
        for (data in listOf("", "8.8.8.8|true", "10.0.0.1|yes", "192.168.1.3/path|false", "192.168.0.01|true")) {
            assertEquals(CameraHistory(), CameraHistory.restore(true, data))
        }
        val history = CameraHistory.restore(true, "bad\n192.168.1.20|false\n192.168.1.20|true")
        assertEquals(listOf(home), history.recent)
    }
}
