import QtQuick
import qs.CustomTheme

// What the buddy last said, with a tail pointing right, at the buddy.
Item {
    id: bubble
    property string text: ""
    property color accent: Theme.primary
    readonly property int tail: 8
    visible: text !== ""
    implicitHeight: words.implicitHeight + 18
    transformOrigin: Item.Right

    onTextChanged: if (text !== "") pop.restart()
    ParallelAnimation {
        id: pop
        NumberAnimation { target: bubble; property: "scale"; from: 0.85; to: 1; duration: 260; easing.type: Easing.OutBack }
        NumberAnimation { target: bubble; property: "opacity"; from: 0; to: 1; duration: 180 }
    }

    Rectangle {
        id: bubbleBox
        anchors.fill: parent
        anchors.rightMargin: bubble.tail
        radius: 10
        color: Theme.background
        border.color: bubble.accent
        border.width: 1.5
    }

    Canvas {
        width: bubble.tail + 2
        height: 14
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.bottomMargin: 12
        onPaint: {
            var ctx = getContext("2d")
            ctx.reset()
            ctx.moveTo(0, 1)
            ctx.lineTo(width - 1, height / 2)
            ctx.lineTo(0, height - 1)
            ctx.fillStyle = Theme.background
            ctx.fill()
            ctx.strokeStyle = bubble.accent
            ctx.lineWidth = 1.5
            ctx.stroke()
        }
    }

    Text {
        id: words
        anchors.left: parent.left
        anchors.right: bubbleBox.right
        anchors.verticalCenter: parent.verticalCenter
        anchors.leftMargin: 11
        anchors.rightMargin: 11
        text: bubble.text
        textFormat: Text.PlainText
        wrapMode: Text.WordWrap
        color: Theme.on_background
        font.family: Theme.fontFamily
        font.pixelSize: 12
        font.italic: true
    }
}
