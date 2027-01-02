// 나무팜 V2 공통 목록 화면 (QML): 견적 작업대 목록·판매관리·고객문의·농원관리·묘목 목록이 함께 쓴다.
// 표시 전용: 선택·거르기·정렬·버튼은 Python의 기존 위젯이 기준이고 여기서는 기존 동작을 호출만 한다.
import QtQuick

Rectangle {
    id: root
    color: "#15171A"

    // ---- Python에서 채우는 값 ----
    property var cards: []          // [{key,title,count,unit,note,tone,on}]
    property var chips: []          // [{key,title,on}]
    property var chips2: []         // 둘째 줄 거르기(묘목 용도)
    property string moreText: "50건 더 보기"
    property var rows: []           // [{id,name,initial,ref,items,amount,date,status,tone,extra}]
    property string selectedId: ""
    property var detail: ({})       // 비어 있으면 선택 없음
    property var actions: ({})      // {open:{text,enabled}, ...}
    property string summary: ""
    property bool allPeriod: true
    property string sortText: ""
    property bool hasMore: false
    property bool rowTrash: false       // 줄마다 휴지통을 두는 목록(견적·농원)
    property bool trashEnabled: false
    property string emptyTitle: ""
    property string emptyHint: ""
    property bool canClear: false       // 검색어·기간 때문에 비었을 수 있는 목록
    property string pickHint: ""
    property color accent: "#F3C377"
    property bool busy: false
    property bool large: false

    readonly property real k: large ? 1.12 : 1.0
    readonly property string fontFamily: "Malgun Gothic"
    readonly property color ink: "#F2F4F3"
    readonly property color soft: "#B4BEC6"
    readonly property bool low: height < 700 * k
    readonly property int detailWidth: Math.round(Math.max(340 * k, Math.min(450 * k, width * 0.29)))
    readonly property int leftWidth: width - detailWidth - 30   // 상세는 오른쪽에서 화면 높이를 모두 쓴다.
    readonly property bool chosenAny: !!detail.name
    readonly property bool slim: !!detail.slim   // 상세가 한 화면에 들어오도록 줄인 배치(판매완료)
    readonly property bool tiny: slim && height < 690 * k
    readonly property int listWidth: listCard.width - 36
    readonly property bool tight: listWidth < 760 * k
    readonly property int nameCol: Math.round(Math.max((tight ? 200 : 260) * k, listWidth * 0.29))
    readonly property int statusCol: Math.round((tight ? 96 : 128) * k)
    readonly property int trashCol: rowTrash ? Math.round(52 * k) : 0
    readonly property int amountCol: Math.round((tight ? 118 : 160) * k) + trashCol

    function tint(c, a) { return Qt.rgba(c.r, c.g, c.b, a) }
    function rowIndex(id) { for (var i = 0; i < rows.length; i++) if (rows[i].id === id) return i; return -1 }
    function move(step) {
        if (!rows.length) return;
        var now = rowIndex(selectedId);
        var next = now < 0 ? 0 : Math.max(0, Math.min(rows.length - 1, now + step));
        namufarm.select(rows[next].id);
        list.positionViewAtIndex(next, ListView.Contain);
    }
    readonly property var blankRow: ({id: "", name: "", initial: "", ref: "", items: "", amount: "", date: "", status: "", tone: "#888888", extra: "", face: ""})
    // 줄 수만 맞추고 내용은 제자리 갱신한다(스크롤 중 모델 통째 교체는 Qt 강제 종료를 일으켰음).
    ListModel { id: slots }
    onRowsChanged: {
        if (slots.count > rows.length) slots.remove(rows.length, slots.count - rows.length);
        while (slots.count < rows.length) slots.append({slot: 0});
    }
    onSelectedIdChanged: { detailFlick.contentY = 0; slimFlick.contentY = 0 }

    // ==================== 단계 카드 ====================
    Row {
        id: cardRow
        x: 6; y: 8
        width: root.leftWidth
        height: root.cards.length ? (root.low ? 76 : 104) * root.k : 0
        spacing: 14
        Repeater {
            model: root.cards.length
            Item {
                id: card
                required property int index
                readonly property var c: root.cards[index] || ({title: "", count: "", unit: "", note: "", tone: "#888888", on: false, key: ""})
                readonly property color tone: c.tone
                readonly property bool hot: cardArea.containsMouse
                width: (cardRow.width - cardRow.spacing * (root.cards.length - 1)) / Math.max(1, root.cards.length)
                height: cardRow.height
                scale: cardArea.pressed ? 0.985 : 1
                Behavior on scale { NumberAnimation { duration: 90 } }
                Rectangle {
                    anchors.fill: parent
                    radius: 16
                    gradient: Gradient {
                        GradientStop { position: 0; color: Qt.tint("#23282E", root.tint(card.tone, card.c.on ? 0.34 : card.hot ? 0.2 : 0.11)) }
                        GradientStop { position: 1; color: Qt.tint("#1B1F23", root.tint(card.tone, card.c.on ? 0.16 : 0.03)) }
                    }
                    border.width: card.c.on ? 2 : 1
                    border.color: card.c.on ? card.tone : root.tint(card.tone, card.hot ? 0.7 : 0.32)
                }
                T { x: 18; y: root.low ? 11 : 15; width: parent.width - 36; text: card.c.title; size: 16; font.bold: true; color: card.c.on ? "#FFFFFF" : "#D3DADF" }
                Row {
                    x: 18; anchors.bottom: parent.bottom; anchors.bottomMargin: root.low ? 7 : 11
                    spacing: 5
                    T { id: cardCount; text: card.c.count; size: root.low ? 25 : 34; font.bold: true; color: card.tone }
                    T { anchors.baseline: cardCount.baseline; text: card.c.unit; size: 16; font.bold: true; color: root.soft }
                }
                T {
                    anchors.right: parent.right; anchors.rightMargin: 18
                    anchors.bottom: parent.bottom; anchors.bottomMargin: root.low ? 13 : 19
                    width: Math.min(implicitWidth, parent.width - 110 * root.k)
                    horizontalAlignment: Text.AlignRight
                    visible: card.width > 200 * root.k
                    text: card.c.note; size: 14; color: root.soft
                }
                MouseArea { id: cardArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: namufarm.filter(card.c.key) }
            }
        }
    }

    // ==================== 요약 줄 ====================
    Item {
        id: info
        x: 6; anchors.top: cardRow.bottom; anchors.topMargin: root.cards.length ? 10 : 0
        width: root.leftWidth; height: (root.chips2.length ? 82 : 36) * root.k
        Row {
            id: infoLeft
            height: 36 * root.k
            spacing: 8
            Repeater {
                model: root.chips.length
                Btn {
                    required property int index
                    readonly property var c: root.chips[index] || ({key: "", title: "", on: false})
                    height: infoLeft.height; width: Math.min(textWidth + 30, root.chips.length > 8 ? (info.width - 8 * 13) / 14 : 9999)
                    text: c.title; size: 15; tone: c.on ? "on" : "plain"
                    onClicked: namufarm.filter(c.key)
                }
            }
        }
        Row {
            id: infoSecond
            visible: root.chips2.length > 0
            y: 46 * root.k; height: 36 * root.k
            spacing: 8
            Repeater {
                model: root.chips2.length
                Btn {
                    required property int index
                    readonly property var c: root.chips2[index] || ({key: "", title: "", on: false})
                    height: infoSecond.height; width: textWidth + 26
                    text: c.title; size: 15; tone: c.on ? "on" : "plain"
                    onClicked: namufarm.filter(c.key)
                }
            }
        }
        Row {
            id: infoRight
            anchors.right: parent.right
            height: 36 * root.k
            spacing: 8
            Btn { visible: !root.allPeriod; height: parent.height; width: textWidth + 30; text: "전체 기간 보기"; size: 15; onClicked: namufarm.act("allPeriod") }
            Btn { visible: root.sortText !== ""; height: parent.height; width: textWidth + 30; text: root.sortText; size: 15; onClicked: namufarm.act("sort") }
        }
        T {
            anchors.left: root.chips2.length ? infoSecond.right : infoLeft.right; anchors.leftMargin: root.chips.length ? 14 : 4
            anchors.right: root.chips2.length ? parent.right : infoRight.left; anchors.rightMargin: root.chips2.length ? 0 : 12
            y: (root.chips2.length ? 46 * root.k : 0) + (36 * root.k - height) / 2
            text: root.summary; size: 14; color: root.soft
        }
    }

    Item {
        anchors.fill: parent

        // ==================== 목록 ====================
        Rectangle {
            id: listCard
            anchors.top: parent.top; anchors.topMargin: info.y + info.height + 10
            anchors.bottom: parent.bottom; anchors.bottomMargin: 6
            x: 6; width: root.leftWidth
            radius: 18
            color: "#1A1D21"
            border.color: "#2C333B"
            ListView {
                id: list
                objectName: "pageList"
                x: 18; y: 16
                width: root.listWidth
                height: parent.height - 30
                model: slots
                spacing: 10
                clip: true
                focus: true
                boundsBehavior: Flickable.StopAtBounds
                cacheBuffer: 400
                Keys.onUpPressed: root.move(-1)
                Keys.onDownPressed: root.move(1)
                Keys.onReturnPressed: if (root.selectedId) namufarm.run("open", root.selectedId)
                Keys.onEnterPressed: if (root.selectedId) namufarm.run("open", root.selectedId)
                footer: Item {
                    width: list.width; height: root.hasMore ? 62 * root.k : 0
                    Btn { visible: root.hasMore; anchors.horizontalCenter: parent.horizontalCenter; y: 12; width: 180 * root.k; height: 44 * root.k; text: root.moreText; size: 16; onClicked: namufarm.act("more") }
                }
                delegate: Item {
                    id: row
                    required property int index
                    readonly property var r: root.rows[index] || root.blankRow
                    readonly property color tone: r.tone
                    readonly property bool chosen: r.id === root.selectedId
                    readonly property bool hot: area.containsMouse
                    width: list.width; height: 80 * root.k
                    Rectangle {
                        anchors.fill: parent
                        radius: 14
                        gradient: Gradient {
                            orientation: Gradient.Horizontal
                            GradientStop { position: 0; color: row.chosen ? Qt.tint("#22272C", root.tint(root.accent, 0.24)) : row.hot ? "#2A3037" : "#22272C" }
                            GradientStop { position: 1; color: row.chosen ? Qt.tint("#1E2226", root.tint(root.accent, 0.1)) : row.hot ? "#242A30" : "#1E2226" }
                        }
                        border.color: row.chosen ? root.accent : row.hot ? "#56616C" : "#2F363E"
                    }
                    Rectangle { x: 1; anchors.verticalCenter: parent.verticalCenter; width: 4; height: parent.height - 30; radius: 2; color: row.tone }
                    Avatar {
                        id: face
                        visible: !root.tight
                        x: 18; anchors.verticalCenter: parent.verticalCenter
                        side: 44 * root.k; letter: row.r.initial; tone: row.r.face || root.accent
                    }
                    Column {
                        x: face.visible ? face.x + face.width + 14 : 18
                        width: root.nameCol - x - 10
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 4
                        T { width: parent.width; text: row.r.name; size: 19; font.bold: true; color: root.ink }
                        T { width: parent.width; text: row.r.ref; size: 14; color: root.soft }
                    }
                    Column {
                        x: root.nameCol
                        width: Math.max(0, list.width - x - root.statusCol - root.amountCol - 20)
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 4
                        T { width: parent.width; text: row.r.items; size: 17; font.bold: true; color: "#CFE3D8" }
                        T { width: parent.width; text: row.r.extra || row.r.date; size: 14; font.bold: row.r.extra !== ""; color: row.r.extra ? "#F5D08A" : root.soft }
                    }
                    Item {
                        x: list.width - root.statusCol - root.amountCol - 14
                        width: root.statusCol; height: parent.height
                        Tag { anchors.centerIn: parent; text: row.r.status; fore: row.tone; back: root.tint(row.tone, 0.17) }
                    }
                    T {
                        x: list.width - root.amountCol - 14; width: root.amountCol - root.trashCol - 4
                        anchors.verticalCenter: parent.verticalCenter
                        horizontalAlignment: Text.AlignRight
                        text: row.r.amount; size: root.tight ? 17 : 20; font.bold: true; color: root.ink
                    }
                    MouseArea {
                        id: area
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: { list.forceActiveFocus(); namufarm.select(row.r.id) }
                        onDoubleClicked: namufarm.run("open", row.r.id)
                    }
                    TrashBtn {
                        visible: root.rowTrash
                        anchors.right: parent.right; anchors.rightMargin: 14
                        anchors.verticalCenter: parent.verticalCenter
                        enabled: root.trashEnabled
                        onClicked: namufarm.run("remove", row.r.id)
                    }
                }
            }
            Grip { flick: list; anchors.right: parent.right; anchors.rightMargin: 5; anchors.top: list.top; anchors.bottom: list.bottom }
            Column {
                visible: root.rows.length === 0
                anchors.centerIn: parent
                width: parent.width - 60
                spacing: 10
                T { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: root.emptyTitle; size: 20; font.bold: true; color: root.ink; wrapMode: Text.WordWrap }
                T { visible: text !== ""; width: parent.width; horizontalAlignment: Text.AlignHCenter; text: root.emptyHint; size: 16; color: root.soft; wrapMode: Text.WordWrap }
                Item { visible: root.canClear; width: 1; height: 6 }
                Btn { visible: root.canClear; anchors.horizontalCenter: parent.horizontalCenter; text: "검색 조건 지우고 전체 보기"; size: 16; tone: "on"; width: textWidth + 44; height: 48 * root.k; onClicked: namufarm.act("clearFilters") }
            }
        }

        // ==================== 상세 ====================
        Item {
            id: pane
            readonly property color tone: root.detail.tone || root.accent
            anchors.right: parent.right; anchors.rightMargin: 6
            anchors.top: parent.top; anchors.topMargin: 8
            anchors.bottom: parent.bottom; anchors.bottomMargin: 6
            width: root.detailWidth
            Rectangle { anchors.fill: parent; radius: 18; color: "#1A1D21"; border.color: root.chosenAny ? root.tint(root.accent, 0.4) : "#2C333B" }
            Column {
                visible: !root.chosenAny
                anchors.centerIn: parent
                width: parent.width - 48
                spacing: 10
                T { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: "목록에서 선택해주세요"; size: 20; font.bold: true; color: root.ink }
                T { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: root.pickHint; size: 16; color: root.soft; wrapMode: Text.WordWrap }
            }
            Flickable {
                id: detailFlick
                visible: root.chosenAny
                anchors.fill: parent
                anchors.margins: 14
                anchors.bottomMargin: footer.height + 24
                contentHeight: body.height
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                Column {
                    id: body
                    width: !root.slim && detailFlick.contentHeight > detailFlick.height + 1 ? detailFlick.width - 8 : detailFlick.width
                    spacing: 10
                    Rectangle {
                        id: heroCard
                        width: parent.width; height: hero.height + 26
                        radius: 16
                        gradient: Gradient {
                            GradientStop { position: 0; color: Qt.tint("#262C33", root.tint(root.accent, 0.2)) }
                            GradientStop { position: 1; color: Qt.tint("#1D2126", root.tint(root.accent, 0.05)) }
                        }
                        border.color: root.tint(root.accent, 0.5)
                        Column {
                            id: hero
                            x: 16; y: 13; width: parent.width - 32
                            spacing: 9
                            Item {
                                width: parent.width; height: Math.max(heroFace.height, heroText.height)
                                Avatar { id: heroFace; side: (root.slim ? 42 : 50) * root.k; letter: root.detail.initial || ""; tone: root.detail.face || root.accent }
                                Column {
                                    id: heroText
                                    anchors.left: heroFace.right; anchors.leftMargin: 13
                                    anchors.right: parent.right; anchors.verticalCenter: heroFace.verticalCenter
                                    spacing: 5
                                    T { width: parent.width; text: root.detail.name || ""; size: 22; font.bold: true; color: "#FFFFFF"; wrapMode: Text.Wrap; maximumLineCount: 2 }
                                    Tag { visible: !root.slim; text: root.detail.status || ""; fore: pane.tone; back: root.tint(pane.tone, 0.2) }
                                }
                            }
                            T { visible: text !== ""; width: parent.width; text: root.detail.ref || ""; size: 14; color: "#CBD3D9"; wrapMode: Text.Wrap }
                            Item {
                                visible: !root.detail.noPhone
                                width: parent.width; height: (root.tiny ? 36 : 42) * root.k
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
                    // 진행 단계 (판매)
                    Row {
                        id: steps
                        readonly property var s: root.detail.steps || []
                        visible: s.length > 0
                        width: parent.width; height: 54 * root.k
                        Repeater {
                            model: steps.s.length
                            Item {
                                id: step
                                required property int index
                                readonly property var v: steps.s[index] || ({title: "", state: "todo"})
                                width: steps.width / Math.max(1, steps.s.length); height: steps.height
                                Rectangle { visible: step.index > 0; x: 0; y: 13 * root.k; width: parent.width / 2 - 15 * root.k; height: 2; color: step.v.state === "todo" ? "#3A424B" : "#5E9C78" }
                                Rectangle { visible: step.index < steps.s.length - 1; x: parent.width / 2 + 15 * root.k; y: 13 * root.k; width: parent.width - x; height: 2; color: step.v.state === "done" ? "#5E9C78" : "#3A424B" }
                                Rectangle {
                                    anchors.horizontalCenter: parent.horizontalCenter; y: 1
                                    width: 26 * root.k; height: width; radius: width / 2
                                    color: step.v.state === "done" ? "#276B49" : step.v.state === "now" ? pane.tone : "#22272C"
                                    border.color: step.v.state === "todo" ? "#4A545E" : step.v.state === "now" ? pane.tone : "#5E9C78"
                                    T { anchors.centerIn: parent; text: step.v.state === "done" ? "✓" : step.index + 1; size: 14; font.bold: true; color: step.v.state === "now" ? "#15171A" : step.v.state === "done" ? "#FFFFFF" : root.soft }
                                }
                                T { anchors.horizontalCenter: parent.horizontalCenter; anchors.bottom: parent.bottom; text: step.v.title; size: 14; font.bold: step.v.state === "now"; color: step.v.state === "now" ? pane.tone : root.soft }
                            }
                        }
                    }
                    Rectangle {
                        visible: !!root.detail.warn
                        width: parent.width; height: warnText.height + 18; radius: 11
                        color: "#3B2D1C"; border.color: "#8A6330"
                        T { id: warnText; x: 13; y: 9; width: parent.width - 26; text: root.detail.warn || ""; size: 15; font.bold: true; color: "#F5D08A"; wrapMode: Text.WordWrap }
                    }
                    Section {
                        // 묘목이 많으면 상세 전체가 아니라 이 목록 안에서만 스크롤한다.
                        id: slimItems
                        visible: root.slim && (root.detail.items || []).length > 0
                        title: "주문 묘목"; side: root.detail.kinds || ""; tone: "#9DDFB4"
                        readonly property real room: detailFlick.height - heroCard.height - infoSection.height - 2 * body.spacing - 58 * root.k
                        Item {
                            width: parent.width
                            height: Math.min(slimColumn.height, Math.max((root.tiny ? 31 : 58) * root.k, slimItems.room))
                            Flickable {
                                id: slimFlick
                                anchors.fill: parent
                                contentHeight: slimColumn.height
                                clip: true
                                boundsBehavior: Flickable.StopAtBounds
                                interactive: contentHeight > height + 1
                                Column {
                                    id: slimColumn
                                    width: slimFlick.width - (slimColumn.height > slimItems.room + 1 ? 12 : 0)
                                    spacing: 3
                                    Repeater {
                                        model: root.slim ? root.detail.items || [] : []
                                        Item {
                                            required property var modelData
                                            width: slimColumn.width; height: slimName.height + 5
                                            Flow {
                                                id: slimName
                                                anchors.left: parent.left; anchors.right: slimQty.left; anchors.rightMargin: 10; anchors.verticalCenter: parent.verticalCenter
                                                spacing: 8
                                                T { width: Math.min(implicitWidth, slimName.width); text: modelData.name; size: 17; font.bold: true; color: root.ink }
                                                T { visible: text !== ""; width: Math.min(implicitWidth, slimName.width); height: 23 * root.k; verticalAlignment: Text.AlignVCenter; text: modelData.spec; size: 14; color: root.soft }
                                            }
                                            T { id: slimQty; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; text: modelData.quantity; size: 17; font.bold: true; color: "#FFFFFF" }
                                        }
                                    }
                                }
                            }
                            Grip { flick: slimFlick; anchors.right: parent.right; anchors.rightMargin: -8; anchors.top: parent.top; anchors.bottom: parent.bottom }
                        }
                    }
                    Section {
                        visible: !root.slim && (root.detail.items || []).length > 0
                        title: root.detail.itemsTitle || "주문 묘목"; side: root.detail.kinds || ""; tone: "#9DDFB4"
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
                        id: infoSection
                        visible: (root.detail.info || []).length > 0
                        title: root.detail.infoTitle || ""; tone: root.accent
                        Repeater {
                            model: (root.detail.info || []).filter(row => !(root.tiny && row[3]))   // 좁으면 덜 중요한 줄은 뺀다.
                            Item {
                                required property var modelData
                                width: parent.width; height: Math.max(25 * root.k, infoValue.height + 2)
                                T { id: infoCaption; width: 84 * root.k; text: modelData[0]; size: 15; color: root.soft }
                                Pick {
                                    id: infoValue
                                    anchors.left: infoCaption.right; anchors.right: parent.right
                                    text: modelData[1]; wrapMode: TextEdit.Wrap
                                    font.pixelSize: (modelData[2] ? 20 : 16) * root.k; font.bold: true
                                    color: modelData[2] ? "#9DDFB4" : root.ink
                                }
                            }
                        }
                    }
                    Section {
                        visible: !!root.detail.note
                        title: root.detail.noteTitle || ""; tone: "#F1CD8D"
                        Pick { width: parent.width; text: root.detail.note || ""; wrapMode: TextEdit.Wrap; font.pixelSize: (root.detail.noteBig ? 18 : 16) * root.k; color: "#F6E7C8" }
                    }
                    Section {
                        visible: !!root.detail.note2
                        title: root.detail.note2Title || ""; tone: "#A5C9FA"
                        Pick { width: parent.width; text: root.detail.note2 || ""; wrapMode: TextEdit.Wrap; font.pixelSize: 16 * root.k; color: "#DCE8F7" }
                    }
                }
            }
            Grip { flick: detailFlick; visible: root.chosenAny && detailFlick.contentHeight > detailFlick.height + 1; anchors.right: parent.right; anchors.rightMargin: 4; anchors.top: detailFlick.top; anchors.bottom: detailFlick.bottom }

            Column {
                id: footer
                visible: root.chosenAny
                anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom
                anchors.margins: 14
                spacing: 8
                Row {
                    id: extras
                    readonly property bool removing: !!root.actions.remove && !root.rowTrash
                    readonly property int count: (root.actions.edit ? 1 : 0) + (root.actions.document ? 1 : 0) + (removing ? 1 : 0)
                    readonly property real cell: (width - 8 * (count - 1)) / Math.max(1, count)
                    width: parent.width; spacing: 8
                    visible: count > 0 && !root.slim
                    ActBtn { name: "edit"; visible: !!root.actions.edit; width: extras.cell; height: 46 * root.k; size: 15 }
                    ActBtn { name: "document"; visible: !!root.actions.document; width: extras.cell; height: 46 * root.k; size: 15 }
                    ActBtn { name: "remove"; visible: extras.removing; width: extras.cell; height: 46 * root.k; size: 15; tone: "red" }
                }
                Row {
                    width: parent.width; spacing: 8
                    ActBtn { id: slimDocument; name: "document"; visible: root.slim && !!root.actions.document; width: parent.width * 0.36; height: mainAction.height; size: 15 }
                    ActBtn { id: mainAction; name: "primary"; width: parent.width - (slimDocument.visible ? slimDocument.width + 8 : 0); height: (root.tiny ? 46 : root.slim ? 54 : 60) * root.k; tone: "green"; size: root.slim ? 18 : 20 }
                }
            }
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
        property string tone: "plain"       // plain | on | green
        property real size: 16
        readonly property real textWidth: btnText.implicitWidth
        signal clicked()
        readonly property var face: ({plain: ["#3A424B", "#2A3037", "#5A6672"], green: ["#369664", "#246A47", "#4FB583"],
                                      on: ["#4B5661", "#38424C", "#C7D0D7"], red: ["#482E30", "#372527", "#915D60"]})[tone]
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
            T { id: btnText; anchors.centerIn: parent; text: btn.text; size: btn.size; font.bold: true; color: btn.tone === "red" ? "#F6B5AF" : "#FFFFFF" }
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
