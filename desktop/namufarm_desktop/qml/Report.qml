// 나무팜 V2 매출 화면 (QML): 기간 합계, 기간별 막대 그래프와 내역.
// 표시 전용: 집계는 app.py의 기존 계산값이며 여기서는 금액을 계산하지 않는다.
import QtQuick

Rectangle {
    id: root
    color: "#15171A"

    // ---- Python에서 채우는 값 ----
    property string total: "0원"
    property string orders: "0"
    property string waiting: "0"
    property string waitingAmount: ""
    property string period: ""
    property string basis: ""
    property var units: []          // [{key,title,on}]
    property var bars: []           // 시간순 [{id,title,amount,count,ratio,tick}]
    property var ticks: []          // [{ratio,title}]
    property int peak: -1           // 가장 큰 막대 번호
    property string chartNote: ""
    property var rows: []           // 최근순 [{id,title,count,amount}]
    property string emptyTitle: ""
    property bool canClear: false
    property bool allPeriod: true
    property bool large: false

    property string picked: ""      // 판매 내역을 보는 기간. 비어 있으면 그래프
    property string pickedTitle: ""
    property var sales: []          // [{id,name,initial,note,total,lines:[{name,spec,count,amount}]}]
    property string salesCount: ""
    property string salesTotal: ""

    property string hoverId: ""
    readonly property real k: large ? 1.12 : 1.0
    readonly property string fontFamily: "Malgun Gothic"
    readonly property color ink: "#F2F4F3"
    readonly property color soft: "#B4BEC6"
    readonly property color accent: "#8F7BE0"
    readonly property bool low: height < 640 * k
    readonly property int sideWidth: Math.round(Math.max(340 * k, Math.min(460 * k, width * 0.3)))

    function tint(c, a) { return Qt.rgba(c.r, c.g, c.b, a) }
    readonly property var blankRow: ({id: "", title: "", count: "", amount: ""})
    // 줄 수만 맞추고 내용은 제자리 갱신한다(스크롤 중 모델 통째 교체는 Qt 강제 종료를 일으켰음).
    ListModel { id: slots }
    onRowsChanged: {
        if (slots.count > rows.length) slots.remove(rows.length, slots.count - rows.length);
        while (slots.count < rows.length) slots.append({slot: 0});
    }

    ListModel { id: saleSlots }
    onSalesChanged: {
        if (saleSlots.count > sales.length) saleSlots.remove(sales.length, saleSlots.count - sales.length);
        while (saleSlots.count < sales.length) saleSlots.append({slot: 0});
    }
    onPickedChanged: saleList.positionViewAtBeginning()

    // ==================== 합계 카드 ====================
    Row {
        id: cards
        x: 6; y: 8; width: parent.width - 12; height: (root.low ? 92 : 122) * root.k
        spacing: 14
        readonly property real small: Math.max(190 * root.k, (width - 28) * 0.24)
        Stat { width: cards.width - 2 * (cards.small + 14); title: "총 매출"; value: root.total; note: root.period; big: true; tone: "#C8B9FC" }
        Stat { width: cards.small; title: "판매완료"; value: root.orders; unit: "건"; note: "내역 보기 →"; tone: "#E6E08A"; link: true; onClicked: namufarm.completed() }
        Stat { width: cards.small; title: "배송 전 입금"; value: root.waiting; unit: "건"; note: root.waitingAmount; tone: "#9DDFB4" }
    }

    // ==================== 그래프 ====================
    Rectangle {
        id: chartCard
        x: 6; anchors.top: cards.bottom; anchors.topMargin: 14
        anchors.bottom: parent.bottom; anchors.bottomMargin: 6
        width: parent.width - root.sideWidth - 26
        radius: 18; color: "#1A1D21"; border.color: "#2C333B"
        T { id: chartTitle; x: 20; y: 20; text: root.picked ? root.pickedTitle + "  판매 내역" : "기간별 매출"; size: 18; font.bold: true; color: root.ink }
        T { anchors.left: chartTitle.right; anchors.leftMargin: 12; anchors.right: unitRow.left; anchors.rightMargin: 12; anchors.verticalCenter: chartTitle.verticalCenter; text: root.picked ? "" : root.chartNote; size: 14; color: root.soft }
        Row {
            id: unitRow
            visible: !root.picked
            anchors.right: parent.right; anchors.rightMargin: 18; y: 14; spacing: 8
            Btn { visible: !root.allPeriod; width: textWidth + 28; height: 38 * root.k; size: 15; text: "전체 기간 보기"; onClicked: namufarm.allPeriod() }
            Repeater {
                model: root.units.length
                Btn {
                    required property int index
                    readonly property var c: root.units[index] || ({key: 0, title: "", on: false})
                    width: textWidth + 30; height: 38 * root.k; size: 15
                    text: c.title; tone: c.on ? "on" : "plain"; onClicked: namufarm.unit(c.key)
                }
            }
        }
        Item {
            id: plot
            visible: root.bars.length > 0 && !root.picked
            anchors.left: parent.left; anchors.leftMargin: 20 + 62 * root.k
            anchors.right: parent.right; anchors.rightMargin: 24
            anchors.top: chartTitle.bottom; anchors.topMargin: 52 * root.k
            anchors.bottom: parent.bottom; anchors.bottomMargin: 46 * root.k
            readonly property real slot: width / Math.max(1, root.bars.length)
            readonly property real barWidth: Math.max(3, Math.min(24 * root.k, slot - 2))
            Repeater {
                model: root.ticks.length
                Item {
                    required property int index
                    readonly property var c: root.ticks[index] || ({ratio: 0, title: ""})
                    y: plot.height * (1 - c.ratio); width: plot.width; height: 1
                    Rectangle { width: parent.width; height: 1; color: c.ratio === 0 ? "#59636C" : "#2E353C" }
                    T { anchors.right: parent.left; anchors.rightMargin: 10; anchors.verticalCenter: parent.verticalCenter; text: c.title; size: 14; color: root.soft }
                }
            }
            Repeater {
                model: root.bars.length
                Item {
                    id: bar
                    required property int index
                    readonly property var c: root.bars[index] || ({id: "", title: "", amount: "", count: "", ratio: 0, tick: ""})
                    readonly property bool hot: c.id !== "" && c.id === root.hoverId
                    x: index * plot.slot; width: plot.slot; height: plot.height
                    Rectangle { visible: bar.hot; anchors.fill: parent; color: "#FFFFFF"; opacity: 0.05 }
                    Item {
                        // 위쪽만 둥글고 바닥은 각진 막대
                        anchors.horizontalCenter: parent.horizontalCenter; anchors.bottom: parent.bottom
                        width: plot.barWidth; height: bar.c.ratio > 0 ? Math.max(3, plot.height * bar.c.ratio) : 0
                        clip: true
                        Rectangle { width: parent.width; height: parent.height + 4; radius: Math.min(4, width / 2); color: bar.hot ? Qt.lighter(root.accent, 1.25) : root.accent }
                    }
                    T {
                        visible: bar.c.tick !== ""
                        anchors.horizontalCenter: parent.horizontalCenter; anchors.top: parent.bottom; anchors.topMargin: 9
                        text: bar.c.tick; size: 14; color: root.soft
                    }
                }
            }
            // 가장 큰 막대만 금액을 직접 적는다.
            T {
                visible: root.peak >= 0 && root.hoverId === ""
                readonly property var c: root.bars[root.peak] || ({amount: "", ratio: 0})
                x: Math.max(0, Math.min(plot.width - width, (root.peak + 0.5) * plot.slot - width / 2))
                y: plot.height * (1 - c.ratio) - height - 6
                text: c.amount; size: 15; font.bold: true; color: root.ink
            }
            MouseArea {
                anchors.fill: parent; anchors.bottomMargin: -30; hoverEnabled: true
                function spot(x) { var c = root.bars[Math.floor(x / plot.slot)]; root.hoverId = c ? c.id : "" }
                onPositionChanged: (mouse) => spot(mouse.x)
                onEntered: spot(mouseX)
                onExited: root.hoverId = ""
                cursorShape: tip.at >= 0 && tip.c.ratio > 0 ? Qt.PointingHandCursor : Qt.ArrowCursor
                onClicked: if (tip.at >= 0 && tip.c.ratio > 0) namufarm.pick(tip.c.id)
            }
            Rectangle {
                id: tip
                readonly property int at: { for (var i = 0; i < root.bars.length; i++) if (root.bars[i].id === root.hoverId) return i; return -1 }
                readonly property var c: root.bars[at] || ({title: "", amount: "", count: "", ratio: 0})
                visible: at >= 0
                width: Math.max(tipTitle.implicitWidth, tipAmount.implicitWidth, tipCount.implicitWidth) + 28; height: tipBody.height + 20
                radius: 11; color: "#2B323A"; border.color: "#67727D"
                x: Math.max(0, Math.min(plot.width - width, (at + 0.5) * plot.slot - width / 2))
                y: Math.max(-44 * root.k, plot.height * (1 - c.ratio) - height - 10)
                Column {
                    id: tipBody
                    x: 14; y: 10; spacing: 2
                    T { id: tipTitle; text: tip.c.title; size: 14; color: root.soft }
                    T { id: tipAmount; text: tip.c.amount; size: 19; font.bold: true; color: "#FFFFFF" }
                    T { id: tipCount; text: tip.c.count; size: 14; color: "#D9DFE3" }
                }
            }
        }
        // ---- 고른 기간의 판매 내역 ----
        Btn { visible: root.picked !== ""; anchors.right: parent.right; anchors.rightMargin: 18; y: 14; width: textWidth + 34; height: 38 * root.k; size: 15; text: "←  그래프 보기"; onClicked: namufarm.pick("") }
        ListView {
            id: saleList
            objectName: "saleList"
            visible: root.picked !== ""
            x: 16; width: parent.width - 36
            anchors.top: chartTitle.bottom; anchors.topMargin: 22
            anchors.bottom: totalBar.top; anchors.bottomMargin: 12
            model: saleSlots; spacing: 10; clip: true
            boundsBehavior: Flickable.StopAtBounds
            delegate: Rectangle {
                id: sale
                required property int index
                readonly property var s: root.sales[index] || ({id: "", name: "", initial: "", note: "", total: "", lines: []})
                width: saleList.width; height: saleBody.height + 26; radius: 14
                color: "#22272C"; border.color: "#36404A"
                Column {
                    id: saleBody
                    x: 16; y: 13; width: parent.width - 32; spacing: 8
                    Item {
                        width: parent.width; height: Math.max(saleFace.height, saleWho.height)
                        Avatar { id: saleFace; side: 42 * root.k; letter: sale.s.initial; tone: "#E6E08A" }
                        Column {
                            id: saleWho
                            anchors.left: saleFace.right; anchors.leftMargin: 12; anchors.right: saleTotal.left; anchors.rightMargin: 12
                            anchors.verticalCenter: parent.verticalCenter; spacing: 2
                            T { width: parent.width; text: sale.s.name; size: 19; font.bold: true; color: root.ink }
                            T { width: parent.width; text: sale.s.note; size: 14; color: root.soft }
                        }
                        T { id: saleTotal; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; text: sale.s.total; size: 21; font.bold: true; color: "#FFFFFF" }
                    }
                    Rectangle { width: parent.width; height: 1; color: "#333B43" }
                    Repeater {
                        model: sale.s.lines.length
                        Item {
                            id: line
                            required property int index
                            readonly property var v: sale.s.lines[index] || ({name: "", spec: "", count: "", amount: ""})
                            readonly property real amountCol: Math.max(amountText.implicitWidth, 128 * root.k)
                            width: saleBody.width; height: 27 * root.k
                            T { id: lineName; width: Math.min(implicitWidth, line.width - line.amountCol - lineCount.width - 24); anchors.verticalCenter: parent.verticalCenter; text: line.v.name; size: 17; font.bold: true; color: line.v.count ? "#CFE3D8" : root.soft }
                            T { anchors.left: lineName.right; anchors.leftMargin: 9; anchors.right: lineCount.left; anchors.rightMargin: 10; anchors.verticalCenter: parent.verticalCenter; text: line.v.spec; size: 14; color: root.soft }
                            T { id: lineCount; anchors.right: parent.right; anchors.rightMargin: line.amountCol; anchors.verticalCenter: parent.verticalCenter; text: line.v.count; size: 15; color: root.soft }
                            T { id: amountText; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; text: line.v.amount; size: 17; font.bold: true; color: root.ink }
                        }
                    }
                }
            }
        }
        Grip { flick: saleList; visible: saleList.visible && saleList.contentHeight > saleList.height + 1; anchors.right: parent.right; anchors.rightMargin: 5; anchors.top: saleList.top; anchors.bottom: saleList.bottom }
        Rectangle {
            id: totalBar
            visible: root.picked !== ""
            x: 16; width: parent.width - 36; height: 62 * root.k
            anchors.bottom: parent.bottom; anchors.bottomMargin: 16
            radius: 14; color: "#2B2840"; border.color: root.tint(root.accent, 0.75)
            T { x: 18; anchors.verticalCenter: parent.verticalCenter; width: parent.width - totalText.width - 54; text: "총  " + root.salesCount; size: 17; font.bold: true; color: "#D9D2F7" }
            T { id: totalText; anchors.right: parent.right; anchors.rightMargin: 18; anchors.verticalCenter: parent.verticalCenter; text: root.salesTotal; size: 26; font.bold: true; color: "#FFFFFF" }
        }
        Column {
            visible: root.bars.length === 0; anchors.centerIn: parent; width: parent.width - 60; spacing: 18
            T { width: parent.width; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap; text: root.emptyTitle; size: 20; font.bold: true; color: root.ink }
            Btn { visible: root.canClear; anchors.horizontalCenter: parent.horizontalCenter; text: "검색 조건 지우고 전체 보기"; size: 16; tone: "on"; width: textWidth + 44; height: 48 * root.k; onClicked: namufarm.clearFilters() }
        }
    }

    // ==================== 기간별 내역 ====================
    Rectangle {
        id: side
        anchors.right: parent.right; anchors.rightMargin: 6
        anchors.top: chartCard.top; anchors.bottom: chartCard.bottom
        width: root.sideWidth
        radius: 18; color: "#1A1D21"; border.color: "#2C333B"
        T { id: sideTitle; x: 20; y: 20; text: "기간별 내역"; size: 18; font.bold: true; color: root.ink }
        T { anchors.right: parent.right; anchors.rightMargin: 20; anchors.verticalCenter: sideTitle.verticalCenter; text: "누르면 판매 내역"; size: 14; color: root.soft }
        ListView {
            id: list
            objectName: "reportList"
            x: 14; width: parent.width - 32
            anchors.top: sideTitle.bottom; anchors.topMargin: 14
            anchors.bottom: basisText.top; anchors.bottomMargin: 12
            model: slots; spacing: 6; clip: true
            boundsBehavior: Flickable.StopAtBounds
            delegate: Rectangle {
                id: row
                required property int index
                readonly property var r: root.rows[index] || root.blankRow
                width: list.width; height: 62 * root.k; radius: 12
                readonly property bool on: r.id !== "" && r.id === root.picked
                color: on ? "#37325A" : r.id !== "" && r.id === root.hoverId ? "#2F3740" : "#22272C"
                border.color: on ? "#C8B9FC" : rowArea.containsMouse ? "#6C7883" : "#2F363E"
                Column {
                    x: 14; anchors.verticalCenter: parent.verticalCenter; spacing: 2
                    width: parent.width - amount.width - 62
                    T { width: parent.width; text: row.r.title; size: 16; font.bold: true; color: root.ink }
                    T { width: parent.width; text: row.r.count; size: 14; color: root.soft }
                }
                T { id: amount; width: Math.min(implicitWidth, row.width * 0.55); anchors.right: parent.right; anchors.rightMargin: 34; anchors.verticalCenter: parent.verticalCenter; text: row.r.amount; size: 18; font.bold: true; color: "#FFFFFF" }
                T { anchors.right: parent.right; anchors.rightMargin: 14; anchors.verticalCenter: parent.verticalCenter; text: "›"; size: 22; color: row.on ? "#FFFFFF" : root.soft }
                MouseArea { id: rowArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onEntered: root.hoverId = row.r.id; onExited: root.hoverId = ""; onClicked: namufarm.pick(row.r.id) }
            }
        }
        Grip { flick: list; visible: list.contentHeight > list.height + 1; anchors.right: parent.right; anchors.rightMargin: 4; anchors.top: list.top; anchors.bottom: list.bottom }
        T { visible: root.rows.length === 0; anchors.centerIn: list; text: "내역이 없습니다"; size: 16; color: root.soft }
        T { id: basisText; x: 20; width: parent.width - 40; anchors.bottom: parent.bottom; anchors.bottomMargin: 16; text: root.basis; size: 14; color: root.soft; wrapMode: Text.WordWrap }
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
    component Stat: Rectangle {
        property string title: ""
        property string value: ""
        property string unit: ""
        property string note: ""
        property color tone: "#FFFFFF"
        property bool big: false
        property bool link: false
        signal clicked()
        height: cards.height; radius: 16
        gradient: Gradient {
            GradientStop { position: 0; color: Qt.tint("#262C33", root.tint(tone, big ? 0.22 : 0.08)) }
            GradientStop { position: 1; color: Qt.tint("#1C2024", root.tint(tone, big ? 0.06 : 0.02)) }
        }
        border.color: root.tint(tone, big ? 0.5 : statArea.containsMouse ? 0.75 : 0.28)
        MouseArea { id: statArea; anchors.fill: parent; enabled: parent.link; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: parent.clicked() }
        T { id: statTitle; x: 20; y: root.low ? 12 : 16; text: title; size: 16; font.bold: true; color: "#D3DADF" }
        T { anchors.right: parent.right; anchors.rightMargin: 18; anchors.verticalCenter: statTitle.verticalCenter; width: Math.min(implicitWidth, parent.width - statTitle.width - 50); text: note; size: 14; color: root.soft }
        Row {
            x: 20; anchors.bottom: parent.bottom; anchors.bottomMargin: root.low ? 9 : 14; spacing: 5
            T { id: statValue; text: value; size: big ? (root.low ? 34 : 44) : (root.low ? 28 : 36); font.bold: true; color: big ? "#FFFFFF" : tone }
            T { anchors.baseline: statValue.baseline; text: unit; size: 16; font.bold: true; color: root.soft }
        }
    }
}
