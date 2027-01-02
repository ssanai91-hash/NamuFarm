// 나무팜 V2 견적요청 (QML 시범 화면 2단계)
// 표시 전용: 목록·선택·버튼 상태는 Python의 기존 목록이 기준이고, 여기서는 기존 동작을 호출만 한다.
// 고객이 입력한 글자는 모두 PlainText로 그려 서식·링크로 해석하지 않는다.
import QtQuick
import QtQuick.Layouts

Rectangle {
    id: root
    color: "#15171A"

    // ---- Python에서 채우는 값 ----
    property var rows: []               // [{id,name,initial,receipt,time,phone,region,items,more,total,formal,draft}]
    property string selectedId: ""
    property var detail: null           // 선택한 요청의 상세, 없으면 null
    property string emptyTitle: ""
    property string emptyHint: ""
    property bool openEnabled: false
    property bool deleteEnabled: false
    property bool busy: false
    property bool large: false

    readonly property real k: large ? 1.12 : 1.0
    readonly property string fontFamily: "Malgun Gothic"
    readonly property color blue: "#81B6FF"
    readonly property color ink: "#F2F4F3"
    readonly property color soft: "#B4BEC6"
    readonly property int detailWidth: Math.round(Math.max(350 * k, Math.min(460 * k, width * 0.3)))

    // 열 폭: 좁아지면 묘목 열이 먼저 줄고 고객명 열은 지킨다.
    readonly property int listWidth: listCard.width - 36
    readonly property bool tight: listWidth < 760 * k
    readonly property int phoneCol: Math.round((tight ? 138 : 176) * k)
    readonly property int trashCol: Math.round(54 * k)
    readonly property int timeCol: Math.round((tight ? 96 : 200) * k) + trashCol
    readonly property int nameCol: Math.round(Math.max((tight ? 190 : 250) * k, listWidth * 0.29))

    function rowIndex(id) {
        for (var i = 0; i < rows.length; i++) if (rows[i].id === id) return i;
        return -1;
    }
    function move(step) {
        if (!rows.length) return;
        var now = rowIndex(selectedId);
        var next = now < 0 ? 0 : Math.max(0, Math.min(rows.length - 1, now + step));
        namufarm.select(rows[next].id);
        list.positionViewAtIndex(next, ListView.Contain);
    }
    // 모델을 통째로 바꾸지 않고 줄 수만 맞춘다. 내용은 rows[index]로 제자리 갱신되어 보던 위치가 유지된다.
    // (스크롤 중 모델 교체는 Qt에서 강제 종료를 일으켰으므로 되돌리지 말 것)
    readonly property var blankRow: ({id: "", name: "", initial: "", receipt: "", time: "", phone: "", region: "",
                                      items: "", total: "", formal: false, draft: false})
    ListModel { id: slots }
    onRowsChanged: {
        if (slots.count > rows.length) slots.remove(rows.length, slots.count - rows.length);
        while (slots.count < rows.length) slots.append({slot: 0});
    }

    RowLayout {
        anchors.fill: parent
        anchors.margins: 6
        anchors.topMargin: 10
        spacing: 18

        // ==================== 왼쪽: 요청 목록 ====================
        Rectangle {
            id: listCard
            Layout.fillWidth: true
            Layout.fillHeight: true
            radius: 18
            color: "#1A1D21"
            border.color: "#2C333B"

            // 열 제목
            Item {
                id: head
                x: 18; y: 6
                width: root.listWidth
                height: 46 * root.k
                Row {
                    anchors.fill: parent
                    anchors.leftMargin: 18
                    Repeater {
                        model: [["고객 · 접수번호", root.nameCol], ["연락처 · 지역", root.phoneCol],
                                ["희망 묘목", 0]]
                        Label_ {
                            required property var modelData
                            width: modelData[1] || implicitWidth
                            height: parent.height
                            verticalAlignment: Text.AlignVCenter
                            text: modelData[0]
                            color: "#9FB9DB"
                            size: 15
                            font.bold: true
                        }
                    }
                }
                Label_ {
                    anchors.right: parent.right
                    anchors.rightMargin: 16 + root.trashCol
                    height: parent.height
                    verticalAlignment: Text.AlignVCenter
                    text: "접수"
                    color: "#9FB9DB"
                    size: 15
                    font.bold: true
                }
            }
            Rectangle { x: 18; anchors.top: head.bottom; width: root.listWidth; height: 1; color: "#2C333B" }

            ListView {
                id: list
                objectName: "requestList"
                anchors.top: head.bottom
                anchors.topMargin: 10
                anchors.bottom: parent.bottom
                anchors.bottomMargin: 14
                x: 18
                width: root.listWidth
                spacing: 10
                clip: true
                focus: true
                boundsBehavior: Flickable.StopAtBounds
                cacheBuffer: 400
                model: slots
                Keys.onUpPressed: root.move(-1)
                Keys.onDownPressed: root.move(1)
                Keys.onReturnPressed: if (root.selectedId) namufarm.open(root.selectedId)
                Keys.onEnterPressed: if (root.selectedId) namufarm.open(root.selectedId)

                delegate: Item {
                    id: row
                    required property int index
                    readonly property var modelData: root.rows[index] || root.blankRow
                    width: list.width
                    height: 86 * root.k
                    readonly property bool chosen: modelData.id === root.selectedId
                    readonly property bool hot: area.containsMouse

                    Rectangle {
                        anchors.fill: parent
                        radius: 14
                        gradient: Gradient {
                            orientation: Gradient.Horizontal
                            GradientStop { position: 0; color: row.chosen ? "#2B4567" : row.hot ? "#2A3037" : "#22272C" }
                            GradientStop { position: 1; color: row.chosen ? "#21303F" : row.hot ? "#242A30" : "#1E2226" }
                        }
                        border.width: 1
                        border.color: row.chosen ? root.blue : row.hot ? "#4B6486" : "#2F363E"
                    }
                    Rectangle {
                        visible: row.chosen
                        x: 1; anchors.verticalCenter: parent.verticalCenter
                        width: 4; height: parent.height - 30; radius: 2
                        color: root.blue
                    }

                    // 고객 · 접수번호
                    Item {
                        id: nameCell
                        x: 18
                        width: root.nameCol - 14
                        height: parent.height
                        Avatar {
                            id: avatar
                            visible: !root.tight
                            anchors.verticalCenter: parent.verticalCenter
                            side: 46 * root.k
                            letter: row.modelData.initial
                            chosen: row.chosen
                        }
                        Column {
                            anchors.left: avatar.visible ? avatar.right : parent.left
                            anchors.leftMargin: avatar.visible ? 14 : 0
                            anchors.right: parent.right
                            anchors.verticalCenter: parent.verticalCenter
                            spacing: 5
                            Label_ { width: parent.width; text: row.modelData.name; size: 19; font.bold: true; color: root.ink }
                            Label_ { width: parent.width; text: row.modelData.receipt; size: root.tight ? 14 : 15; color: row.chosen ? "#C4DAF7" : root.soft }
                        }
                    }
                    // 연락처 · 지역
                    Column {
                        x: 18 + root.nameCol
                        width: root.phoneCol - 12
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 5
                        Label_ { width: parent.width; text: row.modelData.phone; size: root.tight ? 16 : 18; font.bold: true; color: "#DCE6F2" }
                        Label_ { width: parent.width; text: row.modelData.region; size: 15; color: row.chosen ? "#C4DAF7" : root.soft }
                    }
                    // 희망 묘목
                    Column {
                        x: 18 + root.nameCol + root.phoneCol
                        width: Math.max(0, list.width - x - root.timeCol - 18)
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 5
                        Label_ { width: parent.width; text: row.modelData.items; size: 17; font.bold: true; color: "#BDE6CB" }
                        Label_ { width: parent.width; text: row.modelData.total; size: 15; color: row.chosen ? "#C4DAF7" : root.soft }
                    }
                    // 접수 시각 · 표시
                    Column {
                        anchors.right: parent.right
                        anchors.rightMargin: 16 + root.trashCol
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 7
                        Label_ { anchors.right: parent.right; text: row.modelData.time; size: 16; font.bold: true; color: "#DCE2E7" }
                        Row {
                            anchors.right: parent.right
                            spacing: 6
                            Chip { visible: row.modelData.draft; text: "작성 중"; fore: "#F5D08A"; back: "#3B2D1C" }
                            Chip { visible: row.modelData.formal && !(root.tight && row.modelData.draft); text: root.tight ? "견적서" : "공식견적서"; fore: "#B5D3FC"; back: "#28405F" }
                        }
                    }
                    MouseArea {
                        id: area
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: { list.forceActiveFocus(); namufarm.select(row.modelData.id) }
                        onDoubleClicked: namufarm.open(row.modelData.id)
                    }
                    TrashBtn {
                        anchors.right: parent.right; anchors.rightMargin: 14
                        anchors.verticalCenter: parent.verticalCenter
                        enabled: root.deleteEnabled
                        onClicked: namufarm.remove(row.modelData.id)
                    }
                }
            }
            ScrollHandle { flick: list; anchors.right: parent.right; anchors.rightMargin: 5; anchors.top: list.top; anchors.bottom: list.bottom }

            // 빈 목록
            Column {
                visible: root.rows.length === 0
                anchors.centerIn: parent
                width: parent.width - 60
                spacing: 12
                Rectangle {
                    anchors.horizontalCenter: parent.horizontalCenter
                    width: 76; height: 76; radius: 38
                    color: "#22303F"; border.color: "#35506F"
                    Label_ { anchors.centerIn: parent; text: "견"; size: 30; font.bold: true; color: root.blue }
                }
                Label_ { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: root.emptyTitle; size: 20; font.bold: true; color: root.ink; wrapMode: Text.WordWrap }
                Label_ { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: root.emptyHint; size: 16; color: root.soft; wrapMode: Text.WordWrap }
            }
        }

        // ==================== 오른쪽: 선택한 요청 ====================
        Item {
            objectName: "detailPane"
            Layout.preferredWidth: root.detailWidth
            Layout.minimumWidth: root.detailWidth
            Layout.maximumWidth: root.detailWidth
            Layout.fillHeight: true

            Rectangle {
                anchors.fill: parent
                radius: 18
                color: "#1A1D21"
                border.color: root.detail ? "#3C5573" : "#2C333B"
            }

            // 선택 전
            Column {
                visible: !root.detail
                anchors.centerIn: parent
                width: parent.width - 48
                spacing: 10
                Label_ { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: "요청을 선택해주세요"; size: 20; font.bold: true; color: root.ink }
                Label_ { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: "고객 정보와 주문 묘목이 여기에 표시됩니다"; size: 16; color: root.soft; wrapMode: Text.WordWrap }
            }

            Flickable {
                id: detailFlick
                visible: !!root.detail
                anchors.fill: parent
                anchors.margins: 16
                anchors.bottomMargin: footer.height + 26
                contentHeight: detailColumn.height
                clip: true
                boundsBehavior: Flickable.StopAtBounds

                Column {
                    id: detailColumn
                    width: detailFlick.contentHeight > detailFlick.height + 1 ? detailFlick.width - 6 : detailFlick.width
                    spacing: 10

                    // 고객 머리 카드
                    Rectangle {
                        width: parent.width
                        height: hero.height + 26
                        radius: 16
                        gradient: Gradient {
                            GradientStop { position: 0; color: "#2C476A" }
                            GradientStop { position: 1; color: "#1F2C3B" }
                        }
                        border.color: "#4B6F9C"
                        Column {
                            id: hero
                            x: 18; y: 13
                            width: parent.width - 36
                            spacing: 10
                            Item {
                                width: parent.width
                                height: Math.max(heroAvatar.height, heroText.height)
                                Avatar { id: heroAvatar; side: 54 * root.k; letter: root.detail ? root.detail.initial : ""; chosen: true }
                                Column {
                                    id: heroText
                                    anchors.left: heroAvatar.right
                                    anchors.leftMargin: 14
                                    anchors.right: parent.right
                                    anchors.verticalCenter: heroAvatar.verticalCenter
                                    spacing: 6
                                    Label_ { width: parent.width; text: root.detail ? root.detail.name : ""; size: 24; font.bold: true; color: "#FFFFFF"; wrapMode: Text.Wrap; maximumLineCount: 2 }
                                    Row {
                                        spacing: 6
                                        Chip { text: "신규 요청"; fore: "#D5E6FF"; back: "#3A5F90" }
                                        Chip { visible: !!root.detail && root.detail.draft; text: "작성 중"; fore: "#F5D08A"; back: "#4A3820" }
                                    }
                                }
                            }
                            Label_ { width: parent.width; text: root.detail ? root.detail.reference : ""; size: 15; color: "#C4D6EC"; wrapMode: Text.Wrap }
                            Rectangle { width: parent.width; height: 1; color: "#4B6F9C"; opacity: 0.6 }
                            Item {
                                width: parent.width
                                height: 42 * root.k
                                Picked {
                                    anchors.left: parent.left
                                    anchors.right: copy.left
                                    anchors.rightMargin: 8
                                    anchors.verticalCenter: parent.verticalCenter
                                    text: root.detail ? (root.detail.phone || "연락처 없음") : ""
                                    font.pixelSize: (root.detailWidth < 400 * root.k ? 21 : 25) * root.k
                                    font.bold: true
                                    color: "#FFFFFF"
                                }
                                PushButton_ {
                                    id: copy
                                    anchors.right: parent.right
                                    width: 84 * root.k; height: parent.height
                                    property bool done: false
                                    enabled: !!root.detail && root.detail.phone !== ""
                                    text: done ? "복사됨" : "복사"
                                    size: 16
                                    onClicked: { namufarm.copyPhone(); done = true; copyTimer.restart() }
                                    Timer { id: copyTimer; interval: 1500; onTriggered: copy.done = false }
                                }
                            }
                        }
                    }

                    // 주문자 정보
                    Section {
                        title: "주문자 정보"
                        tone: "#A5C9FA"
                        Repeater {
                            model: root.detail ? root.detail.info : []
                            Item {
                                required property var modelData
                                width: parent.width
                                height: Math.max(26 * root.k, value.height + 2)
                                Label_ { id: caption; width: 92 * root.k; anchors.top: parent.top; anchors.topMargin: 2; text: modelData[0]; size: 15; color: root.soft }
                                Picked {
                                    id: value
                                    anchors.left: caption.right; anchors.right: parent.right
                                    anchors.top: parent.top
                                    text: modelData[1]
                                    wrapMode: TextEdit.Wrap
                                    font.pixelSize: 17 * root.k
                                    font.bold: true
                                    color: modelData[2] ? "#B5D3FC" : root.ink
                                }
                            }
                        }
                    }

                    // 주문 묘목
                    Section {
                        title: "주문 묘목"
                        side: root.detail ? root.detail.kinds : ""
                        tone: "#9DDFB4"
                        Repeater {
                            model: root.detail ? root.detail.items : []
                            Rectangle {
                                required property var modelData
                                required property int index
                                width: parent.width
                                height: itemText.height + 14
                                radius: 10
                                color: "#20262A"
                                Rectangle {
                                    id: no
                                    x: 10; anchors.verticalCenter: parent.verticalCenter
                                    width: 28 * root.k; height: width; radius: width / 2
                                    color: "#274534"
                                    Label_ { anchors.centerIn: parent; text: index + 1; size: 14; font.bold: true; color: "#BDE6CB" }
                                }
                                Column {
                                    id: itemText
                                    anchors.left: no.right; anchors.leftMargin: 12
                                    anchors.right: qty.left; anchors.rightMargin: 10
                                    anchors.verticalCenter: parent.verticalCenter
                                    spacing: 3
                                    Label_ { width: parent.width; text: modelData.species; size: 18; font.bold: true; color: root.ink; wrapMode: Text.Wrap }
                                    Label_ { width: parent.width; text: modelData.spec; size: 15; color: root.soft; wrapMode: Text.Wrap }
                                }
                                Label_ { id: qty; anchors.right: parent.right; anchors.rightMargin: 12; anchors.verticalCenter: parent.verticalCenter; text: modelData.quantity; size: 19; font.bold: true; color: "#FFFFFF" }
                            }
                        }
                        Item {
                            width: parent.width
                            height: 28 * root.k
                            Label_ { anchors.left: parent.left; anchors.leftMargin: 4; anchors.verticalCenter: parent.verticalCenter; text: "합계"; size: 16; color: "#BDE6CB" }
                            Label_ { anchors.right: parent.right; anchors.rightMargin: 12; anchors.verticalCenter: parent.verticalCenter; text: root.detail ? root.detail.total : ""; size: 20; font.bold: true; color: "#9DDFB4" }
                        }
                    }

                    // 고객 요청사항
                    Section {
                        title: "고객 요청사항"
                        tone: "#F1CD8D"
                        Picked {
                            width: parent.width
                            text: root.detail ? (root.detail.message || "남긴 요청사항이 없습니다") : ""
                            wrapMode: TextEdit.Wrap
                            font.pixelSize: 17 * root.k
                            color: root.detail && root.detail.message ? "#F6E7C8" : root.soft
                        }
                    }
                }
            }
            ScrollHandle { flick: detailFlick; visible: detailFlick.visible && flick.contentHeight > flick.height + 1; anchors.right: parent.right; anchors.rightMargin: 5; anchors.top: detailFlick.top; anchors.bottom: detailFlick.bottom }

            // 아래 고정 버튼
            Column {
                id: footer
                visible: !!root.detail
                anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom
                anchors.margins: 16
                spacing: 6
                PushButton_ {
                    width: parent.width
                    height: 62 * root.k
                    primary: true
                    enabled: root.openEnabled
                    text: root.detail && root.detail.draft ? "이어서 작성  →" : "견적 작성하기  →"
                    size: 21
                    onClicked: namufarm.open(root.selectedId)
                }
            }
        }
    }
    // 다른 요청을 고르면 상세를 맨 위부터 보여 준다.
    onSelectedIdChanged: detailFlick.contentY = 0

    // ===================== 구성 요소 =====================
    component Label_: Text {
        property real size: 16
        textFormat: Text.PlainText
        elide: wrapMode === Text.NoWrap ? Text.ElideRight : Text.ElideNone
        font.family: root.fontFamily
        font.pixelSize: size * root.k
    }

    // 마우스로 긁어 복사할 수 있는 글자
    component Picked: TextEdit {
        textFormat: TextEdit.PlainText
        readOnly: true
        selectByMouse: true
        selectionColor: "#4B7FC4"
        font.family: root.fontFamily
    }

    component Avatar: Rectangle {
        property real side: 46
        property string letter: ""
        property bool chosen: false
        width: side; height: side; radius: side * 0.32
        gradient: Gradient {
            GradientStop { position: 0; color: chosen ? "#5C93DD" : "#36506F" }
            GradientStop { position: 1; color: chosen ? "#3B69A8" : "#28394D" }
        }
        border.color: chosen ? "#9CC4FA" : "#4B6486"
        Label_ { anchors.centerIn: parent; text: letter; font.pixelSize: side * 0.42; font.bold: true; color: chosen ? "#FFFFFF" : "#C4DAF7" }
    }

    component Chip: Rectangle {
        property alias text: chipText.text
        property color fore: "#FFFFFF"
        property color back: "#333333"
        width: chipText.implicitWidth + 18
        height: chipText.implicitHeight + 8
        radius: height / 2
        color: back
        Label_ { id: chipText; anchors.centerIn: parent; size: 14; font.bold: true; color: parent.fore }
    }

    component Section: Rectangle {
        id: section
        property string title: ""
        property string side: ""
        property color tone: "#FFFFFF"
        default property alias content: inner.data
        width: parent ? parent.width : 0
        height: box.height + 22
        radius: 14
        color: "#1E2226"
        border.color: Qt.rgba(tone.r, tone.g, tone.b, 0.34)
        Column {
            id: box
            x: 15; y: 11
            width: parent.width - 30
            spacing: 7
            Item {
                width: parent.width
                height: titleText.height
                Rectangle { anchors.verticalCenter: parent.verticalCenter; width: 4; height: titleText.height - 6; radius: 2; color: section.tone }
                Label_ { id: titleText; x: 12; text: section.title; size: 17; font.bold: true; color: section.tone }
                Label_ { anchors.right: parent.right; anchors.rightMargin: 4; anchors.verticalCenter: parent.verticalCenter; text: section.side; size: 15; font.bold: true; color: section.tone }
            }
            Column { id: inner; width: parent.width; spacing: 6 }
        }
    }

    component PushButton_: Item {
        id: push
        property string text: ""
        property bool primary: false
        property real size: 16
        signal clicked()
        readonly property bool hot: pushArea.containsMouse && enabled
        opacity: enabled ? 1 : 0.45
        scale: pushArea.pressed ? 0.985 : 1
        Behavior on scale { NumberAnimation { duration: 90 } }
        Rectangle {
            anchors.fill: parent
            radius: 13
            gradient: Gradient {
                GradientStop { position: 0; color: push.primary ? (push.hot ? "#3FA573" : "#369664") : (push.hot ? "#4A74A8" : "#3B6090") }
                GradientStop { position: 1; color: push.primary ? (push.hot ? "#2B7A52" : "#246A47") : (push.hot ? "#36587F" : "#2C496E") }
            }
            border.color: push.primary ? "#4FB583" : "#7FA9DD"
            Label_ { anchors.centerIn: parent; text: push.text; size: push.size; font.bold: true; color: "#FFFFFF" }
        }
        MouseArea { id: pushArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: push.clicked() }
    }

    // 줄 오른쪽 끝의 휴지통. 누르면 그 줄을 고른 뒤 기존 삭제 확인창을 연다.
    component TrashBtn: Rectangle {
        id: trash
        signal clicked()
        readonly property bool hot: trashArea.containsMouse && enabled
        width: 42 * root.k; height: width; radius: 11
        opacity: enabled ? 1 : 0.35
        color: trashArea.pressed ? "#6B3532" : hot ? "#4E2C2D" : "#262B30"
        border.color: hot ? "#D98079" : "#434C55"
        Canvas {
            id: trashArt
            anchors.centerIn: parent
            width: 22 * root.k; height: width
            property color ink: trash.hot ? "#FFC9C4" : "#D9918B"
            onInkChanged: requestPaint()
            onWidthChanged: requestPaint()
            onPaint: {
                var c = getContext("2d"); c.reset(); c.scale(width / 24, width / 24);
                c.strokeStyle = ink; c.lineWidth = 2; c.lineCap = "round"; c.lineJoin = "round";
                c.beginPath(); c.moveTo(3, 6); c.lineTo(21, 6);
                c.moveTo(9, 6); c.lineTo(9, 3); c.lineTo(15, 3); c.lineTo(15, 6);
                c.moveTo(6, 6); c.lineTo(7, 21); c.lineTo(17, 21); c.lineTo(18, 6);
                c.moveTo(10, 10); c.lineTo(10, 17); c.moveTo(14, 10); c.lineTo(14, 17); c.stroke();
            }
        }
        MouseArea { id: trashArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: trash.clicked() }
    }

    // 잡아서 끌 수 있는 스크롤 막대
    component ScrollHandle: Item {
        property Flickable flick
        width: 10
        visible: flick.contentHeight > flick.height + 1
        Rectangle {
            id: grip
            readonly property real room: parent.height - height
            readonly property real span: Math.max(1, parent.flick.contentHeight - parent.flick.height)
            x: 2; width: 6; radius: 3
            height: Math.max(40, parent.height * parent.flick.height / Math.max(1, parent.flick.contentHeight))
            y: Math.max(0, Math.min(room, (parent.flick.contentY - parent.flick.originY) / span * room))
            color: gripArea.containsMouse || gripArea.pressed ? "#8EA3B8" : "#55616D"
        }
        MouseArea {
            id: gripArea
            anchors.fill: parent
            hoverEnabled: true
            function jump(y) {
                var ratio = Math.max(0, Math.min(1, (y - grip.height / 2) / Math.max(1, grip.room)));
                parent.flick.contentY = parent.flick.originY + ratio * grip.span;
            }
            onPressed: (mouse) => jump(mouse.y)
            onPositionChanged: (mouse) => { if (pressed) jump(mouse.y) }
        }
    }
}
