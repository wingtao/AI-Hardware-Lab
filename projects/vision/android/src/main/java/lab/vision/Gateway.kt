package lab.vision

import okhttp3.Request
import java.io.EOFException
import java.net.ConnectException
import java.net.NoRouteToHostException
import java.net.SocketException
import java.net.SocketTimeoutException
import java.net.UnknownHostException
import java.security.cert.CertificateException
import javax.net.ssl.SSLException
import javax.net.ssl.SSLPeerUnverifiedException

internal fun gatewayRequest(base: String, token: String, mode: String): Request {
    val secret = token.trim()
    require(secret.length >= 24 && secret.all { it in '!'..'~' }) {
        "请检查网关口令，至少 24 字符，不能包含空格"
    }
    val path = when (mode) {
        "check", "echo" -> "echo"
        "live" -> "live"
        else -> error("不支持的会话")
    }
    val url = gatewayUrl(base.trim(), path)
    return Request.Builder().url(url).header("Authorization", "Bearer $secret").build()
}

// Do not display exception messages, request headers, or server response bodies.
internal fun gatewayFailure(error: Throwable, code: Int?): String {
    if (code != null && code != 101) return when (code) {
        401, 403 -> "HTTP $code · 访问被拒绝，请核对网关口令"
        404 -> "HTTP 404 · 检查网关地址，不要附加 /ws/echo 或 /ws/live"
        407 -> "HTTP 407 · 代理要求认证，请检查网络代理"
        429 -> "HTTP 429 · 请求过多，请稍后重试"
        in 500..599 -> "HTTP $code · 网关或代理服务异常，请换网络复测"
        else -> "HTTP $code · 未建立 WebSocket，请检查地址、代理或网络登录页"
    }
    val causes = generateSequence(error) { it.cause }.take(8).toList()
    return when {
        causes.any { it is CertificateException || it is SSLPeerUnverifiedException } ->
            "TLS 证书验证失败，请检查手机时间、地址和网络代理"
        causes.any { it is UnknownHostException } -> "DNS 解析失败，请检查域名和网络"
        causes.any { it is SocketTimeoutException } -> "连接超时，请切换 Wi-Fi 或移动数据重试"
        causes.any { it is ConnectException || it is NoRouteToHostException } ->
            "无法连接网关，请检查网络和端口"
        causes.any { it is SSLException } -> "TLS 握手或传输失败，请检查 VPN、代理和网络"
        causes.any { it is SocketException || it is EOFException } ->
            "连接被重置或提前关闭，请检查 VPN、代理并换网络重试"
        else -> "WebSocket 连接失败（${error.javaClass.simpleName}）"
    }
}
