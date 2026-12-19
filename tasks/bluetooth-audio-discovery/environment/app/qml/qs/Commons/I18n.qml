pragma Singleton
import QtQml
QtObject {
    function t(key) { return mockBackend.translate(key) }
    function formatNumber(value) { return String(value) }
}
