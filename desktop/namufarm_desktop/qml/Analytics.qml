// NamuFarm V2: local completed-sales analytics. All calculations are in Python.
import QtQuick

Rectangle {
    id: root
    color: "#15171A"
    property string mode: "customers"
    property string period: "all"
    property var periods: []
    property string query: ""
    property var rows: []
    property string selectedKey: ""
    property string detailTitle: ""
    property var metrics: []
    property var chartRows: []
    property var history: []
    property string totalCount: "0"
    property string totalQty: "0주"
    property string totalAmount: "0원"
    property string error: ""
    property bool hasMore: false
    property bool exportReady: false
    property bool large: false
    readonly property real k: large ? 1.12 : 1.0
    readonly property color ink: "#F2F4F3"
    readonly property color soft: "#B4BEC6"
    readonly property color green: "#9DDFB4"
    readonly property bool species: mode === "species"

    component T: Text {
        color: root.ink
        font.family: "Malgun Gothic"
        font.pixelSize: 16 * root.k
        elide: Text.ElideRight
        verticalAlignment: Text.AlignVCenter
    }
    component Btn: Rectangle {
        id: btn
        property string title: ""
        property bool chosen: false
        signal clicked()
        height: 40 * root.k
        radius: 9
        color: chosen ? "#294638" : mouse.containsMouse ? "#303740" : "#23282E"
        border.color: chosen ? "#8DC5A3" : "#39434B"
        opacity: enabled ? 1 : .45
        T { anchors.centerIn: parent; text: btn.title; color: btn.chosen ? root.green : root.ink; font.bold: btn.chosen }
        MouseArea { id: mouse; anchors.fill: parent; hoverEnabled: true; enabled: btn.enabled; cursorShape: Qt.PointingHandCursor; onClicked: btn.clicked() }
    }
    component Stat: Rectangle {
        property string title: ""
        property string value: ""
        radius: 12; color: "#23282E"; border.color: "#343C44"
        T { x: 16; y: 10; width: parent.width - 32; text: parent.title; color: root.soft; font.pixelSize: 14 * root.k }
        T { x: 16; anchors.bottom: parent.bottom; anchors.bottomMargin: 12; width: parent.width - 32; text: parent.value; color: root.green; font.bold: true; font.pixelSize: 25 * root.k; fontSizeMode: Text.Fit; minimumPixelSize: 14 }
    }
    // Fixed-height header. Only the lists scroll, rather than the complete screen.
    Row {
        id: tabs
        x: 6; y: 4; spacing: 8
        Btn { width: 140 * root.k; title: "고객관리"; chosen: !root.species; onClicked: analytics.mode("customers") }
        Btn { width: 178 * root.k; title: "묘목 판매분석"; chosen: root.species; onClicked: analytics.mode("species") }
    }
    Btn { anchors.right: parent.right; anchors.rightMargin: 6; y: tabs.y; width: 190 * root.k; title: "전체 엑셀 갱신"; enabled: root.exportReady; onClicked: analytics.export() }
    Rectangle {
        id: searchBox
        x: 6; y: tabs.y + tabs.height + 10; width: Math.min(parent.width * .38, 400 * root.k); height: 42 * root.k
        color: "#23282E"; radius: 9; border.color: input.activeFocus ? root.green : "#39434B"
        T { x: 12; anchors.verticalCenter: parent.verticalCenter; width: parent.width - 24; visible: input.text.length === 0; text: root.species ? "묘목명 · 규격 검색" : "고객명 · 연락처 · 묘목 검색"; color: root.soft }
        TextInput {
            id: input
            anchors.fill: parent; anchors.margins: 12
            text: root.query; color: root.ink; font.family: "Malgun Gothic"; font.pixelSize: 16 * root.k
            verticalAlignment: TextInput.AlignVCenter; clip: true; selectByMouse: true
            onTextEdited: analytics.search(text)
        }
    }
    Flickable {
        id: filters
        anchors.left: searchBox.right; anchors.leftMargin: 10
        anchors.right: parent.right; anchors.rightMargin: 6
        y: searchBox.y; height: searchBox.height
        contentWidth: periodRow.width; contentHeight: height; clip: true
        flickableDirection: Flickable.HorizontalFlick
        Row {
            id: periodRow; spacing: 6
            Repeater {
                model: root.periods.length
                Btn {
                    required property int index
                    readonly property var entry: root.periods[index] || ({key:"", title:""})
                    width: 98 * root.k; title: entry.title; chosen: root.period === entry.key
                    onClicked: analytics.period(entry.key)
                }
            }
        }
    }
    Row {
        id: cards; x: 6; anchors.top: searchBox.bottom; anchors.topMargin: 10
        width: parent.width - 12; height: 78 * root.k; spacing: 10
        Stat { width: (cards.width - 20) * .27; height: cards.height; title: root.species ? "판매 묘목 종류" : "구매 고객"; value: root.totalCount }
        Stat { width: (cards.width - 20) * .30; height: cards.height; title: root.species ? "판매 수량" : "재구매 고객"; value: root.totalQty }
        Stat { width: (cards.width - 20) * .43; height: cards.height; title: root.species ? "묘목 매출 (세액·택배비 제외)" : "구매 금액 (세액·선불 택배비 포함)"; value: root.totalAmount }
    }
    T { id: status; x: 10; anchors.top: cards.bottom; anchors.topMargin: 8; width: parent.width - 20; height: 23 * root.k
        text: root.error || "판매완료 주문 기준 · 고객은 이름·전화번호 일치 기준 · 엑셀은 전체 기간 저장"
        color: root.error ? "#F49797" : root.soft; font.pixelSize: 13 * root.k }
    Rectangle {
        id: listPanel
        x: 6; anchors.top: status.bottom; anchors.topMargin: 6; anchors.bottom: parent.bottom; anchors.bottomMargin: 6
        width: Math.round((parent.width - 24) * .48); radius: 14; color: "#1A1D21"; border.color: "#303840"
        T { x: 15; y: 10; text: root.species ? "묘목별 판매량" : "고객 목록 · 누적 구매액순"; font.bold: true }
        ListView {
            id: listing
            anchors.fill: parent; anchors.topMargin: 44 * root.k; anchors.bottomMargin: root.hasMore ? 52 * root.k : 8
            anchors.leftMargin: 8; anchors.rightMargin: 8; clip: true; spacing: 5
            model: root.rows.length
            delegate: Rectangle {
                required property int index
                readonly property var entry: root.rows[index] || ({key:"",name:"",sub:"",qty:"",amount:""})
                width: listing.width; height: 66 * root.k; radius: 8
                color: entry.key === root.selectedKey ? "#284437" : "#23282E"
                border.color: entry.key === root.selectedKey ? root.green : "#303840"
                T { x: 12; y: 7; width: parent.width * .52 - 12; text: entry.name; font.bold: true }
                T { x: 12; anchors.bottom: parent.bottom; anchors.bottomMargin: 7; width: parent.width * .52 - 12; text: entry.sub; color: root.soft; font.pixelSize: 13 * root.k }
                T { x: parent.width * .53; y: 7; width: parent.width * .44; horizontalAlignment: Text.AlignRight; text: entry.amount; color: root.green; font.bold: true }
                T { x: parent.width * .53; anchors.bottom: parent.bottom; anchors.bottomMargin: 7; width: parent.width * .44; horizontalAlignment: Text.AlignRight; text: entry.qty; color: root.soft }
                MouseArea { anchors.fill: parent; onClicked: analytics.select(entry.key); cursorShape: Qt.PointingHandCursor }
            }
        }
        T { anchors.centerIn: parent; visible: root.rows.length === 0; text: root.error ? "집계 보류" : "조건에 맞는 판매기록이 없습니다."; color: root.soft }
        Btn { anchors.bottom: parent.bottom; anchors.bottomMargin: 6; anchors.horizontalCenter: parent.horizontalCenter; width: 160 * root.k; title: "100건 더 보기"; visible: root.hasMore; onClicked: analytics.more() }
    }
    Rectangle {
        id: details
        anchors.left: listPanel.right; anchors.leftMargin: 12; anchors.right: parent.right; anchors.rightMargin: 6
        anchors.top: listPanel.top; anchors.bottom: listPanel.bottom
        radius: 14; color: "#1A1D21"; border.color: "#303840"
        T { id: detailTitle; x: 14; y: 10; width: parent.width - 28; text: root.detailTitle || "목록에서 선택"; font.bold: true; font.pixelSize: 20 * root.k }
        Row {
            id: detailStats; x: 12; anchors.top: detailTitle.bottom; anchors.topMargin: 12; width: parent.width - 24; height: 66 * root.k; spacing: 8
            Repeater {
                model: root.metrics.length
                Stat { required property int index; width: (detailStats.width - 8) / 2; height: detailStats.height
                    title: root.metrics[index] ? root.metrics[index].title : ""; value: root.metrics[index] ? root.metrics[index].value : "" }
            }
        }
        T { id: chartLabel; x: 14; anchors.top: detailStats.bottom; anchors.topMargin: 12; text: root.species ? "최근 판매 월별 수량" : "주요 구매 묘목"; font.bold: true }
        ListView {
            id: chart
            x: 14; width: parent.width - 28; anchors.top: chartLabel.bottom; anchors.topMargin: 7
            height: Math.min(158 * root.k, Math.max(0, details.height * .28)); clip: true; spacing: 4
            model: root.chartRows.length
            delegate: Item {
                required property int index
                readonly property var entry: root.chartRows[index] || ({title:"", value:"", ratio:0})
                width: chart.width; height: 24 * root.k
                T { width: parent.width * .31; anchors.verticalCenter: parent.verticalCenter; text: entry.title; color: root.soft; font.pixelSize: 13 * root.k }
                Rectangle { x: parent.width * .33; width: parent.width * .43; height: 10 * root.k; anchors.verticalCenter: parent.verticalCenter; radius: 5; color: "#303840"
                    Rectangle { width: parent.width * entry.ratio; height: parent.height; radius: 5; color: "#73AE8D" } }
                T { anchors.right: parent.right; width: parent.width * .22; horizontalAlignment: Text.AlignRight; anchors.verticalCenter: parent.verticalCenter; text: entry.value; font.pixelSize: 13 * root.k }
            }
        }
        T { id: historyTitle; x: 14; anchors.top: chart.bottom; anchors.topMargin: 10; text: root.species ? "규격별 판매량" : "판매완료 구매이력"; font.bold: true }
        ListView {
            id: historyList
            anchors.top: historyTitle.bottom; anchors.topMargin: 7; anchors.bottom: parent.bottom; anchors.bottomMargin: 8
            anchors.left: parent.left; anchors.leftMargin: 12; anchors.right: parent.right; anchors.rightMargin: 12
            clip: true; spacing: 4; model: root.history.length
            delegate: Rectangle {
                required property int index
                readonly property var entry: root.history[index] || ({key:"",title:"",sub:"",amount:""})
                width: historyList.width; height: 53 * root.k; radius: 7; color: "#23282E"
                T { x: 9; y: 3; width: parent.width * .56 - 9; text: entry.title; font.bold: true; font.pixelSize: 14 * root.k }
                T { x: 9; anchors.bottom: parent.bottom; anchors.bottomMargin: 4; width: parent.width * .63 - 9; text: entry.sub; color: root.soft; font.pixelSize: 13 * root.k }
                T { anchors.right: parent.right; anchors.rightMargin: 8; width: parent.width * .36; anchors.verticalCenter: parent.verticalCenter; horizontalAlignment: Text.AlignRight; text: entry.amount; color: root.green; font.pixelSize: 14 * root.k }
                MouseArea { anchors.fill: parent; enabled: entry.key !== ""; onClicked: analytics.showOrder(entry.key); cursorShape: Qt.PointingHandCursor }
            }
        }
    }
}
