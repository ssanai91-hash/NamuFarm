// 나무팜 V2 연결·설정 화면 (QML).
// 표시 전용: 버튼과 스위치는 Python의 기존 위젯을 눌러 줄 뿐이고, 서버 주소는 읽기 전용이다.
import QtQuick

Rectangle {
    id: root
    color: "#15171A"

    // ---- Python에서 채우는 값 ----
    property string connection: ""
    property bool connected: false
    property string lastSync: ""
    property string pending: ""
    property bool waiting: false
    property var actions: ({})      // {connect:{text,enabled}, ...}
    property var switches: []       // [{key,title,note,on}]
    property string copyNote: ""
    property string url: ""
    property string copyPath: ""
    property bool advanced: false
    property bool busy: false
    property bool large: false

    readonly property real k: large ? 1.12 : 1.0
    readonly property string fontFamily: "Malgun Gothic"
    readonly property color ink: "#F2F4F3"
    readonly property color soft: "#B4BEC6"
    readonly property color good: "#9DDFB4"
    readonly property color warn: "#F3C377"
    readonly property bool wide: width > 1000 * k

    function tint(c, a) { return Qt.rgba(c.r, c.g, c.b, a) }

    Flickable {
        id: flick
        anchors.fill: parent
        contentHeight: page.height + 20
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        Column {
            id: page
            x: 6; y: 8
            width: Math.min(flick.width - 22, 1560 * root.k)
            spacing: 14
            Grid {
                id: top
                width: parent.width
                columns: root.wide ? 2 : 1
                spacing: 14
                readonly property real cell: root.wide ? (width - 14) / 2 : width
                readonly property real tall: root.wide ? Math.max(linkCard.need, viewCard.need) : 0
                Card {
                    id: linkCard
                    width: top.cell; height: Math.max(need, top.tall)
                    title: "서버 연결"; tone: root.connected ? root.good : root.warn
                    Row {
                        spacing: 14
                        Rectangle {
                            anchors.verticalCenter: parent.verticalCenter
                            width: 50 * root.k; height: width; radius: width / 2
                            color: root.tint(linkCard.tone, 0.16); border.color: root.tint(linkCard.tone, 0.5)
                            Rectangle { anchors.centerIn: parent; width: 16 * root.k; height: width; radius: width / 2; color: linkCard.tone }
                        }
                        Column {
                            anchors.verticalCenter: parent.verticalCenter; spacing: 3
                            T { text: root.connection; size: 24; font.bold: true; color: "#FFFFFF" }
                            T { text: root.connected ? "저장된 자료는 인터넷이 끊겨도 볼 수 있어요" : "아래 버튼으로 연결을 확인해주세요"; size: 15; color: root.soft }
                        }
                    }
                    Line { caption: "최근 가져오기"; value: root.lastSync }
                    Line { caption: "변경사항"; value: root.pending; fore: root.waiting ? root.warn : root.ink }
                    Row {
                        spacing: 10
                        ActBtn { name: "connect"; tone: "green"; size: 18; height: 54 * root.k; width: textWidth + 48 }
                        ActBtn { name: "open"; visible: a.enabled; size: 16; height: 54 * root.k; width: textWidth + 40 }
                    }
                    T { visible: root.busy; text: "작업이 끝나면 버튼이 켜집니다"; size: 14; color: root.soft }
                }
                Card {
                    id: viewCard
                    width: top.cell; height: Math.max(need, top.tall)
                    title: "화면과 자동 확인"; tone: "#A5C9FA"
                    Repeater {
                        model: root.switches.length
                        Item {
                            id: line
                            required property int index
                            readonly property var c: root.switches[index] || ({key: "", title: "", note: "", on: false})
                            width: parent.width; height: Math.max(54 * root.k, words.height + 8)
                            Column {
                                id: words
                                anchors.left: parent.left; anchors.right: knob.left; anchors.rightMargin: 18
                                anchors.verticalCenter: parent.verticalCenter; spacing: 3
                                T { width: parent.width; text: line.c.title; size: 18; font.bold: true; color: root.ink; wrapMode: Text.WordWrap }
                                T { width: parent.width; text: line.c.note; size: 15; color: root.soft; wrapMode: Text.WordWrap }
                            }
                            Rectangle {
                                id: knob
                                anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                                width: 76 * root.k; height: 38 * root.k; radius: height / 2
                                color: line.c.on ? "#2E7F57" : "#343B43"; border.color: line.c.on ? "#5FC493" : "#67727D"
                                Behavior on color { ColorAnimation { duration: 120 } }
                                T { x: line.c.on ? 12 * root.k : parent.width - width - 11 * root.k; anchors.verticalCenter: parent.verticalCenter; text: line.c.on ? "켬" : "끔"; size: 15; font.bold: true; color: "#FFFFFF" }
                                Rectangle {
                                    width: 28 * root.k; height: width; radius: width / 2; color: "#FFFFFF"
                                    y: 5 * root.k; x: line.c.on ? parent.width - width - 5 * root.k : 5 * root.k
                                    Behavior on x { NumberAnimation { duration: 120 } }
                                }
                            }
                            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: namufarm.toggle(line.c.key) }
                        }
                    }
                }
            }
            Card {
                width: parent.width; height: need
                title: "로컬 엑셀 사본"; tone: root.good
                T { width: parent.width; text: root.copyNote; size: 16; color: "#D9DFE3"; wrapMode: Text.WordWrap }
                ActBtn { name: "copy"; size: 17; height: 48 * root.k; width: textWidth + 44 }
            }
            Card {
                width: parent.width; height: need
                title: "고급"; tone: "#C7D0D7"
                Btn { size: 16; height: 44 * root.k; width: textWidth + 40; text: root.advanced ? "서버 주소 · 자료 복구 접기" : "서버 주소 · 자료 복구 펼치기"; onClicked: namufarm.toggle("advanced") }
                Column {
                    visible: root.advanced
                    width: parent.width; spacing: 14
                    Line { caption: "서버 주소"; value: root.url }
                    Line { caption: "엑셀 위치"; value: root.copyPath }
                    Row {
                        spacing: 10
                        ActBtn { name: "resolve"; size: 16; height: 46 * root.k; width: textWidth + 40 }
                        ActBtn { name: "legacy"; size: 16; height: 46 * root.k; width: textWidth + 40 }
                    }
                    T { width: parent.width; text: "연결 실패 시 서버 주소를 확인해주세요. 이전 자료 복원은 복원이 필요한 경우에만 사용합니다."; size: 15; color: root.soft; wrapMode: Text.WordWrap }
                }
            }
        }
    }
    Grip { flick: flick; visible: flick.contentHeight > flick.height + 1; anchors.right: parent.right; anchors.rightMargin: 3; anchors.top: parent.top; anchors.bottom: parent.bottom }

    // ===================== 구성 요소 =====================
    component T: Text {
        property real size: 16
        textFormat: Text.PlainText
        elide: wrapMode === Text.NoWrap ? Text.ElideRight : Text.ElideNone
        font.family: root.fontFamily
        font.pixelSize: size * root.k
    }
    component Pick: TextEdit {
        textFormat: TextEdit.PlainText
        readOnly: true; selectByMouse: true; selectionColor: "#4B7FC4"
        font.family: root.fontFamily
    }
    component Tag: Rectangle {
        property alias text: tagText.text
        property color fore: "#FFFFFF"
        property color back: "#333333"
        width: tagText.implicitWidth + 20; height: tagText.implicitHeight + 8; radius: height / 2
        color: back
        T { id: tagText; anchors.centerIn: parent; size: 14; font.bold: true; color: parent.fore }
    }
    component Btn: Item {
        id: btn
        property string text: ""
        property string tone: "plain"       // plain | on | green
        property real size: 16
        readonly property real textWidth: btnText.implicitWidth
        signal clicked()
        readonly property var face: ({plain: ["#3A424B", "#2A3037", "#5A6672"], green: ["#369664", "#246A47", "#4FB583"],
                                      on: ["#4B5661", "#38424C", "#C7D0D7"]})[tone]
        opacity: enabled ? 1 : 0.42
        scale: btnArea.pressed ? 0.98 : 1
        Behavior on scale { NumberAnimation { duration: 90 } }
        Rectangle {
            anchors.fill: parent
            radius: Math.min(13, height * 0.28)
            gradient: Gradient {
                GradientStop { position: 0; color: btnArea.containsMouse && btn.enabled ? Qt.lighter(btn.face[0], 1.18) : btn.face[0] }
                GradientStop { position: 1; color: btnArea.containsMouse && btn.enabled ? Qt.lighter(btn.face[1], 1.18) : btn.face[1] }
            }
            border.color: btn.face[2]
            T { id: btnText; anchors.centerIn: parent; text: btn.text; size: btn.size; font.bold: true; color: "#FFFFFF" }
        }
        MouseArea { id: btnArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: btn.clicked() }
    }
    component Grip: Item {
        id: gripRoot
        property Flickable flick
        width: 10
        visible: flick.contentHeight > flick.height + 1
        Rectangle {
            id: bar
            readonly property real room: parent.height - height
            readonly property real span: Math.max(1, gripRoot.flick.contentHeight - gripRoot.flick.height)
            x: 2; width: 6; radius: 3
            height: Math.max(36, parent.height * gripRoot.flick.height / Math.max(1, gripRoot.flick.contentHeight))
            y: Math.max(0, Math.min(room, (gripRoot.flick.contentY - gripRoot.flick.originY) / span * room))
            color: gripArea.containsMouse || gripArea.pressed ? "#8EA3B8" : "#55616D"
        }
        MouseArea {
            id: gripArea
            anchors.fill: parent
            hoverEnabled: true
            function jump(y) { gripRoot.flick.contentY = gripRoot.flick.originY + Math.max(0, Math.min(1, (y - bar.height / 2) / Math.max(1, bar.room))) * bar.span }
            onPressed: (mouse) => jump(mouse.y)
            onPositionChanged: (mouse) => { if (pressed) jump(mouse.y) }
        }
    }
    component ActBtn: Btn {
        property string name: ""
        readonly property var a: root.actions[name] || ({text: "", enabled: false})
        text: a.text; enabled: a.enabled
        onClicked: namufarm.run(name)
    }
    component Line: Item {
        property string caption: ""
        property string value: ""
        property color fore: root.ink
        width: parent ? parent.width : 0; height: lineValue.height + 2
        T { id: lineCaption; width: 110 * root.k; text: caption; size: 16; color: root.soft }
        Pick { id: lineValue; anchors.left: lineCaption.right; anchors.right: parent.right; text: value; wrapMode: TextEdit.Wrap; font.pixelSize: 17 * root.k; font.bold: true; color: parent.fore }
    }
    component Card: Rectangle {
        id: card
        property string title: ""
        property color tone: "#FFFFFF"
        readonly property real need: inner.y + inner.height + 22
        default property alias content: inner.data
        radius: 18
        gradient: Gradient {
            GradientStop { position: 0; color: Qt.tint("#22272D", root.tint(card.tone, 0.07)) }
            GradientStop { position: 1; color: "#1A1D21" }
        }
        border.color: root.tint(card.tone, 0.32)
        Rectangle { x: 20; anchors.verticalCenter: cardTitle.verticalCenter; width: 4; height: 20 * root.k; radius: 2; color: card.tone }
        T { id: cardTitle; x: 33; y: 18; text: card.title; size: 19; font.bold: true; color: "#FFFFFF" }
        Column { id: inner; x: 22; width: parent.width - 44; anchors.top: cardTitle.bottom; anchors.topMargin: 16; spacing: 14 }
    }
}
