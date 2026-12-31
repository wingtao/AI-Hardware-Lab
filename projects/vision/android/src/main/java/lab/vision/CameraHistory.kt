package lab.vision

internal data class BoardSetting(val ip: String, val compatible: Boolean) {
    init { cameraUrl(ip) } // Apply the same private IPv4 rule to stored and typed addresses.
}

internal data class CameraHistory(
    val external: Boolean = false,
    val recent: List<BoardSetting> = emptyList()
) {
    // A phone frame changes the default source without losing known boards.
    fun afterFrame(board: BoardSetting?): CameraHistory {
        if (board == null) return copy(external = false)
        return CameraHistory(true, (listOf(board) + recent).distinctBy { it.ip }.take(LIMIT))
    }

    fun encodeRecent() = recent.joinToString("\n") { "${it.ip}|${it.compatible}" }

    companion object {
        private const val LIMIT = 3

        fun restore(external: Boolean, saved: String): CameraHistory {
            val boards = saved.lineSequence().mapNotNull { line ->
                val compatible = line.substringAfter('|', "").toBooleanStrictOrNull()
                    ?: return@mapNotNull null
                try { BoardSetting(line.substringBefore('|'), compatible) }
                catch (_: IllegalArgumentException) { null }
            }.distinctBy { it.ip }.take(LIMIT).toList()
            return CameraHistory(external && boards.isNotEmpty(), boards)
        }
    }
}
