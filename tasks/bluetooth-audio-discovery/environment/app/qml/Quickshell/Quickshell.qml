pragma Singleton
import QtQml
QtObject { function execDetached(args) { mockBackend.command(args) } }
