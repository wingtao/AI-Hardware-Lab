package lab.vision

import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger
import javax.crypto.KeyGenerator
import kotlin.concurrent.thread
import org.junit.Assert.*
import org.junit.Test

class SessionTest {
    @Test fun encryptedPairingBoundToVerifiedGateway() {
        val secret = "test-only-".repeat(5)
        val key = KeyGenerator.getInstance("AES").generateKey()
        val base = requireNotNull(pairingAddress(" wss://example.test/ "))
        assertEquals("wss://example.test", base)
        assertNull(pairingAddress("ws://127.0.0.1:8766"))
        assertNull(pairingAddress("wss://user@example.test"))
        val encoded = seal(key, base, secret)
        assertNotEquals(encoded, seal(key, base, secret))
        assertFalse(encoded.contains(secret))
        assertEquals(secret, unseal(key, base, encoded))
        assertThrows(java.security.GeneralSecurityException::class.java) {
            unseal(key, "wss://example.test.other", encoded)
        }
        assertThrows(Exception::class.java) { unseal(key, base, encoded.drop(1)) }
    }

    @Test fun stopCannotReleaseDuringIoAndContinuesPastErrors() {
        val gate = AudioGate()
        val inside = CountDownLatch(1)
        val finish = CountDownLatch(1)
        val releases = AtomicInteger()
        val reader = thread {
            gate.use {
                inside.countDown()
                finish.await(2, TimeUnit.SECONDS)
            }
        }
        assertTrue(inside.await(2, TimeUnit.SECONDS))
        val closer = thread {
            gate.close({ error("already stopped") }, { releases.incrementAndGet() })
        }
        try {
            closer.join(60)
            assertEquals(0, releases.get())
        } finally { finish.countDown() }
        closer.join(2000)
        reader.join(2000)
        assertTrue(gate.closed)
        assertNull(gate.use { 1 })
        gate.close({ releases.incrementAndGet() })
        assertEquals(1, releases.get())
    }

    @Test fun echoStopsOnlyAfterPlayback() {
        val echo = Feedback("echo", 0)
        assertTrue(echo.prompt(0, 4200, false).contains("一二三"))
        echo.recorded()
        assertTrue(echo.finishedCapture)
        assertTrue(echo.prompt(2100, 0, false).contains("等待"))
        assertNull(echo.endReason(2100, false))
        echo.reply(2300)
        assertTrue(echo.prompt(2600, 0, true).contains("正在回放"))
        assertNull(echo.endReason(3600, true))
        assertTrue(echo.endReason(4400, false)!!.contains("AI 对话"))
    }

    @Test fun silentRecordingGivesNextStepInsteadOfReportingSuccess() {
        val echo = Feedback("echo", 0)
        echo.prompt(1100, 0, false)
        echo.recorded()
        echo.reply(2300)
        assertTrue(echo.endReason(4400, false)!!.contains("无声"))
    }

    @Test fun stalledAudioOrEchoDoesNotBlockTheNextSession() {
        val echo = Feedback("echo", 0)
        assertTrue(echo.endReason(7000, false)!!.contains("录音超时"))
        echo.recorded()
        assertTrue(echo.endReason(13000, false)!!.contains("未收到回声"))
        echo.reply(15000)
        assertTrue(echo.endReason(22000, true)!!.contains("播放超时"))
    }

    @Test fun liveFeedbackIncludesSilenceDetectionInterruptionAndFollowup() {
        val live = Feedback("live", 0)
        assertTrue(live.prompt(1, 0, false).contains("已就绪"))
        assertTrue(live.prompt(9000, 0, false).contains("麦克风"))
        live.heard(10000)
        assertTrue(live.prompt(11100, 2500, false).contains("听到了"))
        assertTrue(live.prompt(23000, 0, false).contains("没收到回答"))
        live.reply(24000)
        assertFalse(live.finishedCapture)
        assertTrue(live.prompt(25500, 0, true).contains("正在回答"))
        live.heard(26000)
        assertTrue(live.prompt(26100, 900, false).contains("听到了"))
        live.reply(27000)
        assertTrue(live.prompt(28500, 0, false).contains("继续提问"))
        assertNull(live.endReason(300000, false))
    }

    @Test fun pcmMeterUsesSignedLittleEndianSamplesAndValidRange() {
        val bytes = byteArrayOf(0,0, -1,0, 0,-128)
        assertEquals(0, pcmPeak(bytes, 2))
        assertEquals(255, pcmPeak(bytes, 4))
        assertEquals(32768, pcmPeak(bytes, 6))
        assertEquals(50 * 1920, TEST_BYTES)
    }
}
