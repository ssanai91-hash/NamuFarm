// 나무팜 V2 묘목 재고 화면 (QML): 왼쪽 농원별·묘목별 목록, 오른쪽 선택한 곳의 재고.
// 표시 전용: 선택·거르기·저장은 Python의 기존 위젯이 기준이고 여기서는 기존 동작을 호출만 한다.
import QtQuick

Rectangle {
    id: root
    color: "#15171A"

    // ---- Python에서 채우는 값 ----
    property bool byFarm: true
    property var initials: []       // [{title,on,enabled,stocked}]
    property string lowText: ""     // 20주 이하 안내(없으면 빈 글자)
    property var entries: []        // [{id,name,initial,face,note,low,empty}]
    property string entryId: ""
    property string moreText: ""
    property string entriesHint: ""
    property string title: ""
    property string titleInitial: ""
    property string titleFace: ""
    property string phone: ""
    property string summary: ""
    property var sorts: []          // [{key,title,on}]
    property var rows: []           // [{id,name,initial,face,spec,quantity,low,wholesale,retail,waiting}]
    property string selectedId: ""
    property var actions: ({})
    property bool busy: false
    property bool large: false

    readonly property real k: large ? 1.12 : 1.0
    readonly property string fontFamily: "Malgun Gothic"
    readonly property color ink: "#F2F4F3"
    readonly property color soft: "#B4BEC6"
    readonly property color accent: "#F0CF7A"
    readonly property int leftWidth: Math.round(Math.max(300 * k, Math.min(390 * k, width * 0.27)))
    readonly property int rowWidth: rightCard.width - 36
    readonly property bool tight: rowWidth < 760 * k
    readonly property int qtyCol: Math.round((tight ? 96 : 130) * k)
    readonly property int priceCol: Math.round((tight ? 104 : 138) * k)

    function tint(c, a) { return Qt.rgba(c.r, c.g, c.b, a) }
    function at(list, id) { for (var i = 0; i < list.length; i++) if (list[i].id === id) return i; return -1 }
    function moveEntry(step) {
        if (!entries.length) return;
        var now = at(entries, entryId);
        var next = now < 0 ? 0 : Math.max(0, Math.min(entries.length - 1, now + step));
        namufarm.entry(entries[next].id); entryList.positionViewAtIndex(next, ListView.Contain);
    }
    function moveRow(step) {
        if (!rows.length) return;
        var now = at(rows, selectedId);
        var next = now < 0 ? 0 : Math.max(0, Math.min(rows.length - 1, now + step));
        namufarm.select(rows[next].id); stockList.positionViewAtIndex(next, ListView.Contain);
    }
    readonly property var blankEntry: ({id: "", name: "", initial: "", face: "#888888", note: "", low: false, empty: false})
    readonly property var blankRow: ({id: "", name: "", initial: "", face: "#888888", spec: "", quantity: "", low: false, wholesale: "", retail: "", waiting: false})
    // 줄 수만 맞추고 내용은 제자리 갱신한다(스크롤 중 모델 통째 교체는 Qt 강제 종료를 일으켰음).
    ListModel { id: entrySlots }
    ListModel { id: rowSlots }
    function fit(model, count) {
        if (model.count > count) model.remove(count, model.count - count);
        while (model.count < count) model.append({slot: 0});
    }
    onEntriesChanged: fit(entrySlots, entries.length)
    onRowsChanged: fit(rowSlots, rows.length)
    onEntryIdChanged: stockList.positionViewAtBeginning()

    // ==================== 왼쪽: 고르기 ====================
    Rectangle {
        id: leftCard
        x: 6; y: 8; width: root.leftWidth; height: parent.height - 14
        radius: 18; color: "#1A1D21"; border.color: "#2C333B"
        Column {
            id: picks
            x: 14; y: 14; width: parent.width - 28
            spacing: 10
            Row {
                width: parent.width; spacing: 8
                Btn { width: (parent.width - 8) / 2; height: 50 * root.k; size: 18; text: "농원별"; tone: root.byFarm ? "pick" : "plain"; onClicked: namufarm.mode("farm") }
                Btn { width: (parent.width - 8) / 2; height: 50 * root.k; size: 18; text: "묘목별"; tone: root.byFarm ? "plain" : "pick"; onClicked: namufarm.mode("species") }
            }
            Grid {
                width: parent.width; columns: 7; spacing: 6
                Repeater {
                    model: root.initials.length
                    Btn {
                        required property int index
                        readonly property var c: root.initials[index] || ({title: "", on: false, enabled: false, stocked: false})
                        width: (picks.width - 36) / 7; height: 38 * root.k; size: 16
                        text: c.title; enabled: c.enabled; tone: c.on ? "on" : "plain"; quiet: !c.stocked && !c.on
                        onClicked: namufarm.initial(c.title)
                    }
                }
            }
            Btn { visible: root.lowText !== ""; width: parent.width; height: 42 * root.k; size: 16; tone: "warn"; text: root.lowText; onClicked: namufarm.act("low") }
        }
        ListView {
            id: entryList
            objectName: "entryList"
            x: 14; width: parent.width - 32
            anchors.top: picks.bottom; anchors.topMargin: 12
            anchors.bottom: moreBtn.visible ? moreBtn.top : parent.bottom; anchors.bottomMargin: 12
            model: entrySlots; spacing: 8; clip: true
            boundsBehavior: Flickable.StopAtBounds
            Keys.onUpPressed: root.moveEntry(-1)
            Keys.onDownPressed: root.moveEntry(1)
            delegate: Item {
                id: entry
                required property int index
                readonly property var r: root.entries[index] || root.blankEntry
                readonly property bool chosen: r.id === root.entryId
                width: entryList.width; height: 66 * root.k
                Rectangle {
                    anchors.fill: parent; radius: 13
                    color: entry.chosen ? Qt.tint("#22272C", root.tint(root.accent, 0.2)) : entryArea.containsMouse ? "#2A3037" : "#22272C"
                    border.color: entry.chosen ? root.accent : "#2F363E"
                }
                Avatar { id: entryFace; x: 12; anchors.verticalCenter: parent.verticalCenter; side: 40 * root.k; letter: entry.r.initial; tone: entry.r.face }
                Column {
                    anchors.left: entryFace.right; anchors.leftMargin: 12; anchors.right: parent.right; anchors.rightMargin: 10
                    anchors.verticalCenter: parent.verticalCenter; spacing: 3
                    T { width: parent.width; text: entry.r.name; size: 18; font.bold: true; color: entry.r.empty ? root.soft : root.ink }
                    T { width: parent.width; text: entry.r.note; size: 14; color: entry.r.low ? "#F4A6A0" : root.soft }
                }
                MouseArea { id: entryArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: { entryList.forceActiveFocus(); namufarm.entry(entry.r.id) } }
            }
        }
        Grip { flick: entryList; anchors.right: parent.right; anchors.rightMargin: 4; anchors.top: entryList.top; anchors.bottom: entryList.bottom }
        T { visible: root.entries.length === 0; anchors.centerIn: entryList; width: entryList.width - 20; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap; text: root.entriesHint; size: 16; color: root.soft }
        Btn { id: moreBtn; visible: root.moreText !== ""; x: 14; width: parent.width - 28; height: 42 * root.k; anchors.bottom: parent.bottom; anchors.bottomMargin: 14; size: 15; text: root.moreText; onClicked: namufarm.act("more") }
    }

    // ==================== 오른쪽: 재고 ====================
    Rectangle {
        id: rightCard
        anchors.left: leftCard.right; anchors.leftMargin: 14; anchors.right: parent.right; anchors.rightMargin: 6
        y: 8; height: parent.height - 14
        radius: 18; color: "#1A1D21"; border.color: root.entryId ? root.tint(root.accent, 0.4) : "#2C333B"
        Column {
            visible: !root.entryId
            anchors.centerIn: parent; width: parent.width - 60; spacing: 10
            T { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: root.byFarm ? "왼쪽에서 농원을 골라주세요" : "왼쪽에서 묘목을 골라주세요"; size: 20; font.bold: true; color: root.ink }
            T { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: root.byFarm ? "그 농원이 가진 묘목과 단가를 보여드려요" : "그 묘목을 가진 농원과 단가를 보여드려요"; size: 16; color: root.soft; wrapMode: Text.WordWrap }
        }
        Item {
            id: hero
            visible: !!root.entryId
            x: 18; y: 14; width: parent.width - 36; height: 62 * root.k
            Avatar { id: heroFace; anchors.verticalCenter: parent.verticalCenter; side: 52 * root.k; letter: root.titleInitial; tone: root.titleFace || root.accent }
            Column {
                anchors.left: heroFace.right; anchors.leftMargin: 14; anchors.right: sortRow.left; anchors.rightMargin: 12
                anchors.verticalCenter: parent.verticalCenter; spacing: 4
                T { width: parent.width; text: root.title; size: 23; font.bold: true; color: "#FFFFFF" }
                T { width: parent.width; text: root.summary + (root.phone ? "   ·   ☎ " + root.phone : ""); size: 16; color: "#D9DFE3" }
            }
            Row {
                id: sortRow
                anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; spacing: 8
                Repeater {
                    model: root.sorts.length
                    Btn {
                        required property int index
                        readonly property var c: root.sorts[index] || ({key: 0, title: "", on: false})
                        width: textWidth + 26; height: 40 * root.k; size: 15
                        text: c.title; tone: c.on ? "on" : "plain"; onClicked: namufarm.sort(c.key)
                    }
                }
            }
        }
        Item {
            id: heads
            visible: !!root.entryId && root.rows.length > 0
            x: 18; width: root.rowWidth; height: 30 * root.k
            anchors.top: hero.bottom; anchors.topMargin: 8
            T { x: 18; anchors.verticalCenter: parent.verticalCenter; text: root.byFarm ? "묘목 · 규격" : "농원 · 규격"; size: 14; color: root.soft }
            T { x: parent.width - 2 * root.priceCol - root.qtyCol - 18; width: root.qtyCol; horizontalAlignment: Text.AlignRight; anchors.verticalCenter: parent.verticalCenter; text: "수량"; size: 14; color: root.soft }
            T { x: parent.width - 2 * root.priceCol - 18; width: root.priceCol; horizontalAlignment: Text.AlignRight; anchors.verticalCenter: parent.verticalCenter; text: "도매단가"; size: 14; color: root.soft }
            T { x: parent.width - root.priceCol - 18; width: root.priceCol; horizontalAlignment: Text.AlignRight; anchors.verticalCenter: parent.verticalCenter; text: "판매단가"; size: 14; color: root.soft }
        }
        ListView {
            id: stockList
            objectName: "stockList"
            visible: !!root.entryId
            x: 18; width: root.rowWidth
            anchors.top: heads.bottom; anchors.topMargin: 4
            anchors.bottom: foot.top; anchors.bottomMargin: 12
            model: rowSlots; spacing: 8; clip: true
            boundsBehavior: Flickable.StopAtBounds
            Keys.onUpPressed: root.moveRow(-1)
            Keys.onDownPressed: root.moveRow(1)
            Keys.onReturnPressed: if (root.selectedId) namufarm.run("edit", root.selectedId)
            Keys.onEnterPressed: if (root.selectedId) namufarm.run("edit", root.selectedId)
            delegate: Item {
                id: row
                required property int index
                readonly property var r: root.rows[index] || root.blankRow
                readonly property bool chosen: r.id === root.selectedId
                width: stockList.width; height: 70 * root.k
                Rectangle {
                    anchors.fill: parent; radius: 13
                    color: row.chosen ? Qt.tint("#22272C", root.tint(root.accent, 0.2)) : rowArea.containsMouse ? "#2A3037" : "#22272C"
                    border.color: row.chosen ? root.accent : "#2F363E"
                }
                Avatar { id: rowFace; visible: !root.tight; x: 14; anchors.verticalCenter: parent.verticalCenter; side: 42 * root.k; letter: row.r.initial; tone: row.r.face }
                Column {
                    x: root.tight ? 18 : rowFace.x + rowFace.width + 14
                    width: Math.max(0, row.width - x - 2 * root.priceCol - root.qtyCol - 24)
                    anchors.verticalCenter: parent.verticalCenter; spacing: 3
                    T { width: parent.width; text: row.r.name; size: 18; font.bold: true; color: root.ink }
                    T { width: parent.width; text: (row.r.waiting ? "전송 대기 · " : "") + row.r.spec; size: 15; color: row.r.waiting ? "#F5D08A" : root.soft }
                }
                T { x: row.width - 2 * root.priceCol - root.qtyCol - 18; width: root.qtyCol; horizontalAlignment: Text.AlignRight; anchors.verticalCenter: parent.verticalCenter; text: row.r.quantity; size: root.tight ? 17 : 20; font.bold: true; color: row.r.low ? "#F4A6A0" : "#9DDFB4" }
                T { x: row.width - 2 * root.priceCol - 18; width: root.priceCol; horizontalAlignment: Text.AlignRight; anchors.verticalCenter: parent.verticalCenter; text: row.r.wholesale; size: 17; color: "#D9DFE3" }
                T { x: row.width - root.priceCol - 18; width: root.priceCol; horizontalAlignment: Text.AlignRight; anchors.verticalCenter: parent.verticalCenter; text: row.r.retail; size: root.tight ? 17 : 19; font.bold: true; color: "#FFFFFF" }
                MouseArea { id: rowArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: { stockList.forceActiveFocus(); namufarm.select(row.r.id) } onDoubleClicked: namufarm.run("edit", row.r.id) }
            }
        }
        Grip { flick: stockList; visible: stockList.visible && stockList.contentHeight > stockList.height + 1; anchors.right: parent.right; anchors.rightMargin: 5; anchors.top: stockList.top; anchors.bottom: stockList.bottom }
        Column {
            visible: !!root.entryId && root.rows.length === 0
            anchors.centerIn: stockList; width: stockList.width - 40; spacing: 8
            T { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: "등록된 재고가 없습니다"; size: 20; font.bold: true; color: root.ink }
            T { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: "아래 '재고 추가'로 수량과 단가를 넣을 수 있어요"; size: 16; color: root.soft; wrapMode: Text.WordWrap }
        }
        Row {
            id: foot
            visible: !!root.entryId
            x: 18; anchors.bottom: parent.bottom; anchors.bottomMargin: 16
            spacing: 10
            ActBtn { name: "add"; width: Math.max(150 * root.k, textWidth + 40); height: 54 * root.k; tone: "green"; size: 18 }
            ActBtn { name: "edit"; width: Math.max(170 * root.k, textWidth + 40); height: 54 * root.k; size: 18 }
            ActBtn { name: "remove"; width: textWidth + 40; height: 54 * root.k; size: 16; tone: "warn" }
            T { anchors.verticalCenter: parent.verticalCenter; width: Math.max(0, root.rowWidth - x); leftPadding: 6; text: root.busy ? "작업이 끝나면 버튼이 켜집니다" : root.selectedId ? "두 번 클릭해도 수정 창이 열려요" : "수정하려면 재고를 골라주세요"; size: 14; color: root.soft }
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
        property string tone: "plain"       // plain | on | pick | warn | green
        property bool quiet: false
        property real size: 16
        readonly property real textWidth: btnText.implicitWidth
        signal clicked()
        readonly property var face: ({plain: ["#3A424B", "#2A3037", "#5A6672"], green: ["#369664", "#246A47", "#4FB583"],
                                      on: ["#4B5661", "#38424C", "#C7D0D7"],
                                      pick: ["#5B4E2C", "#40371F", "#F0CF7A"], warn: ["#4A2F31", "#382527", "#915D60"]})[tone]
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
            T { id: btnText; anchors.centerIn: parent; text: btn.text; size: btn.size; font.bold: true; color: btn.quiet ? "#8A949D" : btn.tone === "warn" ? "#F6B5AF" : "#FFFFFF" }
        }
        MouseArea { id: btnArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: btn.clicked() }
    }
    component ActBtn: Btn {
        property string name: ""
        readonly property var a: root.actions[name] || ({text: "", enabled: false})
        text: a.text; enabled: a.enabled
        onClicked: namufarm.run(name, root.selectedId)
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
