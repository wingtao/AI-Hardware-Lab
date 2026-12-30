package lab.vision

import okhttp3.*
import java.io.IOException
import java.io.InterruptedIOException
import java.net.InetSocketAddress
import java.net.Proxy
import java.util.concurrent.TimeUnit

// Never copy headers or paths from a paired request into the anonymous check.
internal fun landingRequest(base: String): Request? {
    if (base.trim().trimEnd('/') != "wss://vision.wingtao.com") return null
    return Request.Builder().url("https://vision.wingtao.com/").build()
}

// OkHttp disables its EventListener for WebSockets. Observe a separate, anonymous
// GET with the same HTTP/1.1 protocol list, then allow HTTP/2 for comparison.
internal class ProbeStage : EventListener() {
    @Volatile private var stage = "启动"
    override fun dnsStart(call: Call, domainName: String) { stage = "DNS 解析" }
    override fun connectStart(call: Call, inetSocketAddress: InetSocketAddress, proxy: Proxy) {
        stage = if (proxy.type() == Proxy.Type.DIRECT) "TCP 连接" else "代理连接"
    }
    override fun secureConnectStart(call: Call) { stage = "TLS 握手" }
    override fun connectionAcquired(call: Call, connection: Connection) { stage = "发送请求" }
    override fun requestHeadersEnd(call: Call, request: Request) { stage = "等待响应" }
    override fun responseHeadersEnd(call: Call, response: Response) { stage = "读取页面" }

    fun failure(e: IOException): String {
        val reason = when (e) {
            is InterruptedIOException -> "超时"
            else -> gatewayFailure(e, null).substringBefore("，")
        }
        return "$stage · $reason"
    }
}

internal fun probeCall(http: OkHttpClient, request: Request, stage: ProbeStage, h1: Boolean): Call {
    val builder = http.newBuilder().eventListener(stage).followRedirects(false)
        .callTimeout(5, TimeUnit.SECONDS)
    if (h1) builder.protocols(listOf(Protocol.HTTP_1_1))
    return builder.build().newCall(request)
}

internal data class ProbeResult(val message: String, val verified: Boolean = false)

internal fun landingResult(response: Response): ProbeResult {
    val protocol = response.protocol.toString()
    if (response.code != 200) return ProbeResult("$protocol · HTTP ${response.code}")
    if (!response.peekBody(256).string().startsWith("Vision HTTPS 已连接")) {
        return ProbeResult("$protocol · 页面不匹配")
    }
    return ProbeResult("$protocol · HTTPS 正常", verified = true)
}
