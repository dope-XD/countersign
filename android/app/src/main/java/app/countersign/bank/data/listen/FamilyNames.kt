package app.countersign.bank.data.listen

import app.countersign.bank.data.Member

/*
 * Did the caller name someone in my family? Speech-to-text writes Hinglish in Devanagari ("राहुल का दोस्त"), the family
 * list holds names as typed ("Rahul"), so both sides are reduced to a consonant skeleton (r-h-l) and compared.
 * Pure Kotlin (FamilyNamesTest).
 */
object FamilyNames {
    /** The family member this text names, if exactly one does; null for none or more than one. */
    fun named(text: String, family: List<Member>): Member? {
        val heard = normalize(text).map(::skeleton).filter { it.length >= 2 }.toSet()
        if (heard.isEmpty()) return null
        val hits = family.filter { m -> names(m).any { it in heard } }
        return hits.singleOrNull()
    }

    /** A member's names worth listening for: what I call them and their own first name, if long enough to be distinctive. */
    private fun names(m: Member): Set<String> =
        listOf(m.label, m.name.split(' ').firstOrNull().orEmpty())
            .filter { it.length >= 3 && it.lowercase() !in KIN }
            .map(::skeleton)
            .filter { it.length >= 2 }
            .toSet()

    /** Kinship words are everyone's ("papa ko mat batana"), not a claim to be that member. */
    private val KIN = setOf("mummy", "mumma", "mom", "maa", "papa", "dad", "daddy", "bhaiya", "bhai", "didi", "beta", "aunty", "uncle", "nani", "dadi", "nana", "dada")

    private val DEVANAGARI = mapOf(
        'क' to "k", 'ख' to "k", 'ग' to "g", 'घ' to "g", 'ङ' to "n", 'च' to "c", 'छ' to "c", 'ज' to "j", 'झ' to "j", 'ञ' to "n",
        'ट' to "t", 'ठ' to "t", 'ड' to "d", 'ढ' to "d", 'ण' to "n", 'त' to "t", 'थ' to "t", 'द' to "d", 'ध' to "d", 'न' to "n",
        'प' to "p", 'फ' to "f", 'ब' to "b", 'भ' to "b", 'म' to "m", 'य' to "y", 'र' to "r", 'ल' to "l", 'व' to "v", 'श' to "s",
        'ष' to "s", 'स' to "s", 'ह' to "h", 'ळ' to "l", 'ं' to "n",
    )

    /** "Rahul" and "राहूल" → "rhl"; "Pushkar" and "पुष्कर" → "pskr". Vowels dropped, doubled letters merged. */
    fun skeleton(word: String): String {
        val w = word.lowercase().replace("़", "") // the nukta: ज़ → ज
        val latin = if (w.any { it in 'ऀ'..'ॿ' }) {
            w.mapNotNull { DEVANAGARI[it] }.joinToString("")
        } else {
            w.replace("ph", "f").replace("sh", "s").replace("ch", "c").replace("kh", "k").replace("gh", "g")
                .replace("th", "t").replace("dh", "d").replace("bh", "b").replace("jh", "j")
                .replace('w', 'v').replace('z', 'j').replace('q', 'k').replace("x", "ks")
                .removeSuffix("y") // "Sunny", "Mummy": a final y is a vowel
                .filter { it in 'a'..'z' && it !in "aeiou" }
        }
        val sb = StringBuilder()
        for (ch in latin) if (sb.isEmpty() || sb.last() != ch) sb.append(ch)
        return sb.toString()
    }
}
