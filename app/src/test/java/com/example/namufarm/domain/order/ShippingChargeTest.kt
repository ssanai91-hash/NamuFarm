package com.example.namufarm.domain.order

import org.junit.Assert.*
import org.junit.Test

class ShippingChargeTest {
    @Test fun newQuoteStartsPrepaidAtFiveThousand() {
        val charge = ShippingCharge()
        assertTrue(charge.isPrepaid)
        assertEquals(5_000, charge.fee)
    }

    @Test fun switchingToCollectClearsChargeAndIgnoresAdjustment() {
        val collect = ShippingCharge().increase().select(false)
        assertFalse(collect.isPrepaid)
        assertEquals(0, collect.fee)
        assertEquals(collect, collect.increase())
        assertEquals(collect, collect.decrease())
    }

    @Test fun returningToPrepaidStartsAtDefaultInsteadOfPreviousCharge() {
        assertEquals(ShippingCharge(), ShippingCharge().increase().select(false).select(true))
    }

    @Test fun tappingSelectedPrepaidKeepsItsEditedAmount() {
        val charge = ShippingCharge().increase()
        assertEquals(6_000, charge.select(true).fee)
        assertEquals(5_000, charge.decrease().fee)
    }

    @Test fun decreaseStopsAtZeroAndCanIncreaseAgain() {
        var charge = ShippingCharge()
        repeat(20) { charge = charge.decrease() }
        assertEquals(0, charge.fee)
        assertTrue(charge.isPrepaid)
        assertEquals(1_000, charge.increase().fee)
    }

    @Test fun sellerPaidDeliveryIsNamedInsteadOfShowingZero() {
        assertEquals(SELLER_FREIGHT, freightTerms(true, 0))
        assertEquals("선불 5,000원", freightTerms(true, 5_000))
        assertEquals("후불 / 선불 시 5,000원", freightTerms(false, 5_000))
        assertEquals("후불", freightTerms(false, 0))
    }

    @Test fun upperLimitNeverWrapsNegative() {
        val charge = ShippingCharge(fee = ShippingCharge.MAX_FEE)
        assertEquals(charge, charge.increase())
        assertEquals(ShippingCharge.MAX_FEE - 1_000, charge.decrease().fee)
    }
}
