// 나무팜 V2 업무현황 (QML 시범 화면)
// 표시 전용: 값은 Python(기존 refresh_dashboard 집계)에서 받고, 버튼은 기존 이동 함수를 호출만 한다.
import QtQuick
import QtQuick.Layouts

Rectangle {
    id: root
    color: "#15171A"

    // ---- Python에서 채우는 값 ----
    property var cards: []          // [{key,title,number,unit,accent,hint}]
    property var amounts: []        // [{key,title,number,unit,caption}]
    property string dateText: ""
    property string statusText: ""
    property bool statusAlert: false
    property bool statusBusy: false
    property bool manualEnabled: true
    property bool shippingEnabled: true
    property bool large: false

    readonly property real k: large ? 1.12 : 1.0
    readonly property string fontFamily: "Malgun Gothic"
    readonly property int gap: 20
    readonly property bool narrow: width < 1000

    Flickable {
        id: flick
        anchors.fill: parent
        contentWidth: width
        contentHeight: column.implicitHeight + 64
        clip: true
        boundsBehavior: Flickable.StopAtBounds

        ColumnLayout {
            id: column
            x: 32
            y: 28
            width: flick.width - 64
            spacing: root.gap

            // ---------- 머리글 ----------
            RowLayout {
                Layout.fillWidth: true
                spacing: 16
                ColumnLayout {
                    spacing: 4
                    Text {
                        text: "NAMUFARM"
                        color: "#89C79B"
                        font.family: root.fontFamily
                        font.pixelSize: 13 * root.k
                        font.bold: true
                        font.letterSpacing: 3
                    }
                    Text {
                        text: "오늘의 업무"
                        color: "#F2F4F3"
                        font.family: root.fontFamily
                        font.pixelSize: 30 * root.k
                        font.bold: true
                    }
                }
                Item { Layout.fillWidth: true }
                Rectangle {
                    id: syncChip
                    radius: height / 2
                    implicitHeight: 40 * root.k
                    implicitWidth: chipRow.implicitWidth + 32
                    color: root.statusAlert ? "#3A2426" : "#1E2A24"
                    border.color: root.statusAlert ? "#7A3F3C" : "#2F4A3B"
                    Row {
                        id: chipRow
                        anchors.centerIn: parent
                        spacing: 10
                        Rectangle {
                            width: 10; height: 10; radius: 5
                            anchors.verticalCenter: parent.verticalCenter
                            color: root.statusAlert ? "#F49797" : root.statusBusy ? "#F2D38A" : "#80D5A1"
                            SequentialAnimation on opacity {
                                running: root.statusBusy
                                loops: Animation.Infinite
                                NumberAnimation { to: 0.3; duration: 600 }
                                NumberAnimation { to: 1.0; duration: 600 }
                                onStopped: parent.opacity = 1
                            }
                        }
                        Text {
                            text: root.statusAlert ? "확인 필요" : root.statusBusy ? "작업 중" : "자료 정상"
                            color: root.statusAlert ? "#F4A6A0" : "#CFE3D8"
                            font.family: root.fontFamily
                            font.pixelSize: 15 * root.k
                            font.bold: true
                            anchors.verticalCenter: parent.verticalCenter
                        }
                        Text {
                            text: root.dateText
                            color: "#8E9AA3"
                            font.family: root.fontFamily
                            font.pixelSize: 15 * root.k
                            anchors.verticalCenter: parent.verticalCenter
                        }
                    }
                }
            }

            // ---------- 업무 카드 4개 ----------
            GridLayout {
                Layout.fillWidth: true
                columns: root.narrow ? 2 : 4
                columnSpacing: root.gap
                rowSpacing: root.gap
                Repeater {
                    model: root.cards
                    delegate: KpiCard {
                        Layout.fillWidth: true
                        Layout.preferredWidth: 10
                        Layout.preferredHeight: Math.max(200 * root.k, Math.min(236 * root.k, root.height * 0.25))
                        data_: modelData
                        scale_: root.k
                        fontFamily: root.fontFamily
                        onClicked: namufarm.activate(modelData.key)
                    }
                }
            }

            // ---------- 금액 2칸 ----------
            RowLayout {
                Layout.fillWidth: true
                spacing: root.gap
                Repeater {
                    model: root.amounts
                    delegate: AmountCard {
                        Layout.fillWidth: true
                        Layout.preferredWidth: 10
                        Layout.preferredHeight: Math.max(104 * root.k, Math.min(128 * root.k, root.height * 0.125))
                        data_: modelData
                        scale_: root.k
                        fontFamily: root.fontFamily
                        onClicked: namufarm.activate(modelData.key)
                    }
                }
            }

            // ---------- 바로가기 ----------
            RowLayout {
                Layout.fillWidth: true
                spacing: root.gap
                ActionButton {
                    Layout.fillWidth: true
                    Layout.preferredWidth: 10
                    Layout.preferredHeight: Math.max(84 * root.k, Math.min(100 * root.k, root.height * 0.1))
                    primary: true
                    enabled: root.manualEnabled
                    title: "+  직접 견적 작성"
                    caption: "고객 정보와 묘목을 직접 입력해 견적을 만듭니다"
                    scale_: root.k
                    fontFamily: root.fontFamily
                    onClicked: namufarm.manualQuote()
                }
                ActionButton {
                    Layout.fillWidth: true
                    Layout.preferredWidth: 10
                    Layout.preferredHeight: Math.max(84 * root.k, Math.min(100 * root.k, root.height * 0.1))
                    enabled: root.shippingEnabled
                    title: "송장 관리"
                    caption: "배송 준비가 끝난 주문의 송장번호를 등록합니다"
                    scale_: root.k
                    fontFamily: root.fontFamily
                    onClicked: namufarm.shipping()
                }
            }

            // ---------- 자료 상태 ----------
            Rectangle {
                Layout.fillWidth: true
                implicitHeight: statusColumn.implicitHeight + 28
                radius: 14
                color: "#1A1D21"
                border.color: root.statusAlert ? "#6B3A38" : "#2A3037"
                RowLayout {
                    id: statusColumn
                    anchors.fill: parent
                    anchors.margins: 14
                    anchors.leftMargin: 18
                    spacing: 14
                    Rectangle {
                        Layout.alignment: Qt.AlignTop
                        Layout.topMargin: 6
                        width: 8; height: 8; radius: 4
                        color: root.statusAlert ? "#F49797" : "#80D5A1"
                    }
                    Text {
                        Layout.fillWidth: true
                        text: root.statusText
                        wrapMode: Text.WordWrap
                        lineHeight: 1.35
                        color: root.statusAlert ? "#F4A6A0" : "#9AA6AF"
                        font.family: root.fontFamily
                        font.pixelSize: 15 * root.k
                    }
                }
            }
        }
    }

    // ===================== 구성 요소 =====================

    // 부드러운 그림자: 투명도가 다른 둥근 사각형 3겹 (추가 모듈 없이 동작)
    component SoftShadow: Item {
        property real radius: 16
        property real lift: 0
        Repeater {
            model: 3
            Rectangle {
                anchors.fill: parent
                anchors.margins: -(index * 3)
                anchors.topMargin: -(index * 3) + 4 + parent.lift
                anchors.bottomMargin: -(index * 3) - 6 - parent.lift * 2
                radius: parent.radius + index * 3
                color: "#000000"
                opacity: 0.16 - index * 0.045
            }
        }
    }

    component KpiCard: Item {
        id: card
        property var data_: ({})
        property real scale_: 1
        property string fontFamily: ""
        signal clicked()
        readonly property color accent: data_.accent || "#80D5A1"
        readonly property bool hot: area.containsMouse
        transform: Translate { y: card.hot ? -3 : 0; Behavior on y { NumberAnimation { duration: 140; easing.type: Easing.OutCubic } } }
        scale: area.pressed ? 0.985 : 1
        Behavior on scale { NumberAnimation { duration: 90 } }

        SoftShadow { anchors.fill: face; radius: face.radius; lift: card.hot ? 3 : 0 }
        Rectangle {
            id: face
            anchors.fill: parent
            radius: 18
            gradient: Gradient {
                GradientStop { position: 0; color: card.hot ? "#2A3037" : "#23282E" }
                GradientStop { position: 1; color: "#1B1F23" }
            }
            border.width: 1
            border.color: card.hot ? Qt.rgba(card.accent.r, card.accent.g, card.accent.b, 0.75) : "#323942"
            Behavior on border.color { ColorAnimation { duration: 140 } }
            clip: true

            // 위쪽 업무색 빛
            Rectangle {
                anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top
                height: 90
                radius: face.radius
                gradient: Gradient {
                    GradientStop { position: 0; color: Qt.rgba(card.accent.r, card.accent.g, card.accent.b, card.hot ? 0.20 : 0.12) }
                    GradientStop { position: 1; color: "transparent" }
                }
            }
            Rectangle {
                anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top
                anchors.leftMargin: 22; anchors.rightMargin: 22
                height: 3; radius: 2
                color: card.accent
                opacity: 0.9
            }

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 22
                anchors.topMargin: 24
                spacing: 6
                RowLayout {
                    spacing: 10
                    Rectangle {
                        width: 34 * card.scale_; height: 34 * card.scale_; radius: 10
                        color: Qt.rgba(card.accent.r, card.accent.g, card.accent.b, 0.16)
                        border.color: Qt.rgba(card.accent.r, card.accent.g, card.accent.b, 0.35)
                        Text {
                            anchors.centerIn: parent
                            text: card.data_.glyph || ""
                            color: card.accent
                            font.family: card.fontFamily
                            font.pixelSize: 16 * card.scale_
                            font.bold: true
                        }
                    }
                    Text {
                        text: card.data_.title || ""
                        color: "#D3DADF"
                        font.family: card.fontFamily
                        font.pixelSize: 19 * card.scale_
                        font.bold: true
                    }
                }
                Item { Layout.fillHeight: true }
                Row {
                    spacing: 6
                    Text {
                        id: kpiNumber
                        text: card.data_.number || "—"
                        color: card.accent
                        font.family: card.fontFamily
                        font.pixelSize: 56 * card.scale_
                        font.bold: true
                    }
                    Text {
                        text: card.data_.unit || ""
                        anchors.baseline: kpiNumber.baseline
                        color: "#8E9AA3"
                        font.family: card.fontFamily
                        font.pixelSize: 19 * card.scale_
                        font.bold: true
                    }
                }
                Text {
                    text: (card.data_.hint || "목록 열기") + "  →"
                    color: card.hot ? card.accent : "#6F7B84"
                    font.family: card.fontFamily
                    font.pixelSize: 14 * card.scale_
                    Behavior on color { ColorAnimation { duration: 140 } }
                }
            }
        }
        MouseArea {
            id: area
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: card.clicked()
        }
    }

    component AmountCard: Item {
        id: amount
        property var data_: ({})
        property real scale_: 1
        property string fontFamily: ""
        signal clicked()
        readonly property bool hot: area.containsMouse
        scale: area.pressed ? 0.99 : 1
        Behavior on scale { NumberAnimation { duration: 90 } }

        SoftShadow { anchors.fill: face; radius: face.radius; lift: amount.hot ? 2 : 0 }
        Rectangle {
            id: face
            anchors.fill: parent
            radius: 16
            gradient: Gradient {
                orientation: Gradient.Horizontal
                GradientStop { position: 0; color: amount.hot ? "#223329" : "#1D2A23" }
                GradientStop { position: 1; color: "#1B1F23" }
            }
            border.width: 1
            border.color: amount.hot ? "#5E9C78" : "#2F4538"
            Behavior on border.color { ColorAnimation { duration: 140 } }
            Rectangle {
                anchors.left: parent.left; anchors.top: parent.top; anchors.bottom: parent.bottom
                anchors.topMargin: 18; anchors.bottomMargin: 18; anchors.leftMargin: 0
                width: 4; radius: 2
                color: "#80D5A1"
            }
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 26
                anchors.rightMargin: 26
                ColumnLayout {
                    spacing: 4
                    Text {
                        text: amount.data_.title || ""
                        color: "#D3DADF"
                        font.family: amount.fontFamily
                        font.pixelSize: 19 * amount.scale_
                        font.bold: true
                    }
                    Text {
                        text: amount.data_.caption || ""
                        color: "#6F7B84"
                        font.family: amount.fontFamily
                        font.pixelSize: 13 * amount.scale_
                    }
                }
                Item { Layout.fillWidth: true }
                Row {
                    spacing: 4
                    Text {
                        id: amountNumber
                        text: amount.data_.number || "—"
                        color: "#F2F4F3"
                        font.family: amount.fontFamily
                        font.pixelSize: 34 * amount.scale_
                        font.bold: true
                    }
                    Text {
                        text: amount.data_.unit || ""
                        anchors.baseline: amountNumber.baseline
                        color: "#9DDFB4"
                        font.family: amount.fontFamily
                        font.pixelSize: 18 * amount.scale_
                        font.bold: true
                    }
                }
            }
        }
        MouseArea {
            id: area
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: amount.clicked()
        }
    }

    component ActionButton: Item {
        id: action
        property bool primary: false
        property string title: ""
        property string caption: ""
        property real scale_: 1
        property string fontFamily: ""
        signal clicked()
        readonly property bool hot: area.containsMouse && enabled
        opacity: enabled ? 1 : 0.45
        scale: area.pressed && enabled ? 0.985 : 1
        Behavior on scale { NumberAnimation { duration: 90 } }

        SoftShadow { anchors.fill: face; radius: face.radius; lift: action.hot ? 2 : 0; visible: action.enabled }
        Rectangle {
            id: face
            anchors.fill: parent
            radius: 16
            gradient: Gradient {
                GradientStop { position: 0; color: action.primary ? (action.hot ? "#3FA573" : "#369664") : (action.hot ? "#30373F" : "#282E35") }
                GradientStop { position: 1; color: action.primary ? (action.hot ? "#2B7A52" : "#246A47") : "#1F2328" }
            }
            border.width: 1
            border.color: action.primary ? "#4FB583" : (action.hot ? "#80D5A1" : "#3A424B")
            // 윗면 빛 반사선
            Rectangle {
                anchors.top: parent.top; anchors.left: parent.left; anchors.right: parent.right
                anchors.topMargin: 1; anchors.leftMargin: 14; anchors.rightMargin: 14
                height: 1
                color: action.primary ? "#7FD3A8" : "#4A545E"
                opacity: 0.7
            }
            ColumnLayout {
                anchors.centerIn: parent
                spacing: 4
                Text {
                    Layout.alignment: Qt.AlignHCenter
                    text: action.title
                    color: action.primary ? "#FFFFFF" : "#E8EBED"
                    font.family: action.fontFamily
                    font.pixelSize: 20 * action.scale_
                    font.bold: true
                }
                Text {
                    Layout.alignment: Qt.AlignHCenter
                    text: action.caption
                    color: action.primary ? "#D6F0E0" : "#8E9AA3"
                    font.family: action.fontFamily
                    font.pixelSize: 13 * action.scale_
                }
            }
        }
        MouseArea {
            id: area
            anchors.fill: parent
            hoverEnabled: true
            enabled: action.enabled
            cursorShape: action.enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
            onClicked: action.clicked()
        }
    }
}
