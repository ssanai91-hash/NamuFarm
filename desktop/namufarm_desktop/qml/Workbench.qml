// 나무팜 V2 견적 작업대 (QML 시범 화면 3단계)
// 값의 기준은 뒤에 숨겨 둔 기존 입력칸이다. 여기서 친 글자는 곧바로 기존 입력칸에 넣고,
// 계산·검증·저장·발송·확인창은 모두 기존 버튼과 함수가 처리한다.
import QtQuick
import QtQuick.Layouts

Rectangle {
    id: root
    color: "#15171A"

    // ---- Python에서 채우는 값 ----
    // edit: 작성, items: 확정견적의 묘목정보 수정, confirmed: 확정견적 확인(품목·택배비 읽기 전용)
    property string mode: "edit"
    readonly property bool locked: mode === "confirmed"
    property string addText: "+  묘목 추가"
    property bool noteLocked: false
    property bool canSaveNote: false
    property string badge: ""
    property var head: ({title: "", name: "", initial: "", reference: "", saveText: "", phone: ""})
    property var info: []          // 읽기 전용 고객 정보 [[제목, 값, 강조]]
    property var fields: []        // 직접 작성일 때 입력칸 [{key,title,hint,value,max}]
    property var doc: ({formal: "", requested: false, file: "", generate: "", preview: false, ready: false})
    property var rows: []          // [{species,spec,quantity,price,amount}]
    property var ship: ({prepaid: false, fee: ""})
    property string itemCount: ""
    property bool canAdd: true
    property bool hasOriginal: false   // 접수된 요청만 고객 원문이 있다
    property string original: ""
    property string note: ""
    property var total: ({text: "", detail: "", freight: "", prepaid: false, invalid: false})
    property var sms: ({status: "", state: "idle", enabled: false})
    property var mail: ({status: "", state: "idle", enabled: false})
    property var done: ({text: "견적완료", enabled: false, hint: ""})
    property bool canSave: true
    property bool large: false

    readonly property real k: large ? 1.1 : 1.0
    readonly property string fontFamily: "Malgun Gothic"
    readonly property color amber: "#F3C377"
    readonly property color ink: "#F2F4F3"
    readonly property color soft: "#B4BEC6"
    readonly property bool low: height < 860 * k        // 낮은 창
    readonly property bool tight: width < 1320 * k       // 좁은 창
    readonly property bool slim: width < 1120 * k        // 아주 좁은 창
    readonly property int rowH: Math.round((low ? 56 : 64) * k)

    // 한글 조합 중인 글자를 확정하고 입력칸에서 나온 뒤 동작한다.
    function settle() { Qt.inputMethod.commit(); root.forceActiveFocus() }
    function act(name) { settle(); namufarm.act(name) }
    function focusRow(i) {
        var cell = itemRepeater.itemAt(i);
        if (!cell) return;
        itemFlick.contentY = Math.max(0, itemFlick.contentHeight - itemFlick.height);
        cell.focusName();
    }
    function focusFee() { feeBox.focusInput() }
    function focusFirst() { if (fields.length && fieldRepeater.itemAt(0)) fieldRepeater.itemAt(0).focusInput() }

    // 줄 수만 맞추고 내용은 rows[index]로 제자리 갱신한다(모델 통째 교체 금지: 입력 중인 칸이 사라짐).
    ListModel { id: slots }
    ListModel { id: fieldSlots }
    onRowsChanged: {
        if (slots.count > rows.length) slots.remove(rows.length, slots.count - rows.length);
        while (slots.count < rows.length) slots.append({slot: 0});
    }
    onFieldsChanged: { while (fieldSlots.count < fields.length) fieldSlots.append({slot: 0}) }
    readonly property var blankRow: ({species: "", spec: "", quantity: "", price: "", amount: ""})
    readonly property var blankField: ({key: "", title: "", hint: "", value: "", max: 100})

    // ==================== 머리띠 ====================
    Rectangle {
        id: header
        width: parent.width
        height: (root.low ? 62 : 74) * root.k
        gradient: Gradient {
            GradientStop { position: 0; color: "#1E2126" }
            GradientStop { position: 1; color: "#181A1E" }
        }
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 2; color: "#8A6330" }
        Rectangle {
            id: chip
            x: 20; anchors.verticalCenter: parent.verticalCenter
            width: chipText.implicitWidth + 32; height: 42 * root.k; radius: 12
            gradient: Gradient {
                GradientStop { position: 0; color: "#A87330" }
                GradientStop { position: 1; color: "#7D531D" }
            }
            border.color: "#D39A4C"
            T { id: chipText; anchors.centerIn: parent; text: root.head.title; size: 17; font.bold: true; color: "#FFFFFF" }
        }
        T {
            id: headName
            anchors.left: chip.right; anchors.leftMargin: 18
            anchors.verticalCenter: parent.verticalCenter
            width: Math.min(implicitWidth, root.width * 0.3)
            text: root.head.name; size: 24; font.bold: true; color: root.ink
        }
        Tag {
            id: headBadge
            visible: root.badge !== ""
            anchors.left: headName.right; anchors.leftMargin: 14; anchors.verticalCenter: parent.verticalCenter
            text: root.badge; fore: "#9DDFB4"; back: "#24452F"; size: 15
        }
        T {
            anchors.left: headBadge.visible ? headBadge.right : headName.right; anchors.leftMargin: 14
            anchors.right: headRight.left; anchors.rightMargin: 14
            anchors.verticalCenter: parent.verticalCenter
            text: root.head.reference; size: 15; color: root.soft
        }
        Row {
            id: headRight
            anchors.right: parent.right; anchors.rightMargin: 18
            anchors.verticalCenter: parent.verticalCenter
            spacing: 12
            Btn { width: 44 * root.k; height: 44 * root.k; text: "✕"; size: 17; onClicked: root.act("close") }
        }
    }

    // ==================== 왼쪽: 고객·공식견적서 ====================
    Flickable {
        id: rail
        x: 18
        anchors.top: header.bottom; anchors.topMargin: 16
        anchors.bottom: footer.top; anchors.bottomMargin: 14
        width: Math.round((root.slim ? 244 : root.tight ? 300 : 360) * root.k)
        contentHeight: railColumn.height
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        Column {
            id: railColumn
            width: rail.contentHeight > rail.height + 1 ? rail.width - 12 : rail.width
            spacing: 14
            Rectangle {
                width: parent.width
                height: customer.height + 34
                radius: 16
                gradient: Gradient {
                    GradientStop { position: 0; color: "#2B3A4E" }
                    GradientStop { position: 0.45; color: "#20262E" }
                    GradientStop { position: 1; color: "#1D2126" }
                }
                border.color: "#45607F"
                Column {
                    id: customer
                    x: 17; y: 17
                    width: parent.width - 34
                    spacing: 13
                    Row {
                        spacing: 12
                        Rectangle {
                            width: 46 * root.k; height: width; radius: 15
                            gradient: Gradient {
                                GradientStop { position: 0; color: "#5C93DD" }
                                GradientStop { position: 1; color: "#3B69A8" }
                            }
                            border.color: "#9CC4FA"
                            T { anchors.centerIn: parent; text: root.head.initial; size: 20; font.bold: true; color: "#FFFFFF" }
                        }
                        T { anchors.verticalCenter: parent.verticalCenter; text: "고객 정보"; size: 18; font.bold: true; color: "#C4DAF7" }
                    }
                    // 연락처 (접수된 요청)
                    Rectangle {
                        visible: root.fields.length === 0
                        width: parent.width; height: 62 * root.k; radius: 12
                        color: "#1B2735"; border.color: "#4B6F9C"
                        Pick {
                            x: 14; anchors.verticalCenter: parent.verticalCenter
                            text: root.head.phone || "연락처 없음"
                            font.pixelSize: (root.slim ? 15 : root.tight ? 18 : 22) * root.k; font.bold: true; color: "#FFFFFF"
                        }
                        Btn {
                            id: copy
                            property bool done: false
                            anchors.right: parent.right; anchors.rightMargin: 9; anchors.verticalCenter: parent.verticalCenter
                            width: (root.slim ? 58 : 74) * root.k; height: 42 * root.k
                            tone: "blue"; enabled: root.head.phone !== ""
                            text: done ? "복사됨" : "복사"; size: 15
                            onClicked: { namufarm.act("copy"); done = true; copyTimer.restart() }
                            Timer { id: copyTimer; interval: 1500; onTriggered: copy.done = false }
                        }
                    }
                    Repeater {
                        model: root.info
                        Item {
                            required property var modelData
                            width: customer.width
                            height: Math.max(24 * root.k, infoValue.height)
                            T { id: infoTitle; width: 82 * root.k; text: modelData[0]; size: 15; color: root.soft }
                            Pick {
                                id: infoValue
                                anchors.left: infoTitle.right; anchors.right: parent.right
                                text: modelData[1]; wrapMode: TextEdit.Wrap
                                font.pixelSize: 16 * root.k; font.bold: true
                                color: modelData[2] ? "#F5D08A" : root.ink
                            }
                        }
                    }
                    // 직접 작성: 고객 입력칸
                    Repeater {
                        id: fieldRepeater
                        model: fieldSlots
                        Column {
                            id: fieldCell
                            required property int index
                            readonly property var f: root.fields[index] || root.blankField
                            function focusInput() { fieldBox.focusInput() }
                            width: customer.width
                            spacing: 5
                            T { text: fieldCell.f.title; size: 15; font.bold: true; color: "#C4DAF7" }
                            Box {
                                id: fieldBox
                                width: parent.width; height: 44 * root.k
                                value: fieldCell.f.value; hint: fieldCell.f.hint; max: fieldCell.f.max
                                onEdited: (v) => namufarm.setField(fieldCell.f.key, v)
                            }
                        }
                    }
                }
            }
            Rectangle {
                width: parent.width
                height: docColumn.height + 32
                radius: 16
                color: "#1E2226"
                border.color: "#5D4C31"
                Column {
                    id: docColumn
                    x: 16; y: 16
                    width: parent.width - 32
                    spacing: 11
                    Item {
                        width: parent.width; height: docTitle.height
                        Rectangle { anchors.verticalCenter: parent.verticalCenter; width: 4; height: docTitle.height - 6; radius: 2; color: root.amber }
                        T { id: docTitle; x: 12; text: "공식견적서"; size: 17; font.bold: true; color: root.amber }
                        Tag { anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; text: root.doc.formal; fore: root.doc.requested ? "#B5D3FC" : root.soft; back: root.doc.requested ? "#28405F" : "#2A2F35" }
                    }
                    Row {
                        spacing: 8
                        Btn { width: (docColumn.width - 8) * 0.62; height: 48 * root.k; tone: "amber"; text: root.doc.generate; size: 15; onClicked: root.act("generate") }
                        Btn { width: (docColumn.width - 8) * 0.38; height: 48 * root.k; text: "미리보기"; size: 15; enabled: root.doc.preview; onClicked: root.act("preview") }
                    }
                    Rectangle {
                        width: parent.width; height: fileText.height + 22
                        radius: 11
                        color: root.doc.ready ? "#1F3328" : "#1A1D21"
                        border.width: root.doc.ready ? 2 : 1; border.color: root.doc.ready ? "#5FAE82" : "#434C56"
                        T {
                            id: fileText
                            x: 13; anchors.verticalCenter: parent.verticalCenter; width: parent.width - 26
                            text: root.doc.ready ? root.doc.file.replace("_공식", "_\n공식") : root.doc.file   // 번호와 문서 이름을 두 줄로
                            size: root.doc.ready ? 18 : 15; font.bold: true; lineHeight: 1.1
                            color: root.doc.ready ? "#D2F2DE" : root.soft; wrapMode: Text.WrapAnywhere
                        }
                    }
                }
            }
        }
    }
    Grip { flick: rail; anchors.right: rail.right; anchors.top: rail.top; anchors.bottom: rail.bottom }

    // ==================== 오른쪽: 품목 + 요청사항 ====================
    Flickable {
        id: work
        anchors.left: rail.right; anchors.leftMargin: 18
        anchors.right: parent.right; anchors.rightMargin: 18
        anchors.top: rail.top; anchors.bottom: rail.bottom
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        // 목록은 최대 6줄, 창이 낮으면 줄여서 아래 요청사항을 항상 보이게 한다. 아주 낮은 창만 전체 스크롤.
        readonly property int chrome: bandHead.height + columnHead.height + shipBar.height + 2
        readonly property int noteMin: (root.low ? 112 : 142) * root.k
        readonly property int listH: Math.max(3 * root.rowH, Math.min(6 * root.rowH, height - chrome - noteMin - 14))
        readonly property int noteH: Math.max(noteMin, Math.min(210 * root.k, height - chrome - listH - 14))
        contentHeight: chrome + listH + 14 + noteH

        Rectangle {
            id: itemCard
            width: work.width
            height: work.chrome + work.listH
            radius: 16
            color: "#1E2125"
            border.color: "#7B6241"

            Rectangle {
                id: bandHead
                x: 1; y: 1
                width: parent.width - 2; height: (root.low ? 54 : 62) * root.k
                radius: 15
                gradient: Gradient {
                    GradientStop { position: 0; color: "#49361F" }
                    GradientStop { position: 1; color: "#30271C" }
                }
                T { id: bandTitle; x: 20; anchors.verticalCenter: parent.verticalCenter; text: "견적 품목"; size: 20; font.bold: true; color: root.amber }
                Tag { visible: root.itemCount !== ""; anchors.left: bandTitle.right; anchors.leftMargin: 12; anchors.verticalCenter: parent.verticalCenter; text: root.itemCount; fore: "#FBE3B8"; back: "#5E4522"; size: 15 }
                Btn {
                    anchors.right: parent.right; anchors.rightMargin: 12; anchors.verticalCenter: parent.verticalCenter
                    width: 138 * root.k; height: 42 * root.k; tone: "amber"; text: root.addText; size: 16
                    enabled: root.canAdd
                    onClicked: root.act("add")
                }
            }
            // 열 폭
            QtObject {
                id: col
                readonly property int pad: 14
                readonly property int no: 42 * root.k
                readonly property int qty: (root.tight ? 74 : 96) * root.k
                readonly property int step: root.tight || root.locked ? 0 : 42 * root.k
                readonly property int price: (root.tight ? 104 : 118) * root.k + 2 * step
                readonly property int amount: (root.tight ? 108 : 136) * root.k
                readonly property int del: root.locked ? 0 : 46 * root.k
                readonly property int free: itemCard.width - 2 * pad - no - qty - price - amount - del - 58
                readonly property int name: Math.round(free * 0.56)
                readonly property int spec: free - name
            }
            Row {
                id: columnHead
                x: col.pad; anchors.top: bandHead.bottom
                height: 36 * root.k
                spacing: 10
                Repeater {
                    model: [["순번", col.no, 1], ["묘목명", col.name, 0], ["규격", col.spec, 0], ["수량", col.qty, 1],
                            ["판매 단가", col.price, 1], ["판매 금액", col.amount, 2]]
                    T {
                        required property var modelData
                        width: modelData[1]; height: columnHead.height
                        verticalAlignment: Text.AlignVCenter
                        horizontalAlignment: modelData[2] === 1 ? Text.AlignHCenter : modelData[2] === 2 ? Text.AlignRight : Text.AlignLeft
                        text: modelData[0]; size: 15; font.bold: true; color: "#D9BE8E"
                    }
                }
            }
            Flickable {
                id: itemFlick
                objectName: "itemFlick"
                anchors.top: columnHead.bottom
                x: 1; width: parent.width - 2; height: work.listH
                contentHeight: itemColumn.height
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                function reveal(y) {
                    if (y < contentY) contentY = y;
                    else if (y + root.rowH > contentY + height) contentY = y + root.rowH - height;
                }
                Column {
                    id: itemColumn
                    width: parent.width
                    Repeater {
                        id: itemRepeater
                        model: slots
                        Rectangle {
                            id: line
                            required property int index
                            readonly property var r: root.rows[index] || root.blankRow
                            readonly property bool editing: nameBox.editing || specBox.editing || qtyBox.editing || priceBox.editing
                            function focusName() { nameBox.focusInput() }
                            onEditingChanged: if (editing) itemFlick.reveal(y)
                            width: itemColumn.width; height: root.rowH
                            color: editing ? "#2D2A22" : index % 2 ? "#22252A" : "#1E2125"
                            Rectangle { visible: line.editing; width: 4; height: parent.height; color: root.amber }
                            Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: "#2C323A" }
                            Row {
                                x: col.pad - 1; height: parent.height
                                spacing: 10
                                Item {
                                    width: col.no; height: parent.height
                                    Rectangle {
                                        anchors.centerIn: parent
                                        width: 30 * root.k; height: width; radius: width / 2
                                        color: line.editing ? "#7D531D" : "#33291B"; border.color: "#7B6241"
                                        T { anchors.centerIn: parent; text: line.index + 1; size: 15; font.bold: true; color: "#FBE3B8" }
                                    }
                                }
                                Box {
                                    id: nameBox
                                    width: col.name; height: 42 * root.k; anchors.verticalCenter: parent.verticalCenter
                                    value: line.r.species; hint: "묘목명"; max: 200; bold: true; rightPad: (root.locked ? 10 : 62) * root.k; locked: root.locked
                                    onEdited: (v) => namufarm.setItem(line.index, "species", v)
                                    Btn {
                                        visible: !root.locked
                                        anchors.right: parent.right; anchors.rightMargin: 4; anchors.verticalCenter: parent.verticalCenter
                                        width: 54 * root.k; height: 34 * root.k; text: "찾기"; size: 14
                                        onClicked: { root.settle(); namufarm.pick(line.index) }
                                    }
                                }
                                Box {
                                    id: specBox
                                    width: col.spec; height: 42 * root.k; anchors.verticalCenter: parent.verticalCenter
                                    value: line.r.spec; hint: root.locked ? "규격 미입력" : "규격"; max: 1000; locked: root.locked
                                    onEdited: (v) => namufarm.setItem(line.index, "spec", v)
                                }
                                Box {
                                    id: qtyBox
                                    width: col.qty; height: 42 * root.k; anchors.verticalCenter: parent.verticalCenter
                                    number: true; locked: root.locked; value: line.r.quantity; hint: "0"; align: TextInput.AlignHCenter; bold: true
                                    onEdited: (v) => namufarm.setItem(line.index, "quantity", v)
                                }
                                Row {
                                    width: col.price; height: 42 * root.k; anchors.verticalCenter: parent.verticalCenter
                                    Btn { visible: col.step > 0; width: col.step - 4; height: parent.height; text: "−"; size: 20; onClicked: { root.settle(); namufarm.stepPrice(line.index, -1) } }
                                    Item { visible: col.step > 0; width: 4; height: 1 }
                                    Box {
                                        id: priceBox
                                        width: col.price - 2 * col.step; height: parent.height
                                        number: true; locked: root.locked; value: line.r.price; hint: "단가"; align: TextInput.AlignRight; bold: true
                                        onEdited: (v) => namufarm.setItem(line.index, "price", v)
                                    }
                                    Item { visible: col.step > 0; width: 4; height: 1 }
                                    Btn { visible: col.step > 0; width: col.step - 4; height: parent.height; text: "+"; size: 20; onClicked: { root.settle(); namufarm.stepPrice(line.index, 1) } }
                                }
                                T {
                                    width: col.amount; height: parent.height
                                    verticalAlignment: Text.AlignVCenter; horizontalAlignment: Text.AlignRight
                                    text: line.r.amount; size: 18; font.bold: true; color: "#FBE3B8"
                                }
                                Item {
                                    visible: !root.locked
                                    width: col.del; height: parent.height
                                    Rectangle {
                                        anchors.centerIn: parent
                                        width: 42 * root.k; height: 36 * root.k; radius: 9
                                        color: delArea.containsMouse ? "#4A2A2C" : "transparent"
                                        T { anchors.centerIn: parent; text: "빼기"; size: 14; font.bold: true; color: "#F4A6A0" }
                                        MouseArea { id: delArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: { root.settle(); namufarm.removeItem(line.index) } }
                                    }
                                }
                            }
                        }
                    }
                }
            }
            Column {
                visible: root.rows.length === 0
                anchors.centerIn: itemFlick; width: itemFlick.width - 40; spacing: 8
                T { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: "견적에 담긴 묘목이 없습니다"; size: 20; font.bold: true; color: root.ink }
                T { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: "오른쪽 위 '묘목 추가'를 눌러 넣어주세요"; size: 16; color: root.soft }
            }
            Grip { flick: itemFlick; anchors.right: parent.right; anchors.rightMargin: 2; anchors.top: itemFlick.top; anchors.bottom: itemFlick.bottom }

            // 택배비
            Item {
                id: shipBar
                anchors.bottom: parent.bottom
                width: parent.width; height: (root.low ? 54 : 60) * root.k
                Rectangle { width: parent.width - 2; x: 1; height: 1; color: "#5D4C31" }
                Row {
                    x: 20; height: parent.height
                    spacing: 12
                    T { anchors.verticalCenter: parent.verticalCenter; text: "택배비"; size: 18; font.bold: true; color: root.amber }
                    T { visible: root.locked; anchors.verticalCenter: parent.verticalCenter; text: root.ship.prepaid && root.ship.fee === "0" ? "판매자 부담(무료)" : root.ship.prepaid ? "선불  " + root.ship.fee.replace(/\B(?=(\d{3})+(?!\d))/g, ",") + "원" : "후불(착불)"; size: 18; font.bold: true; color: root.ink }
                    Rectangle {
                        visible: !root.locked
                        anchors.verticalCenter: parent.verticalCenter
                        width: 236 * root.k; height: 42 * root.k; radius: 12
                        color: "#15171A"; border.color: "#4A4133"
                        Rectangle {
                            width: parent.width / 2 - 4; height: parent.height - 6; y: 3; radius: 10
                            x: root.ship.prepaid ? parent.width / 2 + 1 : 3
                            color: "#7D531D"; border.color: "#D39A4C"
                            Behavior on x { NumberAnimation { duration: 130; easing.type: Easing.OutCubic } }
                        }
                        Repeater {
                            model: ["후불(착불)", "선불"]
                            Item {
                                required property string modelData
                                required property int index
                                x: index * parent.width / 2; width: parent.width / 2; height: parent.height
                                readonly property bool on: (index === 1) === root.ship.prepaid
                                T { anchors.centerIn: parent; text: parent.modelData; size: 16; font.bold: true; color: parent.on ? "#FFFFFF" : root.soft }
                                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: { root.settle(); namufarm.setPrepaid(parent.index === 1) } }
                            }
                        }
                    }
                    Btn { visible: root.ship.prepaid && !root.locked; anchors.verticalCenter: parent.verticalCenter; width: 44 * root.k; height: 42 * root.k; text: "−"; size: 21; onClicked: { root.settle(); namufarm.stepFee(-1) } }
                    Box {
                        id: feeBox
                        objectName: "feeBox"
                        visible: root.ship.prepaid && !root.locked
                        anchors.verticalCenter: parent.verticalCenter
                        width: 120 * root.k; height: 42 * root.k
                        number: true; value: root.ship.fee; hint: "택배비"; align: TextInput.AlignRight; bold: true
                        onEdited: (v) => namufarm.setFee(v)
                    }
                    Btn { visible: root.ship.prepaid && !root.locked; anchors.verticalCenter: parent.verticalCenter; width: 44 * root.k; height: 42 * root.k; text: "+"; size: 21; onClicked: { root.settle(); namufarm.stepFee(1) } }
                    T { anchors.verticalCenter: parent.verticalCenter; text: root.ship.prepaid ? (root.ship.fee === "0" ? (root.locked ? "선불 0원" : "원 · 판매자 부담") : root.locked ? "합계에 포함" : "원 · 합계에 포함") : "합계에 포함하지 않음"; size: 15; color: root.soft }
                }
            }
        }

        // 요청사항 두 칸
        Row {
            y: itemCard.height + 14
            width: work.width; height: work.noteH
            spacing: 14
            NoteCard {
                visible: root.hasOriginal
                width: (parent.width - 14) / 2; height: parent.height
                title: "고객 요청사항"; tag: "홈페이지 원문 · 수정 불가"; tone: "#A5C9FA"; back: "#1C2733"
                value: root.original; hint: "고객이 남긴 요청사항이 없습니다"; locked: true
            }
            NoteCard {
                objectName: "noteCard"
                width: root.hasOriginal ? (parent.width - 14) / 2 : parent.width; height: parent.height
                title: "판매자 요청사항"; tag: root.tight ? "견적서·문자·메일" : "견적서 · 문자 · 메일에 들어가요"; tone: "#F1CD8D"; back: "#241F18"
                value: root.note; hint: root.noteLocked ? "남긴 안내가 없습니다" : "고객에게 알릴 안내를 입력하세요"
                locked: root.noteLocked
                actionText: root.locked && !root.noteLocked ? "요청사항 저장" : ""; actionEnabled: root.canSaveNote
                onAction: root.act("saveNote")
                onEdited: (v) => namufarm.setNote(v)
            }
        }
    }
    Grip { flick: work; anchors.right: parent.right; anchors.rightMargin: 4; anchors.top: work.top; anchors.bottom: work.bottom }

    // ==================== 아래 버튼줄 ====================
    Rectangle {
        id: footer
        anchors.bottom: parent.bottom
        width: parent.width; height: (root.low ? 96 : 112) * root.k
        gradient: Gradient {
            GradientStop { position: 0; color: "#202429" }
            GradientStop { position: 1; color: "#191C20" }
        }
        Rectangle { width: parent.width; height: 1; color: "#3A424B" }

        readonly property int actionH: (root.low ? 54 : 60) * root.k
        readonly property int actionW: (root.tight ? 142 : 186) * root.k

        Column {
            x: 18; anchors.verticalCenter: parent.verticalCenter
            width: (root.tight ? 188 : 300) * root.k
            spacing: 7
            Row {
                spacing: 8
                Btn { width: 76 * root.k; height: 46 * root.k; text: "닫기"; size: 16; onClicked: root.act("close") }
                Btn { width: 104 * root.k; height: 46 * root.k; text: "임시저장"; size: 16; visible: !root.locked; enabled: root.canSave; onClicked: root.act("save") }
            }
            T { width: parent.width; text: root.head.saveText; size: 14; color: root.soft; visible: text !== ""; wrapMode: Text.WordWrap; maximumLineCount: 2; elide: Text.ElideRight }
        }
        Column {
            anchors.right: sendGroup.left; anchors.rightMargin: root.tight ? 18 : 32
            anchors.verticalCenter: parent.verticalCenter
            width: Math.max(150, sendGroup.x - anchors.rightMargin - (root.tight ? 210 : 325) * root.k)
            spacing: 2
            T { width: parent.width; horizontalAlignment: Text.AlignRight; text: root.total.detail; size: root.tight ? 14 : 16; color: "#D3DADF" }
            T { visible: text !== ""; width: parent.width; horizontalAlignment: Text.AlignRight; text: root.total.freight || ""; size: root.tight ? 14 : 16; font.bold: root.total.prepaid; color: root.total.prepaid ? "#F3C377" : root.soft }
            T {
                width: parent.width; horizontalAlignment: Text.AlignRight
                text: root.total.text
                size: root.total.invalid ? 17 : root.tight ? 25 : 32
                font.bold: true; color: root.total.invalid ? "#F5D08A" : "#9DDFB4"
            }
        }
        Row {
            id: sendGroup
            anchors.right: parent.right; anchors.rightMargin: 18
            anchors.verticalCenter: parent.verticalCenter
            spacing: root.tight ? 10 : 16
            Column {
                visible: root.mode !== "items"
                spacing: 6
                T { text: "① 고객에게 보내기"; size: 14; font.bold: true; color: "#A5C9FA" }
                Row {
                    spacing: 8
                    SendBtn { title: "문자 보내기"; info: root.sms; onClicked: root.act("sms") }
                    SendBtn { title: "메일 보내기"; info: root.mail; onClicked: root.act("mail") }
                }
            }
            Column {
                spacing: 6
                T { text: root.mode === "items" ? "수정 마무리" : "② " + (root.done.hint || "마무리"); size: 14; font.bold: true; color: "#9DDFB4" }
                Btn { width: footer.actionW + 12; height: footer.actionH; tone: "green"; text: "✓  " + root.done.text; size: 20; enabled: root.done.enabled; onClicked: root.act("finish") }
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
        property alias size: tagText.size
        property color fore: "#FFFFFF"
        property color back: "#333333"
        width: tagText.implicitWidth + 20; height: tagText.implicitHeight + 8; radius: height / 2
        color: back
        T { id: tagText; anchors.centerIn: parent; size: 14; font.bold: true; color: parent.fore }
    }

    component Btn: Item {
        id: btn
        property string text: ""
        property string tone: "plain"       // plain | blue | amber | green
        property real size: 16
        signal clicked()
        readonly property var face: ({plain: ["#3A424B", "#2A3037", "#5A6672"], blue: ["#3B6090", "#2C496E", "#7FA9DD"],
                                      amber: ["#8F6127", "#6B4718", "#D39A4C"], green: ["#369664", "#246A47", "#4FB583"]})[tone]
        opacity: enabled ? 1 : 0.42
        scale: btnArea.pressed ? 0.975 : 1
        Behavior on scale { NumberAnimation { duration: 90 } }
        Rectangle {
            anchors.fill: parent
            radius: Math.min(13, height * 0.28)
            gradient: Gradient {
                GradientStop { position: 0; color: btnArea.containsMouse && btn.enabled ? Qt.lighter(btn.face[0], 1.18) : btn.face[0] }
                GradientStop { position: 1; color: btnArea.containsMouse && btn.enabled ? Qt.lighter(btn.face[1], 1.18) : btn.face[1] }
            }
            border.color: btn.face[2]
            T { anchors.centerIn: parent; text: btn.text; size: btn.size; font.bold: true; color: "#FFFFFF" }
        }
        MouseArea { id: btnArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: btn.clicked() }
    }

    component SendBtn: Item {
        id: send
        property string title: ""
        property var info: ({status: "", state: "idle", enabled: false})
        signal clicked()
        readonly property color tone: ({success: "#9DDFB4", failed: "#F4A6A0", pending: "#F5D08A"})[info.state] || "#C4DAF7"
        width: footer.actionW; height: footer.actionH
        enabled: info.enabled
        opacity: enabled ? 1 : 0.42
        scale: sendArea.pressed ? 0.975 : 1
        Behavior on scale { NumberAnimation { duration: 90 } }
        Rectangle {
            anchors.fill: parent; radius: 13
            gradient: Gradient {
                GradientStop { position: 0; color: sendArea.containsMouse && send.enabled ? "#4A74A8" : "#34557F" }
                GradientStop { position: 1; color: sendArea.containsMouse && send.enabled ? "#36587F" : "#263F5F" }
            }
            border.color: "#7FA9DD"
            Column {
                anchors.centerIn: parent
                spacing: 1
                T { anchors.horizontalCenter: parent.horizontalCenter; text: send.title; size: root.tight ? 17 : 19; font.bold: true; color: "#FFFFFF" }
                T { anchors.horizontalCenter: parent.horizontalCenter; text: send.info.status; size: 13; font.bold: true; color: send.tone }
            }
        }
        MouseArea { id: sendArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: send.clicked() }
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
        Btn { id: noteAction; visible: noteCard.actionText !== ""; anchors.right: parent.right; anchors.rightMargin: 10; anchors.verticalCenter: noteTitle.verticalCenter; width: 122 * root.k; height: 34 * root.k; tone: "amber"; size: 14; text: noteCard.actionText; enabled: noteCard.actionEnabled; onClicked: noteCard.action() }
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
            height: Math.max(30, parent.height * gripRoot.flick.height / Math.max(1, gripRoot.flick.contentHeight))
            y: Math.max(0, Math.min(room, gripRoot.flick.contentY / span * room))
            color: gripArea.containsMouse || gripArea.pressed ? "#8EA3B8" : "#5F6B77"
        }
        MouseArea {
            id: gripArea
            anchors.fill: parent
            hoverEnabled: true
            function jump(y) { gripRoot.flick.contentY = Math.max(0, Math.min(1, (y - bar.height / 2) / Math.max(1, bar.room))) * bar.span }
            onPressed: (mouse) => jump(mouse.y)
            onPositionChanged: (mouse) => { if (pressed) jump(mouse.y) }
        }
    }
}
