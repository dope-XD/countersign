package app.countersign.bank

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class LabTest {
    @Test
    fun readsTheLaptopsPairingCode() {
        val p = Lab.parse("countersign-lab://192.168.1.5:8800?key=Abc_def-123456789XYZ")!!
        assertEquals("http://192.168.1.5:8800", p.server)
        assertEquals("Abc_def-123456789XYZ", p.key)
        assertEquals("http://10.0.2.2:8800", Lab.parse(" countersign-lab://10.0.2.2?key=0123456789abcdefgh ")!!.server)
    }

    @Test
    fun refusesAnythingElse() {
        listOf(
            "https://192.168.1.5:8800?key=Abc_def-123456789XYZ", // not our scheme
            "countersign-lab://192.168.1.5:8800", // no key
            "countersign-lab://192.168.1.5:8800?key=short", // too short to be ours
            "countersign-lab://192.168.1.5:8800?key=has%20space%20in%20it%20ok", // not a key we make
            "csbank://family?code=123456",
            "",
        ).forEach { assertNull(it, Lab.parse(it)) }
    }
}
