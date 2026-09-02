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

    implicitWidth: 360
    implicitHeight: 300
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
            refresh()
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
            return "reinicio no disponible"
        var reset = new Date(isoDate)
        if (isNaN(reset.getTime()))
            return "reinicio no disponible"
        var remaining = Math.max(0, Math.floor((reset.getTime() - Date.now()) / 60000))
        var days = Math.floor(remaining / 1440)
        var hours = Math.floor((remaining % 1440) / 60)
        var minutes = remaining % 60
        if (days > 0) return "reinicia en " + days + "d " + hours + "h"
        if (hours > 0) return "reinicia en " + hours + "h " + minutes + "min"
        if (minutes > 0) return "reinicia en " + minutes + "min"
        return "reinicia ahora"
    }

    function formatUpdated(isoDate) {
        if (!isoDate)
            return "sin actualizar"
        var updated = new Date(isoDate)
        if (isNaN(updated.getTime()))
            return "sin actualizar"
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
                    root.lastError = "Respuesta inesperada de Claude"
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

    // --- MASCOT ANIMATION ---
    property var mascotFrames: [
        "   .----.   \n  ( x  x )  \n  (      )  \n   `----'   ",
        "  .------.  \n ( x   x  ) \n (        ) \n  `------'  ",
        "    .--.    \n   (x  x)   \n   (    )   \n    `--'    "
    ]
    property int mascotFrame: 0

    Timer {
        interval: 500
        running: root.isOpen
        repeat: true
        onTriggered: root.mascotFrame = (root.mascotFrame + 1) % root.mascotFrames.length
    }

    component ActionIcon: Button {
        property string iconSrc: ""
        implicitWidth: 28
        implicitHeight: 28
        background: Rectangle { color: "transparent" }
        contentItem: Image {
            anchors.centerIn: parent
            source: iconSrc
            width: 16
            height: 16
            sourceSize.width: 16
            sourceSize.height: 16
            fillMode: Image.PreserveAspectFit
            layer.enabled: true
            layer.effect: MultiEffect {
                colorization: 1.0
                colorizationColor: Theme.primary
            }
        }
    }

    component UsageSection: ColumnLayout {
        property string title: ""
        property string subtitle: ""
        property var window: ({})
        spacing: 4
        Layout.fillWidth: true

        RowLayout {
            Layout.fillWidth: true
            ColumnLayout {
                spacing: 0
                Layout.fillWidth: true
                Text {
                    text: title
                    color: Theme.on_background
                    font.family: Theme.fontFamily
                    font.pixelSize: 13
                    font.bold: true
                }
                Text {
                    text: subtitle
                    color: Theme.on_background
                    opacity: 0.6
                    font.family: Theme.fontFamily
                    font.pixelSize: 11
                }
            }
            Text {
                text: root.formatPercent(window.percent)
                color: root.statusColor(window.percent)
                font.family: Theme.fontFamily
                font.pixelSize: 15
                font.bold: true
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
            text: root.formatReset(window.resets_at)
            color: Theme.on_background
            opacity: 0.6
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
            id: mainBgRect
            anchors.fill: parent
            radius: 10
            opacity: 0.97

            gradient: Gradient {
                orientation: Gradient.Vertical
                GradientStop { position: 0.0; color: Theme.primary }
                GradientStop { position: 1.0; color: Theme.on_primary }
            }

            Rectangle {
                anchors.fill: parent
                anchors.margins: 2
                radius: parent.radius - 2
                color: Theme.background
            }
        }

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: 18
            spacing: 14

            // --- HEADER ---
            RowLayout {
                Layout.fillWidth: true
                spacing: 10

                Text {
                    text: root.mascotFrames[root.mascotFrame]
                    color: Theme.primary
                    font.family: "monospace"
                    font.pixelSize: 11
                }

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 0
                    Text {
                        text: "Claude Buddy"
                        color: Theme.on_background
                        font.family: Theme.fontFamily
                        font.pixelSize: 15
                        font.bold: true
                    }
                    Text {
                        text: root.syncing ? "Actualizando…" : "Uso incluido"
                        color: Theme.on_background
                        opacity: 0.6
                        font.family: Theme.fontFamily
                        font.pixelSize: 11
                    }
                }

                ActionIcon {
                    iconSrc: "../shared/icons/reboot.svg"
                    onClicked: root.refresh()
                }
            }

            Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Theme.primary; opacity: 0.3 }

            UsageSection {
                title: "Sesión actual"
                subtitle: "Ventana de 5 horas"
                window: root.summary.session || ({})
            }

            UsageSection {
                title: "Semana"
                subtitle: "Todos los modelos"
                window: root.summary.weekly || ({})
            }

            Text {
                visible: root.lastError !== "" || Boolean(root.summary.error && root.summary.error.message)
                text: root.lastError || (root.summary.error ? root.summary.error.message : "")
                color: Theme.error
                wrapMode: Text.WordWrap
                Layout.fillWidth: true
                font.family: Theme.fontFamily
                font.pixelSize: 11
            }

            Item { Layout.fillHeight: true }

            Text {
                text: root.summary.last_updated ? ("Actualizado " + root.formatUpdated(root.summary.last_updated)) : ""
                color: Theme.on_background
                opacity: 0.5
                font.family: Theme.fontFamily
                font.pixelSize: 10
                horizontalAlignment: Text.AlignRight
                Layout.fillWidth: true
            }
        }
    }
}
