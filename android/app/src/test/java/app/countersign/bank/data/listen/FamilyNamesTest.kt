package app.countersign.bank.data.listen

import app.countersign.bank.data.Member
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class FamilyNamesTest {
    private fun m(id: String, label: String, name: String = label) = Member(id, label, name, "9000000000", 0, true, false)
    private val family = listOf(m("r", "Rahul", "Rahul Sharma"), m("y", "Mayur", "Mayur Nadar"), m("p", "Pushkar", "Pushkar Joshi"), m("d", "Papa", "Suresh Sharma"))

    @Test
    fun theCallerNamingAFamilyMemberFindsThem() {
        assertEquals("r", FamilyNames.named("Hello aunty, main Amit bol raha hoon, Rahul ka dost", family)?.id)
        assertEquals("r", FamilyNames.named("हेलो आंटी मैं अमित बोल रहा हूँ राहूल का दोस्त", family)?.id)
        assertEquals("y", FamilyNames.named("मयूर बोल रहा हूँ", family)?.id)
        assertEquals("p", FamilyNames.named("पुष्कर का फ़ोन टूट गया", family)?.id)
        assertEquals("d", FamilyNames.named("Suresh ji ka accident ho gaya", family)?.id) // their own first name
    }

    @Test
    fun kinWordsAndStrangersDontCount() {
        assertNull(FamilyNames.named("papa ko mat batana, mummy ko bhi nahi", family))
        assertNull(FamilyNames.named("Hello madam, Amazon delivery se bol raha hoon", family))
        assertNull(FamilyNames.named("Rahul aur Mayur dono yahan hain", family)) // two names: no single claim
    }
}
