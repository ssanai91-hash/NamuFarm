// 나무팜 V2 배송 · 송장 (QML 시범 화면 6단계)
// 표시 전용: 선택·거르기·송장번호 칸·버튼은 Python의 기존 위젯이 기준이고 여기서는 기존 동작을 호출만 한다.
import QtQuick

Rectangle {
    id: root
    color: "#15171A"

    // ---- Python에서 채우는 값 ----
    property var chips: []          // [{key,title,on}]
    property var steps: []          // [{key,title,note,button,enabled}]
    property var rows: []           // [{id,name,initial,ref,address,qty,status,tone,tracking,chosen}]
    property var detail: ({})       // 한 건 선택
    property int chosenCount: 0
    property string guide: ""
    property string summary: ""
    property bool allPeriod: true
    property bool hasMore: false
    property string emptyText: ""
    property string tracking: ""
    property bool trackingLocked: true
    property var actions: ({})      // register, complete, edit
    property bool busy: false
    property bool large: false

    readonly property real k: large ? 1.12 : 1.0
    readonly property string fontFamily: "Malgun Gothic"
    readonly property color accent: "#6FD6CC"
    readonly property color amber: accent
    readonly property color ink: "#F2F4F3"
    readonly property color soft: "#B4BEC6"
    readonly property bool low: height < 700 * k
    readonly property int detailWidth: Math.round(Math.max(340 * k, Math.min(450 * k, width * 0.29)))
    readonly property int leftWidth: width - detailWidth - 30
    readonly property int listWidth: listCard.width - 36
    readonly property bool tight: listWidth < 780 * k
    readonly property int nameCol: Math.round(Math.max((tight ? 190 : 236) * k, listWidth * 0.25))
    readonly property int statusCol: Math.round((tight ? 118 : 138) * k)
    readonly property int trackCol: Math.round((tight ? 118 : 150) * k)
    readonly property var blankRow: ({id: "", name: "", initial: "", ref: "", address: "", qty: "", status: "", tone: "#888888", tracking: "", chosen: false})

    function tint(c, a) { return Qt.rgba(c.r, c.g, c.b, a) }
    function settle() { Qt.inputMethod.commit(); list.forceActiveFocus() }
    function act(name) { settle(); namufarm.act(name) }
    function focusTracking() { trackBox.focusInput() }
    function move(step) {
        if (!rows.length) return;
        var now = -1;
        for (var i = 0; i < rows.length; i++) if (rows[i].chosen) { now = i; if (step < 0) break }
        var next = now < 0 ? 0 : Math.max(0, Math.min(rows.length - 1, now + step));
        namufarm.pick(rows[next].id, "only");
        list.positionViewAtIndex(next, ListView.Contain);
    }
    // 줄 수만 맞추고 내용은 제자리 갱신한다(스크롤 중 모델 통째 교체는 Qt 강제 종료를 일으켰음).
    ListModel { id: slots }
    onRowsChanged: {
        if (slots.count > rows.length) slots.remove(rows.length, slots.count - rows.length);
        while (slots.count < rows.length) slots.append({slot: 0});
    }

    // ==================== 작업 순서 ====================
    Row {
        id: stepRow
        x: 6; y: 8
        width: root.leftWidth; height: (root.low ? 96 : 118) * root.k
        spacing: 12
        Repeater {
            model: root.steps.length
            Rectangle {
                id: step
                required property int index
                readonly property var s: root.steps[index] || ({key: "", title: "", note: "", button: "", enabled: false})
                width: (stepRow.width - stepRow.spacing * (root.steps.length - 1)) / Math.max(1, root.steps.length)
                height: stepRow.height
                radius: 16
                gradient: Gradient {
                    GradientStop { position: 0; color: Qt.tint("#23282E", root.tint(root.accent, 0.1)) }
                    GradientStop { position: 1; color: "#1B1F23" }
                }
                border.color: root.tint(root.accent, 0.3)
                Rectangle {
                    id: no
                    x: 14; y: root.low ? 11 : 15
                    width: 26 * root.k; height: width; radius: width / 2
                    color: root.tint(root.accent, 0.2); border.color: root.tint(root.accent, 0.55)
                    T { anchors.centerIn: parent; text: step.index + 1; size: 14; font.bold: true; color: root.accent }
                }
                T { anchors.left: no.right; anchors.leftMargin: 9; anchors.verticalCenter: no.verticalCenter; width: parent.width - x - 10; text: step.s.title; size: 16; font.bold: true; color: root.ink }
                T { visible: !root.low; x: 16; anchors.top: no.bottom; anchors.topMargin: 3; width: parent.width - 28; text: step.s.note; size: 13; color: root.soft }
                Btn {
                    x: 12; anchors.bottom: parent.bottom; anchors.bottomMargin: 11
                    width: parent.width - 24; height: 38 * root.k
                    tone: step.index === 0 ? "teal" : "plain"
                    text: step.s.button; size: 15; enabled: step.s.enabled
                    onClicked: root.act(step.s.key)
                }
            }
        }
    }

    // ==================== 거르기 · 선택 ====================
    Item {
        id: info
        x: 6; anchors.top: stepRow.bottom; anchors.topMargin: 10
        width: root.leftWidth; height: 36 * root.k
        Row {
            id: infoLeft
            height: parent.height; spacing: 8
            Repeater {
                model: root.chips.length
                Btn {
                    required property int index
                    readonly property var c: root.chips[index] || ({key: 0, title: "", on: false})
                    height: infoLeft.height; width: textWidth + 28
                    text: c.title; size: 15; tone: c.on ? "on" : "plain"
                    onClicked: { root.settle(); namufarm.filter(c.key) }
                }
            }
        }
        Row {
            id: infoRight
            anchors.right: parent.right
            height: parent.height; spacing: 8
            Btn { visible: !root.allPeriod; height: parent.height; width: textWidth + 28; text: "전체 기간 보기"; size: 15; onClicked: root.act("allPeriod") }
            Btn { height: parent.height; width: textWidth + 28; text: "전체 선택"; size: 15; enabled: root.rows.length > 0; onClicked: root.act("selectAll") }
            Btn { height: parent.height; width: textWidth + 28; text: "선택 해제"; size: 15; enabled: root.chosenCount > 0; onClicked: root.act("clear") }
        }
        T { anchors.left: infoLeft.right; anchors.leftMargin: 14; anchors.right: infoRight.left; anchors.rightMargin: 12; anchors.verticalCenter: parent.verticalCenter; text: root.summary; size: 14; color: root.soft }
    }

    // ==================== 목록 ====================
    Rectangle {
        id: listCard
        anchors.top: info.bottom; anchors.topMargin: 10
        anchors.bottom: parent.bottom; anchors.bottomMargin: 6
        x: 6; width: root.leftWidth
        radius: 18
        color: "#1A1D21"; border.color: "#2C333B"
        ListView {
            id: list
            objectName: "shippingList"
            x: 18; y: 16
            width: root.listWidth; height: parent.height - 30 - guideText.height - 8
            model: slots
            spacing: 10
            clip: true
            focus: true
            boundsBehavior: Flickable.StopAtBounds
            cacheBuffer: 400
            Keys.onUpPressed: root.move(-1)
            Keys.onDownPressed: root.move(1)
            Keys.onPressed: (event) => { if (event.key === Qt.Key_A && (event.modifiers & Qt.ControlModifier)) { namufarm.act("selectAll"); event.accepted = true } }
            footer: Item {
                width: list.width; height: root.hasMore ? 62 * root.k : 0
                Btn { visible: root.hasMore; anchors.horizontalCenter: parent.horizontalCenter; y: 12; width: 180 * root.k; height: 44 * root.k; text: "50건 더 보기"; size: 16; onClicked: root.act("more") }
            }
            delegate: Item {
                id: row
                required property int index
                readonly property var r: root.rows[index] || root.blankRow
                readonly property color tone: r.tone
                readonly property bool hot: area.containsMouse || checkArea.containsMouse
                width: list.width; height: 80 * root.k
                Rectangle {
                    anchors.fill: parent; radius: 14
                    gradient: Gradient {
                        orientation: Gradient.Horizontal
                        GradientStop { position: 0; color: row.r.chosen ? Qt.tint("#22272C", root.tint(root.accent, 0.22)) : row.hot ? "#2A3037" : "#22272C" }
                        GradientStop { position: 1; color: row.r.chosen ? Qt.tint("#1E2226", root.tint(root.accent, 0.09)) : row.hot ? "#242A30" : "#1E2226" }
                    }
                    border.color: row.r.chosen ? root.accent : row.hot ? "#56616C" : "#2F363E"
                }
                MouseArea {
                    id: area
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: (mouse) => {
                        root.settle();
                        namufarm.pick(row.r.id, mouse.modifiers & Qt.ShiftModifier ? "range" : mouse.modifiers & Qt.ControlModifier ? "toggle" : "only");
                    }
                }
                // 여러 건 고르기: 체크 칸은 다른 선택을 유지한다.
                Item {
                    id: check
                    width: 54 * root.k; height: parent.height
                    Rectangle {
                        anchors.centerIn: parent
                        width: 26 * root.k; height: width; radius: 8
                        color: row.r.chosen ? "#2B8077" : "#15181B"
                        border.width: 2; border.color: row.r.chosen ? root.accent : checkArea.containsMouse ? "#8EA3B8" : "#56616C"
                        T { visible: row.r.chosen; anchors.centerIn: parent; text: "✓"; size: 16; font.bold: true; color: "#FFFFFF" }
                    }
                    MouseArea { id: checkArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: { root.settle(); namufarm.pick(row.r.id, "toggle") } }
                }
                Column {
                    x: check.width; width: root.nameCol - 12
                    anchors.verticalCenter: parent.verticalCenter; spacing: 4
                    T { width: parent.width; text: row.r.name; size: 19; font.bold: true; color: root.ink }
                    T { width: parent.width; text: row.r.ref; size: 14; color: root.soft }
                }
                Column {
                    x: check.width + root.nameCol
                    width: Math.max(0, list.width - x - root.statusCol - root.trackCol - 24)
                    anchors.verticalCenter: parent.verticalCenter; spacing: 4
                    T { width: parent.width; text: row.r.address; size: 16; font.bold: true; color: "#CFE3E0" }
                    T { width: parent.width; text: row.r.qty; size: 14; color: root.soft }
                }
                Item {
                    x: list.width - root.statusCol - root.trackCol - 14; width: root.statusCol; height: parent.height
                    Tag { anchors.centerIn: parent; text: row.r.status; fore: row.tone; back: root.tint(row.tone, 0.17) }
                }
                T {
                    x: list.width - root.trackCol - 14; width: root.trackCol - 4
                    anchors.verticalCenter: parent.verticalCenter; horizontalAlignment: Text.AlignRight
                    text: row.r.tracking; size: root.tight ? 15 : 17; font.bold: true; color: row.r.tracking === "번호 없음" ? "#8A959E" : root.ink
                }
            }
        }
        Grip { flick: list; anchors.right: parent.right; anchors.rightMargin: 5; anchors.top: list.top; anchors.bottom: list.bottom }
        T { id: guideText; x: 20; anchors.bottom: parent.bottom; anchors.bottomMargin: 11; width: parent.width - 40; text: root.guide; size: 14; color: "#BFE3DF" }
        T { visible: root.rows.length === 0; anchors.centerIn: parent; width: parent.width - 80; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap; lineHeight: 1.4; text: root.emptyText; size: 17; color: root.soft }
    }

    // ==================== 상세 ====================
    Item {
        id: pane
        readonly property color tone: root.detail.tone || root.accent
        anchors.right: parent.right; anchors.rightMargin: 6
        anchors.top: parent.top; anchors.topMargin: 8
        anchors.bottom: parent.bottom; anchors.bottomMargin: 6
        width: root.detailWidth
        Rectangle { anchors.fill: parent; radius: 18; color: "#1A1D21"; border.color: root.chosenCount ? root.tint(root.accent, 0.4) : "#2C333B" }
        Column {
            visible: root.chosenCount !== 1
            anchors.centerIn: parent
            width: parent.width - 48; spacing: 10
            T { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: root.chosenCount ? root.chosenCount + "건 선택" : "주문을 선택해주세요"; size: root.chosenCount ? 30 : 20; font.bold: true; color: root.chosenCount ? root.accent : root.ink }
            T { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: root.chosenCount ? "위의 ① 로젠 XLS 저장으로 한꺼번에 처리할 수 있어요.\n송장번호 등록과 배송완료는 한 건씩 선택해주세요." : "왼쪽 체크 칸으로 여러 건을 함께 고를 수 있어요"; size: 16; lineHeight: 1.35; color: root.soft; wrapMode: Text.WordWrap }
        }
        Flickable {
            id: detailFlick
            visible: root.chosenCount === 1
            anchors.fill: parent
            anchors.margins: 14
            anchors.bottomMargin: footer.height + 24
            contentHeight: body.height
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            Column {
                id: body
                width: detailFlick.contentHeight > detailFlick.height + 1 ? detailFlick.width - 8 : detailFlick.width
                spacing: 10
                Rectangle {
                    width: parent.width; height: hero.height + 26
                    radius: 16
                    gradient: Gradient {
                        GradientStop { position: 0; color: Qt.tint("#262C33", root.tint(root.accent, 0.2)) }
                        GradientStop { position: 1; color: Qt.tint("#1D2126", root.tint(root.accent, 0.05)) }
                    }
                    border.color: root.tint(root.accent, 0.5)
                    Column {
                        id: hero
                        x: 16; y: 13; width: parent.width - 32; spacing: 9
                        Item {
                            width: parent.width; height: Math.max(face.height, heroText.height)
                            Avatar { id: face; side: 50 * root.k; letter: root.detail.initial || ""; tone: root.accent }
                            Column {
                                id: heroText
                                anchors.left: face.right; anchors.leftMargin: 13; anchors.right: parent.right; anchors.verticalCenter: face.verticalCenter
                                spacing: 5
                                T { width: parent.width; text: root.detail.name || ""; size: 22; font.bold: true; color: "#FFFFFF"; wrapMode: Text.Wrap; maximumLineCount: 2 }
                                Tag { text: root.detail.status || ""; fore: pane.tone; back: root.tint(pane.tone, 0.2) }
                            }
                        }
                        T { width: parent.width; text: root.detail.ref || ""; size: 14; color: "#CBD3D9"; wrapMode: Text.Wrap }
                        Item {
                            width: parent.width; height: 42 * root.k
                            Pick { anchors.left: parent.left; anchors.right: copy.left; anchors.rightMargin: 6; anchors.verticalCenter: parent.verticalCenter; text: root.detail.phone || "연락처 없음"; font.pixelSize: (root.detailWidth < 380 * root.k ? 19 : 22) * root.k; font.bold: true; color: "#FFFFFF" }
                            Btn {
                                id: copy
                                property bool done: false
                                anchors.right: parent.right; width: 78 * root.k; height: parent.height
                                enabled: !!root.detail.phone; text: done ? "복사됨" : "복사"; size: 15
                                onClicked: { namufarm.copyPhone(); done = true; copyTimer.restart() }
                                Timer { id: copyTimer; interval: 1500; onTriggered: copy.done = false }
                            }
                        }
                    }
                }
                // 송장번호
                Section {
                    title: "송장번호"; side: root.trackingLocked ? "" : "로젠 11자리"; tone: root.accent
                    Box {
                        id: trackBox
                        width: parent.width; height: 48 * root.k
                        value: root.tracking; hint: root.trackingLocked ? "등록된 번호 없음" : "발급받은 송장번호"; max: 20; bold: true
                        locked: root.trackingLocked
                        onEdited: (v) => namufarm.setTracking(v)
                    }
                    Btn { visible: !root.trackingLocked; width: parent.width; height: 44 * root.k; tone: "teal"; text: "번호 등록"; size: 16; enabled: !!root.actions.register; onClicked: root.act("register") }
                }
                Section {
                    title: "배송 정보"; tone: "#A5C9FA"
                    Repeater {
                        model: root.detail.info || []
                        Item {
                            required property var modelData
                            width: parent.width; height: Math.max(25 * root.k, infoValue.height + 2)
                            T { id: infoCaption; width: 84 * root.k; text: modelData[0]; size: 15; color: root.soft }
                            Pick { id: infoValue; anchors.left: infoCaption.right; anchors.right: parent.right; text: modelData[1]; wrapMode: TextEdit.Wrap; font.pixelSize: 16 * root.k; font.bold: true; color: root.ink }
                        }
                    }
                }
                Section {
                    title: "보낼 묘목"; side: root.detail.kinds || ""; tone: "#9DDFB4"
                    Repeater {
                        model: root.detail.items || []
                        Item {
                            required property var modelData
                            width: parent.width; height: itemText.height + 8
                            Column {
                                id: itemText
                                anchors.left: parent.left; anchors.right: itemQty.left; anchors.rightMargin: 10; anchors.verticalCenter: parent.verticalCenter
                                T { width: parent.width; text: modelData.name; size: 17; font.bold: true; color: root.ink; wrapMode: Text.Wrap }
                                T { visible: text !== ""; width: parent.width; text: modelData.spec; size: 14; color: root.soft; wrapMode: Text.Wrap }
                            }
                            T { id: itemQty; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; text: modelData.quantity; size: 17; font.bold: true; color: "#FFFFFF" }
                        }
                    }
                }
                Section {
                    visible: !!root.detail.note
                    title: "배송 메모"; tone: "#F1CD8D"
                    Pick { width: parent.width; text: root.detail.note || ""; wrapMode: TextEdit.Wrap; font.pixelSize: 16 * root.k; color: "#F6E7C8" }
                }
            }
        }
        Grip { flick: detailFlick; visible: detailFlick.visible && detailFlick.contentHeight > detailFlick.height + 1; anchors.right: parent.right; anchors.rightMargin: 4; anchors.top: detailFlick.top; anchors.bottom: detailFlick.bottom }
        Column {
            id: footer
            visible: root.chosenCount === 1
            anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom
            anchors.margins: 14
            spacing: 8
            Btn { width: parent.width; height: 58 * root.k; tone: "green"; text: "✓  배송완료 처리"; size: 20; enabled: !!root.actions.complete; onClicked: root.act("complete") }
            Btn { width: parent.width; height: 46 * root.k; text: root.actions.editText || ""; size: 15; enabled: !!root.actions.edit; onClicked: root.act("edit") }
            T { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: root.busy ? "작업이 끝나면 버튼이 켜집니다" : root.detail.hint || ""; size: 14; color: root.soft }
        }
    }

    // ===================== 구성 요소 =====================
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
            activeFocusOnTab: true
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
        border.color: root.tint(tone, 0.34)
        Column {
            id: box
            x: 15; y: 11; width: parent.width - 30
            spacing: 7
            Item {
                width: parent.width; height: titleText.height
                Rectangle { anchors.verticalCenter: parent.verticalCenter; width: 4; height: titleText.height - 6; radius: 2; color: section.tone }
                T { id: titleText; x: 12; text: section.title; size: 16; font.bold: true; color: section.tone }
                T { anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; text: section.side; size: 15; font.bold: true; color: section.tone }
            }
            Column { id: inner; width: parent.width; spacing: 4 }
        }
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
