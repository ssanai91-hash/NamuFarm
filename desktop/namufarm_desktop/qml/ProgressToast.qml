// 나무팜 V2 진행 알림 (오른쪽 아래, 작업을 막지 않음)
// 표시 전용: 기존 작업의 제목·진행 문구·결과 문구를 받아 보여준다. 닫아도 작업은 취소되지 않는다.
import QtQuick
import QtQuick.Layouts

Item {
    id: root
    width: 420
    height: body.implicitHeight + 56

    property string title: ""
    property string phase: "hidden"      // hidden | working | success | error
    property var steps: []               // 진행 문구 (마지막이 현재 단계)
    property string message: ""
    property real startedAt: 0
    property real finishedSeconds: 0
    property bool large: false
    readonly property real k: large ? 1.1 : 1.0
    readonly property string fontFamily: "Malgun Gothic"
    readonly property color tone: phase === "error" ? "#F19B94" : phase === "success" ? "#80D5A1" : "#F2D38A"
    property int elapsed: 0
    function dismiss() { if (typeof toastHost !== "undefined") toastHost.dismiss() }

    Timer {
        interval: 250; repeat: true; running: root.phase === "working"
        onTriggered: root.elapsed = Math.max(0, Math.floor((Date.now() - root.startedAt) / 1000))
    }
    Timer {
        id: autoHide
        interval: Math.min(7000, 2600 + root.message.length * 45)
        running: root.phase === "success"
        onTriggered: root.dismiss()
    }

    // 그림자
    Repeater {
        model: 4
        Rectangle {
            x: panel.x - index * 2; y: panel.y + 6 - index * 2
            width: panel.width + index * 4; height: panel.height + index * 4
            radius: panel.radius + index * 2
            color: "#000000"
            opacity: 0.22 - index * 0.05
        }
    }

    Rectangle {
        id: panel
        x: 12; y: 6
        width: root.width - 24
        height: body.implicitHeight + 32
        radius: 16
        color: "#1C2025"
        border.width: 1
        border.color: Qt.rgba(root.tone.r, root.tone.g, root.tone.b, 0.45)
        clip: true

        // 왼쪽 상태색 띠
        Rectangle {
            anchors.left: parent.left; anchors.top: parent.top; anchors.bottom: parent.bottom
            anchors.topMargin: 16; anchors.bottomMargin: 16; anchors.leftMargin: 1
            width: 4; radius: 2
            color: root.tone
        }

        Column {
            id: body
            x: 22; y: 16
            width: panel.width - 40
            spacing: 12

            RowLayout {
                width: body.width
                spacing: 12
                // 상태 표시: 진행 중이면 도는 고리, 끝나면 ✓ / !
                Item {
                    width: 26; height: 26
                    Canvas {
                        id: ring
                        anchors.fill: parent
                        visible: root.phase === "working"
                        onPaint: {
                            var c = getContext("2d");
                            c.reset();
                            c.lineWidth = 3;
                            c.strokeStyle = "rgba(242,211,138,0.18)";
                            c.beginPath(); c.arc(13, 13, 10, 0, Math.PI * 2); c.stroke();
                            c.strokeStyle = "#F2D38A";
                            c.lineCap = "round";
                            c.beginPath(); c.arc(13, 13, 10, -Math.PI / 2, Math.PI * 0.9); c.stroke();
                        }
                        RotationAnimation on rotation {
                            running: root.phase === "working"
                            from: 0; to: 360; duration: 900; loops: Animation.Infinite
                        }
                    }
                    Rectangle {
                        anchors.fill: parent
                        radius: 13
                        visible: root.phase !== "working"
                        color: Qt.rgba(root.tone.r, root.tone.g, root.tone.b, 0.18)
                        Text {
                            anchors.centerIn: parent
                            text: root.phase === "error" ? "!" : "✓"
                            color: root.tone
                            font.pixelSize: 15
                            font.bold: true
                        }
                    }
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 2
                    Text {
                        Layout.fillWidth: true
                        text: root.phase === "success" ? "완료" : root.phase === "error" ? "확인이 필요합니다" : "처리 중"
                        color: root.tone
                        font.family: root.fontFamily
                        font.pixelSize: 13 * root.k
                        font.bold: true
                    }
                    Text {
                        Layout.fillWidth: true
                        text: root.title
                        textFormat: Text.PlainText
                        elide: Text.ElideRight
                        color: "#F2F4F3"
                        font.family: root.fontFamily
                        font.pixelSize: 17 * root.k
                        font.bold: true
                    }
                }
                Text {
                    visible: root.phase === "working" || root.finishedSeconds > 0
                    text: root.phase === "working" ? root.elapsed + "초" : root.finishedSeconds.toFixed(1) + "초"
                    color: "#8E9AA3"
                    font.family: root.fontFamily
                    font.pixelSize: 14 * root.k
                    Layout.alignment: Qt.AlignTop
                }
                Rectangle {
                    Layout.alignment: Qt.AlignTop
                    width: 26; height: 26; radius: 8
                    color: closeArea.containsMouse ? "#2E343B" : "transparent"
                    visible: root.phase !== "working"
                    Text { anchors.centerIn: parent; text: "✕"; color: "#ABB5BD"; font.pixelSize: 13 }
                    MouseArea { id: closeArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: root.dismiss() }
                }
            }

            // 진행 막대 (끝을 알 수 없는 작업이라 흐르는 막대)
            Rectangle {
                width: body.width
                height: 4; radius: 2
                color: "#2A3037"
                clip: true
                Rectangle {
                    id: bar
                    height: parent.height; radius: 2
                    width: root.phase === "working" ? parent.width * 0.35 : parent.width
                    x: 0
                    color: root.tone
                    SequentialAnimation on x {
                        running: root.phase === "working"
                        loops: Animation.Infinite
                        NumberAnimation { from: -bar.width; to: bar.parent.width; duration: 1300; easing.type: Easing.InOutQuad }
                    }
                    onWidthChanged: if (root.phase !== "working") x = 0
                }
            }

            // 단계 목록 (최근 4개)
            Column {
                width: body.width
                spacing: 7
                visible: root.steps.length > 0
                Repeater {
                    model: root.steps.slice(-4)
                    Row {
                        spacing: 10
                        readonly property bool current: index === Math.min(root.steps.length, 4) - 1 && root.phase === "working"
                        readonly property bool failed: index === Math.min(root.steps.length, 4) - 1 && root.phase === "error"
                        Rectangle {
                            width: 16; height: 16; radius: 8
                            anchors.verticalCenter: parent.verticalCenter
                            color: parent.current ? "transparent" : parent.failed ? "#41292B" : "#24392D"
                            border.width: parent.current ? 2 : 0
                            border.color: "#F2D38A"
                            Text {
                                anchors.centerIn: parent
                                visible: !parent.parent.current
                                text: parent.parent.failed ? "!" : "✓"
                                color: parent.parent.failed ? "#F19B94" : "#80D5A1"
                                font.pixelSize: 10; font.bold: true
                            }
                        }
                        Text {
                            width: body.width - 30
                            text: modelData
                            textFormat: Text.PlainText
                            elide: Text.ElideRight
                            color: parent.current ? "#F2F4F3" : "#9AA6AF"
                            font.family: root.fontFamily
                            font.pixelSize: 14 * root.k
                            font.bold: parent.current
                        }
                    }
                }
            }

            // 결과 문구
            Rectangle {
                width: body.width
                visible: root.phase !== "working" && root.message.length > 0
                implicitHeight: resultText.implicitHeight + 20
                radius: 10
                color: root.phase === "error" ? "#2E2022" : "#1E2A24"
                Text {
                    id: resultText
                    x: 12; y: 10
                    width: parent.width - 24
                    text: root.message
                    textFormat: Text.PlainText
                    wrapMode: Text.WordWrap
                    maximumLineCount: 4
                    elide: Text.ElideRight
                    lineHeight: 1.3
                    color: root.phase === "error" ? "#F4C2BD" : "#CFE3D8"
                    font.family: root.fontFamily
                    font.pixelSize: 14 * root.k
                }
            }
            Text {
                width: body.width
                visible: root.phase === "working"
                text: "처리하는 동안 화면의 버튼은 잠시 꺼집니다. 끝나면 자동으로 다시 켜집니다."
                wrapMode: Text.WordWrap
                color: "#6F7B84"
                font.family: root.fontFamily
                font.pixelSize: 12 * root.k
            }
        }
    }
}
