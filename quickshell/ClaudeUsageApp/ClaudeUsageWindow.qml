import Quickshell
import Quickshell.Wayland
import Quickshell.Hyprland
import Quickshell.Io
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls
import QtQuick.Effects
import qs.CustomTheme

PanelWindow {
    id: root

    // --- WAYLAND CONFIGURATION ---
    WlrLayershell.layer: WlrLayer.Overlay
    exclusionMode: WlrLayershell.Ignore

    implicitWidth: 400
    implicitHeight: Math.max(380, content.implicitHeight + 68)
    color: "transparent"

    // Anchored top-right, near the Waybar module that opens this.
    anchors {
        top: true
        right: true
    }

    // --- CLICK OUTSIDE TO CLOSE (Native Hyprland) ---
    HyprlandFocusGrab {
        windows: [root]
        active: root.isOpen && root.showWindow
        onCleared: {
            if (root.isOpen)
                root.isOpen = false
        }
    }

    // --- ESCAPE KEY LISTENER ---
    Shortcut {
        sequence: "Escape"
        onActivated: {
            if (root.isOpen)
                root.isOpen = false
        }
    }

    // --- ANIMATION LOGIC (Vertical Slide + Wayland Fix) ---
    property bool isOpen: false
    property bool showWindow: false
    visible: showWindow

    onIsOpenChanged: {
        if (isOpen) {
            showWindow = true
            // Theme is only re-synced to the current wallpaper when something
            // explicitly asks for it — do that every time we open, so this
            // popup never lags behind a wallpaper change.
            Theme.reloadTheme()
            buddyFile.reload()
            now = Date.now()
            refresh()
            refreshActiveRepo()
        }
    }

    property real currentTopMargin: isOpen ? 46 : -820
    property real currentRightMargin: 12

    margins {
        top: root.currentTopMargin
        right: root.currentRightMargin
    }

    Behavior on currentTopMargin {
        NumberAnimation {
            duration: 350
            easing.type: Easing.OutQuint
            onRunningChanged: {
                if (!running && !root.isOpen)
                    root.showWindow = false
            }
        }
    }

    IpcHandler {
        target: "claude-usage"
        function toggle(): void { root.isOpen = !root.isOpen }
        function open(): void { root.isOpen = true }
        function close(): void { root.isOpen = false }
        function isOpen(): bool { return root.isOpen }
    }

    // --- DATA STATE ---
    property bool syncing: false
    property var summary: ({})
    property string lastError: ""

    // --- BUDDY ---
    // The user's own /buddy pet, shared by the buddy-bridge Claude Code mod.
    // Its drawing comes from that file, never from this repo.
    property var buddy: ({})
    property int buddyTick: 0
    property real now: Date.now()
    readonly property color buddyColor: "#4eba65"
    readonly property int buddyLineMaxAge: 30 * 60 * 1000 // keep in sync with waybar_claude_usage.py

    readonly property string buddyArt: {
        var frames = buddy.frames || []
        if (frames.length === 0)
            return ""
        // Mostly still, with a blink and a small shuffle now and then.
        var step = buddyTick % 24
        var rows = frames[0]
        if (step === 6 || step === 17)
            rows = buddy.blink || rows
        else if (step === 11 || step === 12)
            rows = frames[1] || rows
        else if (step === 22)
            rows = frames[2] || rows
        return rows.join("\n")
    }

    readonly property string buddyLine: {
        var said = new Date(buddy.said_at || "").getTime()
        return (buddy.line && !isNaN(said) && now - said < buddyLineMaxAge) ? buddy.line : ""
    }

    FileView {
        id: buddyFile
        path: (Quickshell.env("XDG_CACHE_HOME") || Quickshell.env("HOME") + "/.cache") + "/claude-usage-indicator/buddy.json"
        watchChanges: true
        printErrors: false
        onFileChanged: reload()
        onLoaded: {
            try {
                root.buddy = JSON.parse(text())
            } catch (e) {
                // Half-written: the next change brings the whole file.
            }
        }
    }

    Timer {
        interval: 250
        running: root.isOpen
        repeat: true
        onTriggered: {
            root.buddyTick++
            root.now = Date.now()
        }
    }

    // --- ACTIVE REPO (for the subtitle) ---
    property string activeRepo: ""

    function refreshActiveRepo() {
        activeRepoProcess.running = false
        activeRepoProcess.running = true
    }

    Process {
        id: activeRepoProcess
        command: ["python3", Quickshell.env("HOME") + "/.config/quickshell/ClaudeUsageApp/active_repo.py"]
        stdout: StdioCollector {
            onStreamFinished: {
                try {
                    var data = JSON.parse(this.text.trim())
                    root.activeRepo = data.repo || ""
                } catch (e) {
                    root.activeRepo = ""
                }
            }
        }
    }

    // Repo can change independently of usage data — poll it a bit faster.
    Timer {
        interval: 15000
        running: root.isOpen
        repeat: true
        onTriggered: root.refreshActiveRepo()
    }

    function statusColor(percent) {
        if (percent === null || percent === undefined)
            return Theme.outline
        if (percent >= 95)
            return Theme.error
        if (percent >= 80)
            return Theme.secondary
        return Theme.primary
    }

    function formatPercent(value) {
        return (typeof value === "number") ? Math.round(value) + "%" : "—"
    }

    function formatReset(isoDate) {
        if (!isoDate)
            return "Reset time unavailable"
        var reset = new Date(isoDate)
        if (isNaN(reset.getTime()))
            return "Reset time unavailable"
        var remaining = Math.max(0, Math.floor((reset.getTime() - Date.now()) / 60000))
        var days = Math.floor(remaining / 1440)
        var hours = Math.floor((remaining % 1440) / 60)
        var minutes = remaining % 60
        if (days > 0) return "Resets in " + days + "d " + hours + "h"
        if (hours > 0) return "Resets in " + hours + "h " + minutes + "min"
        if (minutes > 0) return "Resets in " + minutes + "min"
        return "Resets now"
    }

    function formatUpdated(isoDate) {
        if (!isoDate)
            return "not updated yet"
        var updated = new Date(isoDate)
        if (isNaN(updated.getTime()))
            return "not updated yet"
        return updated.toLocaleTimeString(Qt.locale(), "HH:mm")
    }

    function refresh() {
        if (syncing)
            return
        syncing = true
        fetchProcess.running = false
        fetchProcess.running = true
    }

    Process {
        id: fetchProcess
        command: ["python3", Quickshell.env("HOME") + "/Documents/R4D/claude-usage-indicator/claude_usage_parser.py"]
        stdout: StdioCollector {
            onStreamFinished: {
                try {
                    root.summary = JSON.parse(this.text.trim())
                    root.lastError = ""
                } catch (e) {
                    root.lastError = "Unexpected response from Claude"
                }
                root.syncing = false
            }
        }
    }

    // Keep it fresh while open, without hammering the API.
    Timer {
        interval: 90000
        running: root.isOpen
        repeat: true
        onTriggered: root.refresh()
    }

    component ActionIcon: Button {
        property string iconSrc: ""
        implicitWidth: 24
        implicitHeight: 24
        background: Rectangle { color: "transparent" }
        contentItem: Image {
            anchors.centerIn: parent
            source: iconSrc
            width: 14
            height: 14
            sourceSize.width: 14
            sourceSize.height: 14
            fillMode: Image.PreserveAspectFit
            layer.enabled: true
            layer.effect: MultiEffect {
                colorization: 1.0
                colorizationColor: Theme.on_background
            }
        }
    }

    // A single usage row: [title + reset] ... [bar] ... [percent used]
    // matches Claude's own usage panel layout.
    component UsageRow: RowLayout {
        property string title: ""
        property var window: ({})
        Layout.fillWidth: true
        spacing: 14

        ColumnLayout {
            spacing: 2
            Text {
                text: title
                color: Theme.on_background
                font.family: Theme.fontFamily
                font.pixelSize: 13
                font.bold: true
            }
            Text {
                text: root.formatReset(window.resets_at)
                color: Theme.on_background
                opacity: 0.6
                font.family: Theme.fontFamily
                font.pixelSize: 11
            }
        }

        Rectangle {
            Layout.fillWidth: true
            implicitHeight: 6
            radius: 3
            color: Theme.surface_variant

            Rectangle {
                height: parent.height
                radius: 3
                color: root.statusColor(window.percent)
                width: (typeof window.percent === "number")
                    ? parent.width * Math.max(0, Math.min(100, window.percent)) / 100
                    : 0
                Behavior on width { NumberAnimation { duration: 300; easing.type: Easing.OutQuad } }
            }
        }

        Text {
            text: root.formatPercent(window.percent) + " used"
            color: Theme.on_background
            opacity: 0.75
            font.family: Theme.fontFamily
            font.pixelSize: 11
        }
    }

    // ==========================================
    // MAIN PANEL
    // ==========================================
    Item {
        anchors.fill: parent
        anchors.margins: 16

        Rectangle {
            anchors.fill: parent
            radius: 10
            opacity: 0.97
            color: Theme.background
        }

        ColumnLayout {
            id: content
            anchors.fill: parent
            anchors.margins: 18
            spacing: 14

            // --- HEADER ---
            RowLayout {
                Layout.fillWidth: true
                spacing: 10

                ColumnLayout {
                    Layout.fillWidth: true
                    Layout.alignment: Qt.AlignTop
                    spacing: 0
                    Text {
                        text: "Claude Code"
                        color: Theme.on_background
                        font.family: Theme.fontFamily
                        font.pixelSize: 15
                        font.bold: true
                    }
                    Text {
                        text: root.syncing
                            ? "Updating…"
                            : (root.activeRepo ? ("Working in " + root.activeRepo) : "Included usage")
                        color: Theme.on_background
                        opacity: 0.6
                        font.family: Theme.fontFamily
                        font.pixelSize: 11
                        elide: Text.ElideRight
                        Layout.fillWidth: true
                    }

                    SpeechBubble {
                        text: root.buddyLine
                        accent: root.buddyColor
                        Layout.fillWidth: true
                        Layout.topMargin: 10
                    }
                }

                ColumnLayout {
                    visible: root.buddyArt !== ""
                    Layout.alignment: Qt.AlignBottom
                    spacing: 4
                    Text {
                        text: root.buddyArt
                        textFormat: Text.PlainText
                        color: root.buddyColor
                        font.family: "monospace"
                        font.pixelSize: 13
                        // Fixed, so a frame of another width never moves the bubble.
                        Layout.preferredWidth: buddyMetrics.advanceWidth
                        TextMetrics {
                            id: buddyMetrics
                            font.family: "monospace"
                            font.pixelSize: 13
                            text: "MMMMMMMMMMMM"
                        }
                    }
                    Text {
                        text: root.buddy.name || ""
                        textFormat: Text.PlainText
                        color: Theme.on_background
                        opacity: 0.6
                        font.family: Theme.fontFamily
                        font.pixelSize: 11
                        Layout.alignment: Qt.AlignHCenter
                    }
                }
            }

            Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Theme.primary; opacity: 0.3 }

            UsageRow {
                title: "Current session"
                window: root.summary.session || ({})
            }

            Text {
                text: "Weekly limits"
                color: Theme.on_background
                font.family: Theme.fontFamily
                font.pixelSize: 13
                font.bold: true
                Layout.topMargin: 4
            }

            UsageRow {
                title: "All models"
                window: root.summary.weekly || ({})
            }

            Item { Layout.fillHeight: true }

            Text {
                visible: root.lastError !== "" || Boolean(root.summary.error && root.summary.error.message)
                text: root.lastError || (root.summary.error ? root.summary.error.message : "")
                color: Theme.error
                wrapMode: Text.WordWrap
                Layout.fillWidth: true
                font.family: Theme.fontFamily
                font.pixelSize: 11
            }

            // --- FOOTER: last updated + refresh, like Claude's own panel ---
            RowLayout {
                Layout.fillWidth: true
                spacing: 6

                Item { Layout.fillWidth: true }

                Text {
                    text: "Last updated: " + root.formatUpdated(root.summary.last_updated)
                    color: Theme.on_background
                    opacity: 0.5
                    font.family: Theme.fontFamily
                    font.pixelSize: 10
                }

                ActionIcon {
                    iconSrc: "../shared/icons/reboot.svg"
                    onClicked: root.refresh()
                }
            }
        }
    }
}
