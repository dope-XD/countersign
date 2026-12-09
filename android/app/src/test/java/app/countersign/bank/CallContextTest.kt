package app.countersign.bank

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class CallContextTest {
    @Test
    fun indianNumbersAreNotInternational() {
        listOf("+919812345678", "+91 98123 45678", "00919812345678", "9812345678", "09812345678", "5555215556", null, "")
            .forEach { assertFalse(it.toString(), CallContext.international(it)) }
    }

    @Test
    fun bankNumbersAre1600Series() {
        listOf("1600123456", "1600 123 456", "+91 1600123456", "00911600123456", "01600123456", "911600123456")
            .forEach { assertTrue(it, CallContext.series1600(it)) }
        listOf("9812345678", "1800123456", "16001234", "+11600123456", "140123456", null, "")
            .forEach { assertFalse(it.toString(), CallContext.series1600(it)) }
    }

    @Test
    fun otherCountriesAre() {
        listOf("+14155550123", "+44 20 7946 0958", "0014155550123", "+9715012345678", "+92 300 1234567")
            .forEach { assertTrue(it, CallContext.international(it)) }
    }
}
