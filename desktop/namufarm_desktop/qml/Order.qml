// 나무팜 V2 고객 · 배송정보 수정 (QML 시범 화면 6단계)
// 값의 기준은 뒤에 숨겨 둔 기존 입력칸이다. 저장·송장 준비·구매취소·복원과 입력 확인은 기존 버튼과 함수가 처리한다.
import QtQuick

Rectangle {
    id: root
    color: "#15171A"

    // ---- Python에서 채우는 값 ----
    property var head: ({name: "", initial: "", reference: "", status: "", tone: "#9DDFB4", state: ""})
    property var values: ({})       // {customerName:"", ...}
    property var limits: ({})       // 입력 최대 길이
    property var locks: ({})        // 잠긴 칸
    property var info: []           // [[제목, 값]]
    property var items: []          // [{name,spec,quantity,price,amount}]
    property string itemCount: ""
    property string total: ""
    property string shipText: ""
    property string request: ""
    property string note: ""
    property var actions: ({})      // {close,cancel,restore,save,prepare}: {text,enabled}
    property bool large: false

    readonly property real k: large ? 1.1 : 1.0
    readonly property string fontFamily: "Malgun Gothic"
    readonly property color accent: "#9DDFB4"
    readonly property color amber: accent
    readonly property color ink: "#F2F4F3"
    readonly property color soft: "#B4BEC6"
    readonly property bool low: height < 800 * k
    readonly property bool tight: width < 1320 * k
    readonly property int rowH: Math.round((low ? 42 : 46) * k)

    function tint(c, a) { return Qt.rgba(c.r, c.g, c.b, a) }
    function settle() { Qt.inputMethod.commit(); root.forceActiveFocus() }
    function act(name) { settle(); namufarm.act(name) }
    function focusField(name) { ({detailAddress: detailBox, trackingNumber: trackBox, receiverName: receiverBox})[name].focusInput() }

    // ==================== 머리띠 ====================
    Rectangle {
        id: header
        width: parent.width; height: (root.low ? 62 : 74) * root.k
        gradient: Gradient {
            GradientStop { position: 0; color: "#1E2126" }
            GradientStop { position: 1; color: "#181A1E" }
        }
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 2; color: "#3F7A58" }
        Rectangle {
            id: chip
            x: 20; anchors.verticalCenter: parent.verticalCenter
            width: chipText.implicitWidth + 32; height: 42 * root.k; radius: 12
            gradient: Gradient {
                GradientStop { position: 0; color: "#369664" }
                GradientStop { position: 1; color: "#246A47" }
            }
            border.color: "#4FB583"
            T { id: chipText; anchors.centerIn: parent; text: "고객 · 배송정보"; size: 17; font.bold: true; color: "#FFFFFF" }
        }
        T { id: headName; anchors.left: chip.right; anchors.leftMargin: 18; anchors.verticalCenter: parent.verticalCenter; width: Math.min(implicitWidth, root.width * 0.28); text: root.head.name; size: 24; font.bold: true; color: root.ink }
        Tag { id: headTag; anchors.left: headName.right; anchors.leftMargin: 14; anchors.verticalCenter: parent.verticalCenter; text: root.head.status; fore: root.head.tone; back: root.tint(fore, 0.18) }
        T { anchors.left: headTag.right; anchors.leftMargin: 14; anchors.right: headRight.left; anchors.rightMargin: 14; anchors.verticalCenter: parent.verticalCenter; text: root.head.reference; size: 15; color: root.soft }
        Row {
            id: headRight
            anchors.right: parent.right; anchors.rightMargin: 18; anchors.verticalCenter: parent.verticalCenter
            spacing: 12
            Btn { width: 128 * root.k; height: 38 * root.k; text: "기존 화면으로"; size: 14; onClicked: root.act("classic") }
            Btn { width: 44 * root.k; height: 44 * root.k; text: "✕"; size: 17; onClicked: root.act("close") }
        }
    }

    // ==================== 왼쪽: 고객 ====================
    Flickable {
        id: rail
        x: 18
        anchors.top: header.bottom; anchors.topMargin: 16
        anchors.bottom: footer.top; anchors.bottomMargin: 14
        width: Math.round((root.tight ? 300 : 380) * root.k)
        contentHeight: Math.max(height, customerCard.height + 14 + 150 * root.k)
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        readonly property int inner: contentHeight > height + 1 ? width - 12 : width
        Rectangle {
            id: customerCard
            width: rail.inner; height: customer.height + 32
            radius: 16
            gradient: Gradient {
                GradientStop { position: 0; color: "#2B3A4E" }
                GradientStop { position: 0.45; color: "#20262E" }
                GradientStop { position: 1; color: "#1D2126" }
            }
            border.color: "#45607F"
            Column {
                id: customer
                x: 16; y: 16; width: parent.width - 32
                spacing: 9
                Row {
                    spacing: 12
                    Avatar { side: 42 * root.k; letter: root.head.initial; tone: "#8DB6F5" }
                    T { anchors.verticalCenter: parent.verticalCenter; text: "고객 정보"; size: 18; font.bold: true; color: "#C4DAF7" }
                }
                Field { title: "고객명"; name: "customerName"; width: parent.width }
                Field {
                    title: "연락처"; name: "customerPhone"; width: parent.width
                    note: root.locks.customerPhone && !root.locks.customerName ? "확정 견적과 연결되어 바꿀 수 없어요" : ""
                    buttonText: copied ? "복사됨" : "복사"
                    property bool copied: false
                    onButton: { root.settle(); namufarm.act("copy"); copied = true; copyTimer.restart() }
                    Timer { id: copyTimer; interval: 1500; onTriggered: parent.copied = false }
                }
                Field { title: "이메일"; name: "customerEmail"; width: parent.width }
                Repeater {
                    model: root.info
                    Item {
                        required property var modelData
                        width: customer.width; height: 24 * root.k
                        T { id: infoTitle; width: 70 * root.k; text: modelData[0]; size: 15; color: root.soft }
                        T { anchors.left: infoTitle.right; anchors.right: parent.right; text: modelData[1]; size: 15; font.bold: true; color: root.ink }
                    }
                }
            }
        }
        NoteCard {
            objectName: "orderNote"
            anchors.top: customerCard.bottom; anchors.topMargin: 14
            width: rail.inner; height: rail.contentHeight - customerCard.height - 14
            title: "배송 메모"; tag: "포장 · 배송 확인용"; tone: "#F1CD8D"; back: "#241F18"
            value: root.note; hint: "포장·배송 시 확인할 내용을 입력하세요"
            onEdited: (v) => namufarm.setNote(v)
        }
    }
    Grip { flick: rail; anchors.right: rail.right; anchors.top: rail.top; anchors.bottom: rail.bottom }

    // ==================== 오른쪽: 배송 + 품목 ====================
    Flickable {
        id: work
        anchors.left: rail.right; anchors.leftMargin: 18
        anchors.right: parent.right; anchors.rightMargin: 18
        anchors.top: rail.top; anchors.bottom: rail.bottom
        contentHeight: Math.max(height, shipCard.height + 14 + 210 * root.k)
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        Rectangle {
            id: shipCard
            width: work.width; height: ship.height + 32
            radius: 16
            color: "#1B2423"; border.color: "#47827C"
            Column {
                id: ship
                x: 18; y: 15; width: parent.width - 36
                spacing: 11
                Item {
                    width: parent.width; height: shipTitle.height
                    Rectangle { anchors.verticalCenter: parent.verticalCenter; width: 4; height: shipTitle.height - 6; radius: 2; color: "#6FD6CC" }
                    T { id: shipTitle; x: 12; text: "배송 정보"; size: 19; font.bold: true; color: "#6FD6CC" }
                }
                Row {
                    width: parent.width; spacing: 14
                    Field { id: receiver; title: "수령인"; name: "receiverName"; width: (parent.width - 14) * 0.5 }
                    Field { title: "우편번호"; name: "zipNo"; width: (parent.width - 14) * 0.5; buttonText: "주소찾기"; buttonTone: "teal"; buttonEnabled: !root.locks.zipNo; onButton: root.act("address") }
                }
                Row {
                    width: parent.width; spacing: 14
                    Field { title: "도로명 주소"; name: "roadAddress"; width: (parent.width - 14) * 0.6 }
                    Field { id: detailField; title: "상세주소"; name: "detailAddress"; hint: "동 · 호수, 농장 이름 등"; width: (parent.width - 14) * 0.4 }
                }
                Row {
                    width: parent.width; spacing: 14
                    Field { id: trackField; title: "송장번호"; name: "trackingNumber"; hint: "로젠 11자리 · 발급 후 입력"; width: (parent.width - 14) * 0.5; buttonText: "숫자판"; buttonEnabled: !root.locks.trackingNumber; onButton: root.act("tracking") }
                }
            }
        }
        readonly property int lowerY: shipCard.height + 14
        Row {
            y: work.lowerY
            width: work.width; height: work.contentHeight - work.lowerY
            spacing: 14
            Rectangle {
                id: itemCard
                width: (parent.width - 14) * 0.62; height: parent.height
                radius: 16
                color: "#1E2125"; border.color: "#4E725C"
                T { id: itemTitle; x: 18; y: 13; text: "판매 품목"; size: 18; font.bold: true; color: root.accent }
                Tag { anchors.left: itemTitle.right; anchors.leftMargin: 10; anchors.verticalCenter: itemTitle.verticalCenter; text: root.itemCount; fore: "#CFF0DA"; back: "#274534" }
                T { anchors.right: parent.right; anchors.rightMargin: 18; anchors.verticalCenter: itemTitle.verticalCenter; text: "판매 후에는 바꿀 수 없어요"; size: 14; color: root.soft; visible: !root.tight }
                Flickable {
                    id: itemFlick
                    objectName: "orderItems"
                    anchors.top: itemTitle.bottom; anchors.topMargin: 10
                    anchors.bottom: totalBar.top
                    x: 1; width: parent.width - 2
                    contentHeight: itemColumn.height
                    clip: true
                    boundsBehavior: Flickable.StopAtBounds
                    Column {
                        id: itemColumn
                        width: parent.width
                        Repeater {
                            model: root.items
                            Rectangle {
                                required property var modelData
                                required property int index
                                width: itemColumn.width; height: root.rowH + 8
                                color: index % 2 ? "#1E2125" : "#22272C"
                                Column {
                                    x: 17; anchors.verticalCenter: parent.verticalCenter
                                    width: parent.width - (itemCard.width < 480 * root.k ? 215 : 330) * root.k
                                    T { width: parent.width; text: modelData.name; size: 17; font.bold: true; color: root.ink }
                                    T { visible: text !== ""; width: parent.width; text: modelData.spec; size: 13; color: root.soft }
                                }
                                T { anchors.right: parent.right; anchors.rightMargin: (itemCard.width < 480 * root.k ? 132 : 232) * root.k; anchors.verticalCenter: parent.verticalCenter; text: modelData.quantity; size: 16; font.bold: true; color: root.ink }
                                T { visible: itemCard.width >= 480 * root.k; anchors.right: parent.right; anchors.rightMargin: 132 * root.k; anchors.verticalCenter: parent.verticalCenter; text: modelData.price; size: 15; color: root.soft }
                                T { anchors.right: parent.right; anchors.rightMargin: 18; anchors.verticalCenter: parent.verticalCenter; text: modelData.amount; size: 16; font.bold: true; color: root.ink }
                            }
                        }
                    }
                }
                Grip { flick: itemFlick; anchors.right: parent.right; anchors.rightMargin: 3; anchors.top: itemFlick.top; anchors.bottom: itemFlick.bottom }
                Item {
                    id: totalBar
                    anchors.bottom: parent.bottom
                    width: parent.width; height: 56 * root.k
                    Rectangle { x: 1; width: parent.width - 2; height: 1; color: "#3A5A48" }
                    T { x: 18; anchors.verticalCenter: parent.verticalCenter; text: "택배비  " + root.shipText; size: 15; color: root.soft }
                    T { anchors.right: parent.right; anchors.rightMargin: 18; anchors.verticalCenter: parent.verticalCenter; text: root.total; size: 24; font.bold: true; color: root.accent }
                }
            }
            NoteCard {
                width: parent.width - itemCard.width - 14; height: parent.height
                title: "고객 요청사항"; tag: root.tight ? "원문" : "견적요청 원문"; tone: "#A5C9FA"; back: "#1C2733"
                value: root.request; hint: "저장된 고객 요청사항이 없습니다"; locked: true
            }
        }
    }
    Grip { flick: work; anchors.right: parent.right; anchors.rightMargin: 4; anchors.top: work.top; anchors.bottom: work.bottom }
    readonly property Item receiverBox: receiver.box
    readonly property Item detailBox: detailField.box
    readonly property Item trackBox: trackField.box

    // ==================== 아래 버튼줄 ====================
    Rectangle {
        id: footer
        anchors.bottom: parent.bottom
        width: parent.width; height: (root.low ? 78 : 92) * root.k
        gradient: Gradient {
            GradientStop { position: 0; color: "#202429" }
            GradientStop { position: 1; color: "#191C20" }
        }
        Rectangle { width: parent.width; height: 1; color: "#3A424B" }
        Row {
            id: footLeft
            x: 18; anchors.verticalCenter: parent.verticalCenter; spacing: 8
            ActBtn { name: "close"; width: 80 * root.k; height: 46 * root.k }
            ActBtn { name: "cancel"; visible: a.enabled; width: 104 * root.k; height: 46 * root.k; tone: "red" }
            ActBtn { name: "restore"; visible: a.enabled; width: 176 * root.k; height: 46 * root.k }
        }
        T { anchors.left: footLeft.right; anchors.leftMargin: 18; anchors.right: footRight.left; anchors.rightMargin: 18; anchors.verticalCenter: parent.verticalCenter; horizontalAlignment: Text.AlignRight; wrapMode: Text.WordWrap; maximumLineCount: 2; elide: Text.ElideRight; text: root.head.state; size: 15; color: root.head.dirty ? "#F5D08A" : root.soft }
        Row {
            id: footRight
            anchors.right: parent.right; anchors.rightMargin: 18; anchors.verticalCenter: parent.verticalCenter; spacing: 10
            ActBtn { name: "save"; width: 140 * root.k; height: 56 * root.k; size: 18; tone: "blue" }
            ActBtn { name: "prepare"; width: 240 * root.k; height: 56 * root.k; size: 19; tone: "green" }
        }
    }

    // ===================== 구성 요소 =====================
    component ActBtn: Btn {
        property string name: ""
        readonly property var a: root.actions[name] || ({text: "", enabled: false})
        text: a.text; enabled: a.enabled
        onClicked: root.act(name)
    }
    component Field: Column {
        id: field
        property string title: ""
        property string name: ""
        property string hint: title
        property string note: ""
        property string buttonText: ""
        property string buttonTone: "plain"
        property bool buttonEnabled: true
        property alias box: fieldBox
        signal button()
        spacing: 4
        T { text: field.title + (field.note ? "  ·  " + field.note : ""); width: parent.width; size: 14; font.bold: true; color: "#C3CDD6" }
        Row {
            width: parent.width; spacing: 8
            Box {
                id: fieldBox
                width: parent.width - (fieldBtn.visible ? fieldBtn.width + 8 : 0); height: root.rowH
                value: root.values[field.name] || ""; hint: field.hint; max: root.limits[field.name] || 300; locked: !!root.locks[field.name]
                onEdited: (v) => namufarm.setField(field.name, v)
            }
            Btn { id: fieldBtn; visible: field.buttonText !== ""; width: textWidth + 30; height: root.rowH; text: field.buttonText; tone: field.buttonTone; size: 15; enabled: field.buttonEnabled; onClicked: field.button() }
        }
    }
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
        property alias size: tagText.size
        property color fore: "#FFFFFF"
        property color back: "#333333"
        width: tagText.implicitWidth + 20; height: tagText.implicitHeight + 8; radius: height / 2
        color: back
        T { id: tagText; anchors.centerIn: parent; size: 14; font.bold: true; color: parent.fore }
    }
    component Avatar: Rectangle {
        property real side: 44
        property string letter: ""
        property color tone: "#888888"
        width: side; height: side; radius: side * 0.32
        color: root.tint(tone, 0.2)
        border.color: root.tint(tone, 0.5)
        T { anchors.centerIn: parent; text: letter; font.pixelSize: side * 0.42; font.bold: true; color: parent.tone }
    }
    component Btn: Item {
        id: btn
        property string text: ""
        property string tone: "plain"       // plain | on | green | blue | teal | red
        property real size: 16
        readonly property real textWidth: btnText.implicitWidth
        signal clicked()
        readonly property var face: ({plain: ["#3A424B", "#2A3037", "#5A6672"], green: ["#369664", "#246A47", "#4FB583"],
                                      blue: ["#3B6090", "#2C496E", "#7FA9DD"],
                                      teal: ["#2F8C82", "#1F645D", "#6FD6CC"], red: ["#6B3A3C", "#4A2A2C", "#C77F79"],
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
    // 한 줄 입력칸. last는 마지막으로 주고받은 값이라, 입력 중에 화면 갱신이 와도 글자·커서가 흔들리지 않는다.
    component Box: Rectangle {
        id: box
        property string value: ""
        property string hint: ""
        property int max: 100
        property bool number: false
        property bool bold: false
        property int align: TextInput.AlignLeft
        property int rightPad: 10
        property bool locked: false
        property string last: ""
        signal edited(string v)
        readonly property bool editing: input.activeFocus && !locked
        function focusInput() { if (!locked) { input.forceActiveFocus(); input.selectAll() } }
        function plain(t) { return number ? t.replace(/[^0-9]/g, "") : t }
        function show(v) { return number && (locked || !input.activeFocus) ? v.replace(/\B(?=(\d{3})+(?!\d))/g, ",") : v }
        // 저장된 값을 보여 줄 때 잘리거나 바뀐 글자가 입력으로 되돌아가지 않게 loading으로 막는다.
        property bool loading: false
        function put(t) { loading = true; input.text = t; loading = false }
        function take() { if (value !== last) { last = value; put(show(value)) } }
        onValueChanged: take()
        Component.onCompleted: take()
        radius: 10
        color: locked ? "transparent" : "#15181B"
        border.width: locked ? 0 : editing ? 2 : 1
        border.color: editing ? root.amber : boxHover.hovered ? "#77828D" : "#434C56"
        HoverHandler { id: boxHover; cursorShape: Qt.IBeamCursor }
        TextInput {
            id: input
            anchors.fill: parent
            anchors.leftMargin: 11; anchors.rightMargin: box.rightPad
            verticalAlignment: TextInput.AlignVCenter
            horizontalAlignment: box.align
            clip: true
            selectByMouse: true
            readOnly: box.locked
            activeFocusOnTab: !box.locked
            selectionColor: "#8F6127"
            color: root.ink
            font.family: root.fontFamily; font.pixelSize: 17 * root.k; font.bold: box.bold
            maximumLength: box.number ? 13 : box.max
            inputMethodHints: box.number ? Qt.ImhDigitsOnly : Qt.ImhNone
            validator: box.number ? digits : null
            onTextChanged: {
                if (box.loading) return;
                var v = box.plain(text);
                if (v !== box.last) { box.last = v; box.edited(v) }
            }
            onActiveFocusChanged: {
                var v = box.show(box.last);
                if (box.number && text !== v) box.put(v);
                if (activeFocus && box.number && !box.locked) selectAll();
            }
            Keys.onReturnPressed: nextItemInFocusChain().forceActiveFocus()
            Keys.onEnterPressed: nextItemInFocusChain().forceActiveFocus()
        }
        RegularExpressionValidator { id: digits; regularExpression: /[0-9]{0,9}|[0-9]{1,3}(,[0-9]{3}){0,2}/ }
        T {
            anchors.fill: input
            verticalAlignment: Text.AlignVCenter; horizontalAlignment: box.align
            visible: input.text === "" && input.preeditText === ""
            text: box.hint; size: 16; color: "#77828D"
        }
    }
    component NoteCard: Rectangle {
        id: noteCard
        property string title: ""
        property string tag: ""
        property color tone: "#FFFFFF"
        property color back: "#1E2226"
        property string value: ""
        property string hint: ""
        property bool locked: false
        property string actionText: ""
        property bool actionEnabled: false
        property string last: ""
        signal edited(string v)
        signal action()
        property bool loading: false
        function take() { if (value !== last) { last = value; loading = true; area.text = value; loading = false } }
        onValueChanged: take()
        Component.onCompleted: take()
        radius: 16
        color: back
        border.width: area.activeFocus && !locked ? 2 : 1
        border.color: area.activeFocus && !locked ? root.amber : Qt.rgba(tone.r, tone.g, tone.b, 0.45)
        T { id: noteTitle; x: 16; y: 12; text: noteCard.title; size: 17; font.bold: true; color: noteCard.tone }
        Btn { id: noteAction; visible: noteCard.actionText !== ""; anchors.right: parent.right; anchors.rightMargin: 10; anchors.verticalCenter: noteTitle.verticalCenter; width: 122 * root.k; height: 34 * root.k; tone: "green"; size: 14; text: noteCard.actionText; enabled: noteCard.actionEnabled; onClicked: noteCard.action() }
        Tag { visible: !noteAction.visible || noteCard.width > 560 * root.k; anchors.right: noteAction.visible ? noteAction.left : parent.right; anchors.rightMargin: noteAction.visible ? 8 : 14; anchors.verticalCenter: noteTitle.verticalCenter; text: noteCard.tag; fore: noteCard.tone; back: Qt.rgba(noteCard.tone.r, noteCard.tone.g, noteCard.tone.b, 0.14); size: 13 }
        Flickable {
            id: noteFlick
            anchors.fill: parent
            anchors.leftMargin: 16; anchors.rightMargin: 16; anchors.bottomMargin: 12
            anchors.topMargin: noteTitle.height + 22
            contentHeight: Math.max(height, area.implicitHeight)
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            TextEdit {
                id: area
                width: noteFlick.width; height: noteFlick.contentHeight
                textFormat: TextEdit.PlainText
                wrapMode: TextEdit.Wrap
                readOnly: noteCard.locked
                selectByMouse: true
                activeFocusOnTab: true
                selectionColor: "#8F6127"
                color: root.ink
                font.family: root.fontFamily; font.pixelSize: 17 * root.k
                onTextChanged: if (!noteCard.loading && text !== noteCard.last) { noteCard.last = text; noteCard.edited(text) }
                onCursorRectangleChanged: {
                    if (cursorRectangle.y < noteFlick.contentY) noteFlick.contentY = cursorRectangle.y;
                    else if (cursorRectangle.y + cursorRectangle.height > noteFlick.contentY + noteFlick.height)
                        noteFlick.contentY = cursorRectangle.y + cursorRectangle.height - noteFlick.height;
                }
                Keys.onTabPressed: nextItemInFocusChain().forceActiveFocus()
            }
            T { visible: area.text === "" && area.preeditText === ""; width: parent.width; text: noteCard.hint; size: 16; color: "#8A959E" }
        }
        Grip { flick: noteFlick; anchors.right: parent.right; anchors.rightMargin: 3; anchors.top: noteFlick.top; anchors.bottom: noteFlick.bottom }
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
}
